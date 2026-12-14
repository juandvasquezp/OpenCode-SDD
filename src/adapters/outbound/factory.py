"""Punto de composición de los adaptadores y selección del almacén activo.

El esquema de persistencia se elige con `DATABASE_URL` (default
`sqlite:///:memory:`); un motor nuevo exige su propio ADR previo (constitución,
§2), por lo que los esquemas desconocidos fallan de forma explícita en lugar de
adivinarse. PostgreSQL está habilitado por ADR-004 y la búsqueda semántica por
ADR-006; la detección de duplicados con LLM por ADR-007.

Aquí —y solo aquí— se decide qué detector de duplicados y qué clasificador de
triaje se componen: el grafo con LLM de duplicados exige PostgreSQL vectorial y
`GEMINI_API_KEY`; el agente de triaje (ADR-008) se compone con solo la
credencial presente —con o sin almacén vectorial—; en cualquier otro caso se
usan el detector heurístico y el clasificador de reglas, que reproducen el
comportamiento histórico.
"""

import os
from typing import Optional

from src.adapters.outbound.langgraph_duplicate_detector import (
    HeuristicDuplicateDetector,
    LangGraphDuplicateDetector,
)
from src.adapters.outbound.langgraph_triage_agent import (
    LangGraphTriageAgent,
    RuleBasedTriageClassifier,
)
from src.adapters.outbound.observability import configure_mlflow_tracing
from src.adapters.outbound.pgvector_semantic_store import PgVectorIncidentSemanticStore
from src.adapters.outbound.postgres_repository import PostgresIncidentRepository
from src.adapters.outbound.sqlite_repository import SQLiteIncidentRepository
from src.application.ports import IncidentRepositoryPort
from src.application.services import IncidentService

DEFAULT_DATABASE_URL = "sqlite:///:memory:"
_MEMORY_LOCATIONS = frozenset({":memory:", "/:memory:"})
_POSTGRES_PREFIXES = ("postgresql://", "postgres://")


def create_repository(database_url: Optional[str] = None) -> IncidentRepositoryPort:
    """Crea el repositorio activo según `DATABASE_URL` (default `sqlite:///:memory:`)."""
    url = database_url or os.environ.get("DATABASE_URL") or DEFAULT_DATABASE_URL
    if url.startswith(_POSTGRES_PREFIXES):
        return PostgresIncidentRepository(conninfo=url)
    if not url.startswith("sqlite://"):
        raise ValueError(f"Esquema de DATABASE_URL no soportado: {url}")
    location = url.removeprefix("sqlite://")
    if location in _MEMORY_LOCATIONS:
        return SQLiteIncidentRepository(database=":memory:")
    path = location[1:] if location.startswith("/") else location
    return SQLiteIncidentRepository(database=path)


def _resolve_database_url(database_url: Optional[str] = None) -> str:
    return database_url or os.environ.get("DATABASE_URL") or DEFAULT_DATABASE_URL


def create_incident_service(database_url: Optional[str] = None) -> IncidentService:
    """Compone el caso de uso compartido sobre el repositorio y detector activos.

    Es el punto de composición único de los adaptadores primarios (REST, CLI y
    MCP): el transporte nunca construye repositorios, detectores ni
    clasificadores concretos, solo pide el servicio ya cableado (constitución,
    Principio II).

    Con PostgreSQL y `GEMINI_API_KEY` se habilitan la búsqueda semántica y el
    grafo de duplicados con verificación por LLM. El agente de triaje (ADR-008)
    se compone con solo la credencial presente: sin almacén vectorial clasifica
    sin referencias de contexto. Sin credencial se componen el detector
    heurístico y el clasificador de reglas del dominio (baseline determinista).

    La composición también conecta la trazabilidad opt-in de MLflow
    (`MLFLOW_TRACING_ENABLED`, apagada por defecto): al ser idempotente y
    `no-op` con la bandera en `false`, no afecta pruebas offline ni CI, y con
    la bandera activa captura trazas de las peticiones reales de REST, CLI y
    MCP (Semana 5).
    """
    url = _resolve_database_url(database_url)
    repository = create_repository(url)
    api_key = os.environ.get("GEMINI_API_KEY")
    configure_mlflow_tracing()

    semantic_store = None
    duplicate_detector = HeuristicDuplicateDetector(repository=repository)
    if url.startswith(_POSTGRES_PREFIXES) and api_key:
        semantic_store = PgVectorIncidentSemanticStore(dsn=url)
        duplicate_detector = LangGraphDuplicateDetector(
            semantic_store=semantic_store, repository=repository
        )

    if api_key:
        triage_classifier = LangGraphTriageAgent(semantic_store=semantic_store)
    else:
        triage_classifier = RuleBasedTriageClassifier()

    return IncidentService(
        repository=repository,
        semantic_store=semantic_store,
        duplicate_detector=duplicate_detector,
        triage_classifier=triage_classifier,
    )
