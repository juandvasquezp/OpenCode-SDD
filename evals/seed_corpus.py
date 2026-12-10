# -*- coding: utf-8 -*-
"""Corpus semilla aislado para la evaluación de duplicados (Semana 4).

Siembra exactamente los 8 incidentes canónicos de
`data/sample_incidents.json` en el almacén de evaluación aislado
(`db-eval`, puerto 5433, base `incidentops_eval`), sin tocar jamás la
base operativa (`db`, puerto 5432).

Deliberadamente quedan FUERA del corpus sembrado `INC-1006` (duplicado
léxico de `INC-1001`) e `INC-1008` (duplicado parafraseado de
`INC-1003`): ambos se usan como incidentes entrantes del golden dataset
de duplicados (`evals/datasets/dedup_golden.json`).

Este módulo no modifica ningún archivo dentro de `src/`: solo consume
sus adaptadores por sus puertos públicos.
"""

import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import List, NamedTuple, Optional

import psycopg

from src.adapters.outbound.factory import create_repository
from src.adapters.outbound.pgvector_semantic_store import PgVectorIncidentSemanticStore
from src.application.ports import IncidentRepositoryPort, IncidentSemanticSearchPort
from src.domain.models import Incident

# --- constantes del corpus ---------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SAMPLE_PATH = PROJECT_ROOT / "data" / "sample_incidents.json"

#: Incidentes canónicos sembrados en db-eval.
SEED_INCIDENT_IDS: List[str] = [
    "INC-1001",
    "INC-1002",
    "INC-1003",
    "INC-1004",
    "INC-1005",
    "INC-1007",
    "INC-1009",
    "INC-1010",
]

#: Incidentes reservados como consultas entrantes del golden dataset.
EXCLUDED_INCIDENT_IDS: List[str] = ["INC-1006", "INC-1008"]

#: Metadatos canónicos limpios por incidente (coherentes con las reglas
#: deterministas de `src/domain/triage_rules.py` y CONTEXT_LOG.md §1.2).
CANONICAL_METADATA = {
    "INC-1001": {
        "title": "Gateway de pagos devuelve HTTP 502 en todas las transacciones",
        "component": "payments-gateway",
        "severity": "P0",
        "recommended_team": "Backend-Core",
        "duplicate_group_key": "payments-gateway:http-502-outage",
    },
    "INC-1002": {
        "title": "Cuenta bloqueada tras varios intentos de ingreso",
        "component": "auth-identity",
        "severity": "P3",
        "recommended_team": "Security-IAM",
        "duplicate_group_key": "auth-identity:account-lockout",
    },
    "INC-1003": {
        "title": "Dashboard de reportes históricos lento con grandes volúmenes",
        "component": "reporting-api",
        "severity": "P2",
        "recommended_team": "Backend-Core",
        "duplicate_group_key": "reporting-api:high-latency-large-dataset",
    },
    "INC-1004": {
        "title": "Cambio de color del botón de exportar CSV",
        "component": "frontend-ui",
        "severity": "P3",
        "recommended_team": "Backend-Core",
        "duplicate_group_key": "frontend-ui:ui-styling-request",
    },
    "INC-1005": {
        "title": "Pool de conexiones de PostgreSQL al 94% con timeouts",
        "component": "database-cluster",
        "severity": "P1",
        "recommended_team": "Data-DBA",
        "duplicate_group_key": "database-cluster:connection-pool-exhaustion",
    },
    "INC-1007": {
        "title": "Exposición de facturas de otra organización vía company_id",
        "component": "reporting-api",
        "severity": "P0",
        "recommended_team": "Security-IAM",
        "duplicate_group_key": "reporting-api:idor-cross-tenant-exposure",
    },
    "INC-1009": {
        "title": "Exportación mensual a Excel lenta",
        "component": "reporting-api",
        "severity": "P2",
        "recommended_team": "Backend-Core",
        "duplicate_group_key": "reporting-api:slow-excel-export",
    },
    "INC-1010": {
        "title": "Certificado TLS de staging por vencer",
        "component": "infra-certificates",
        "severity": "P3",
        "recommended_team": "Platform-SRE",
        "duplicate_group_key": "infra-certificates:tls-certificate-expiry",
    },
}

_POSTGRES_PREFIXES = ("postgresql://", "postgres://")


class EvalEnvironment(NamedTuple):
    """Entorno de evaluación listo: repositorio, almacén semántico e IDs sembrados."""

    repository: IncidentRepositoryPort
    semantic_store: IncidentSemanticSearchPort
    incident_ids: List[str]


# --- guarda de seguridad sobre la URL de evaluación ---------------------------


def resolve_eval_database_url() -> str:
    """Devuelve `EVAL_DATABASE_URL` tras verificar las guardas de aislamiento.

    Exige que la URL:
    1. No esté vacía.
    2. Use esquema PostgreSQL (`postgresql://` o `postgres://`).
    3. Apunte a una base cuyo nombre termine en `_eval`.
    4. Nunca coincida con `DATABASE_URL` (la base operativa).

    Cualquier violación lanza `ValueError` antes de abrir una conexión.
    """
    url = os.environ.get("EVAL_DATABASE_URL", "").strip()
    if not url:
        raise ValueError(
            "EVAL_DATABASE_URL no está definida: el entorno de evaluación "
            "exige un almacén aislado explícito (db-eval en :5433)."
        )
    if not url.startswith(_POSTGRES_PREFIXES):
        raise ValueError(
            f"EVAL_DATABASE_URL debe usar esquema PostgreSQL: {url!r}"
        )

    from urllib.parse import urlparse

    database_name = urlparse(url).path.lstrip("/")
    if not database_name.endswith("_eval"):
        raise ValueError(
            "EVAL_DATABASE_URL debe apuntar a una base terminada en '_eval' "
            f"(recibido: {database_name!r})."
        )

    production_url = os.environ.get("DATABASE_URL", "").strip()
    if url == production_url:
        raise ValueError(
            "EVAL_DATABASE_URL coincide con DATABASE_URL: los evals jamás "
            "deben tocar el almacén de la aplicación."
        )
    return url


# --- limpieza reproducible de las tablas de evaluación ------------------------


def reset_eval_tables(eval_dsn: str) -> None:
    """Trunca `incident_embeddings` e `incidents` en db-eval si existen.

    Garantiza que cada corrida parta del mismo estado (reproducibilidad)
    sin tocar la base operativa: el DSN proviene de
    `resolve_eval_database_url()`, que ya validó las guardas.
    """
    with psycopg.connect(eval_dsn) as conn:
        with conn.cursor() as cursor:
            for table in ("incident_embeddings", "incidents"):
                cursor.execute("SELECT to_regclass(%s)", (f"public.{table}",))
                if cursor.fetchone()[0] is not None:
                    cursor.execute(f'TRUNCATE TABLE public."{table}"')
        conn.commit()


# --- carga del corpus canónico ------------------------------------------------


def load_seed_corpus(sample_path: Path = DEFAULT_SAMPLE_PATH) -> List[dict]:
    """Carga los 8 incidentes canónicos con metadatos limpios.

    Lee `data/sample_incidents.json`, excluye explícitamente `INC-1006` e
    `INC-1008` (reservados como consultas de duplicación) y asigna los
    metadatos canónicos (`title`, `component`, `severity`,
    `recommended_team`, `duplicate_group_key`, `status="OPEN"`).
    """
    with open(sample_path, encoding="utf-8") as file:
        samples = json.load(file)

    by_id = {record["id"]: record for record in samples}
    missing = [incident_id for incident_id in SEED_INCIDENT_IDS if incident_id not in by_id]
    if missing:
        raise ValueError(f"El corpus canónico no está en {sample_path}: falta {missing}")

    corpus: List[dict] = []
    for incident_id in SEED_INCIDENT_IDS:
        record = by_id[incident_id]
        metadata = CANONICAL_METADATA[incident_id]
        corpus.append(
            {
                "incident_id": incident_id,
                "title": metadata["title"],
                "component": metadata["component"],
                "severity": metadata["severity"],
                "recommended_team": metadata["recommended_team"],
                "duplicate_group_key": metadata["duplicate_group_key"],
                "status": "OPEN",
                "created_at": record["created_at"],
                "raw_text": record["raw_text"],
            }
        )
    return corpus


# --- siembra inyectable -------------------------------------------------------


def seed_eval_corpus(
    repository: IncidentRepositoryPort,
    semantic_store: Optional[IncidentSemanticSearchPort] = None,
    sample_path: Path = DEFAULT_SAMPLE_PATH,
) -> List[str]:
    """Siembra el corpus canónico y devuelve los IDs indexados.

    Inyectable para pruebas offline: `repository` y `semantic_store`
    pueden ser dobles en memoria. Persiste cada incidente y, si hay
    almacén semántico, lo indexa para la recuperación por similitud.
    """
    corpus = load_seed_corpus(sample_path=sample_path)
    seeded_ids: List[str] = []
    for entry in corpus:
        incident = Incident(
            incident_id=entry["incident_id"],
            title=entry["title"],
            component=entry["component"],
            severity=entry["severity"],
            status=entry["status"],
            created_at=datetime.fromisoformat(entry["created_at"]),
            recommended_team=entry["recommended_team"],
            duplicate_group_key=entry["duplicate_group_key"],
        )
        repository.save_incident(incident)
        if semantic_store is not None:
            semantic_store.index_incident(
                incident_id=entry["incident_id"],
                title=entry["title"],
                raw_text=entry["raw_text"],
                component=entry["component"],
                status=entry["status"],
            )
        seeded_ids.append(entry["incident_id"])
    return seeded_ids


# --- preparación del entorno completo -----------------------------------------


def prepare_eval_environment() -> EvalEnvironment:
    """Valida el DSN, limpia las tablas de db-eval y siembra los 8 canónicos.

    Instancia `create_repository(eval_dsn)` y
    `PgVectorIncidentSemanticStore(dsn=eval_dsn)` contra el contenedor
    aislado; la base operativa (`db` en :5432) permanece intacta.
    """
    eval_dsn = resolve_eval_database_url()
    reset_eval_tables(eval_dsn)
    repository = create_repository(eval_dsn)
    semantic_store = PgVectorIncidentSemanticStore(dsn=eval_dsn)
    incident_ids = seed_eval_corpus(repository=repository, semantic_store=semantic_store)
    return EvalEnvironment(
        repository=repository, semantic_store=semantic_store, incident_ids=incident_ids
    )


# --- punto de entrada ejecutable ----------------------------------------------


def main() -> int:
    """Siembra el corpus de evaluación e imprime los IDs indexados.

    Uso: `uv run --env-file .env python -m evals.seed_corpus`.
    Requiere `GEMINI_API_KEY` (para los embeddings de indexación) y una
    `EVAL_DATABASE_URL` válida que apunte a db-eval.
    """
    if not os.environ.get("GEMINI_API_KEY"):
        print("error: GEMINI_API_KEY no está definida", file=sys.stderr)
        return 1

    try:
        environment = prepare_eval_environment()
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    print(json.dumps({"indexed_incident_ids": environment.incident_ids}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
