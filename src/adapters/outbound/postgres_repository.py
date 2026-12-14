"""Adaptador secundario de persistencia PostgreSQL de incidentes.

Paridad permanente con el adaptador SQLite (RNF-003): mismo esquema columna a
columna, consultas semánticamente equivalentes y timestamps ISO 8601 en
columnas `TEXT` — solo cambia el marcador del driver (`%s` frente a `?`).
Usa `psycopg` 3 sin ORM con SQL parametrizado y filas `dict_row` (ADR-004).
La conexión es diferida: el constructor solo guarda el `conninfo` y el esquema
se crea en el primer uso, para poder instanciar sin servidor (research D2).
"""

from datetime import datetime
from typing import Any, Dict, List, Optional

import psycopg
from psycopg.rows import dict_row

from src.application.ports import IncidentRepositoryPort
from src.domain.models import Incident

ACTIVE_STATUSES = ("OPEN", "IN_PROGRESS", "ESCALATION_REQUIRED")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS incidents (
    incident_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    component TEXT NOT NULL,
    severity TEXT NOT NULL CHECK (severity IN ('P0', 'P1', 'P2', 'P3')),
    status TEXT NOT NULL CHECK (
        status IN ('OPEN', 'IN_PROGRESS', 'ESCALATION_REQUIRED', 'RESOLVED')
    ),
    created_at TEXT NOT NULL,
    resolved_at TEXT,
    duplicate_group_key TEXT,
    recommended_team TEXT
)
"""

_INDEX = (
    "CREATE INDEX IF NOT EXISTS idx_incidents_component_status "
    "ON incidents (component, status)"
)

_INDEX_DUP = (
    "CREATE INDEX IF NOT EXISTS idx_incidents_dup_key "
    "ON incidents (duplicate_group_key, status)"
)

# SQL estático y parametrizado por variante (remediación S608, H009): nada de
# f-strings ni construcción dinámica; cada consulta es una constante completa.
# Paridad semántica exacta con SQLite (ADR-004): solo cambia el marcador `%s`.
_UPSERT = (
    "INSERT INTO incidents "
    "(incident_id, title, component, severity, status, "
    "created_at, resolved_at, duplicate_group_key, recommended_team) "
    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) "
    "ON CONFLICT (incident_id) DO UPDATE SET "
    "title = EXCLUDED.title, component = EXCLUDED.component, "
    "severity = EXCLUDED.severity, status = EXCLUDED.status, "
    "created_at = EXCLUDED.created_at, resolved_at = EXCLUDED.resolved_at, "
    "duplicate_group_key = EXCLUDED.duplicate_group_key, "
    "recommended_team = EXCLUDED.recommended_team"
)

_SELECT_BY_ID = (
    "SELECT incident_id, title, component, severity, status, "
    "created_at, resolved_at, duplicate_group_key, recommended_team "
    "FROM incidents WHERE incident_id = %s"
)

_SELECT_ACTIVE_BY_DUP_KEY = (
    "SELECT incident_id, title, component, severity, status, "
    "created_at, resolved_at, duplicate_group_key, recommended_team "
    "FROM incidents "
    "WHERE duplicate_group_key = %s AND status IN (%s, %s, %s) "
    "ORDER BY created_at ASC"
)

_LIST_ACTIVE = (
    "SELECT incident_id, title, component, severity, status, "
    "created_at, resolved_at, duplicate_group_key, recommended_team "
    "FROM incidents WHERE status IN (%s, %s, %s)"
)

_LIST_ACTIVE_BY_COMPONENT = (
    "SELECT incident_id, title, component, severity, status, "
    "created_at, resolved_at, duplicate_group_key, recommended_team "
    "FROM incidents WHERE status IN (%s, %s, %s) AND LOWER(component) = LOWER(%s)"
)


def _row_to_incident(row: Dict[str, Any]) -> Incident:
    """Reconstruye la entidad de dominio a partir de una fila persistida."""
    return Incident(
        incident_id=row["incident_id"],
        title=row["title"],
        component=row["component"],
        severity=row["severity"],
        status=row["status"],
        created_at=datetime.fromisoformat(row["created_at"]),
        resolved_at=datetime.fromisoformat(row["resolved_at"]) if row["resolved_at"] else None,
        duplicate_group_key=row["duplicate_group_key"],
        recommended_team=row["recommended_team"],
    )


class PostgresIncidentRepository(IncidentRepositoryPort):
    """Repositorio PostgreSQL con SQL parametrizado y conexión diferida."""

    def __init__(self, conninfo: str) -> None:
        self.conninfo = conninfo
        self._conn: Optional[psycopg.Connection] = None

    def _connect(self) -> psycopg.Connection:
        """Establece la conexión en el primer uso y asegura el esquema e índices."""
        if self._conn is None or self._conn.closed:
            self._conn = psycopg.connect(self.conninfo, row_factory=dict_row)
            with self._conn.cursor() as cursor:
                cursor.execute(_SCHEMA)
                cursor.execute(_INDEX)
                cursor.execute(_INDEX_DUP)
            self._conn.commit()
        return self._conn

    def save_incident(self, incident: Incident) -> None:
        """Inserta o actualiza el incidente por su identificador (upsert)."""
        conn = self._connect()
        conn.execute(
            _UPSERT,
            (
                incident.incident_id,
                incident.title,
                incident.component,
                incident.severity,
                incident.status,
                incident.created_at.isoformat(),
                incident.resolved_at.isoformat() if incident.resolved_at else None,
                incident.duplicate_group_key,
                incident.recommended_team,
            ),
        )
        conn.commit()

    def get_incident(self, incident_id: str) -> Optional[Incident]:
        """Devuelve el incidente con el identificador dado, o None si no existe."""
        conn = self._connect()
        row = conn.execute(_SELECT_BY_ID, (incident_id,)).fetchone()
        return _row_to_incident(row) if row is not None else None

    def find_open_duplicates(self, duplicate_group_key: str) -> List[Incident]:
        """Devuelve los incidentes activos con la clave dada, del más antiguo al más reciente."""
        conn = self._connect()
        rows = conn.execute(
            _SELECT_ACTIVE_BY_DUP_KEY,
            (duplicate_group_key, *ACTIVE_STATUSES),
        ).fetchall()
        return [_row_to_incident(row) for row in rows]

    def list_active_incidents(self, component_filter: Optional[str] = None) -> List[Incident]:
        """Devuelve los incidentes activos, con filtro opcional insensible a mayúsculas."""
        conn = self._connect()
        if component_filter is None:
            rows = conn.execute(_LIST_ACTIVE, list(ACTIVE_STATUSES)).fetchall()
            return [_row_to_incident(row) for row in rows]
        rows = conn.execute(
            _LIST_ACTIVE_BY_COMPONENT,
            [*ACTIVE_STATUSES, component_filter],
        ).fetchall()
        return [_row_to_incident(row) for row in rows]

    def check_health(self) -> bool:
        """Verifica la conectividad en vivo con SELECT 1; errores del driver → False."""
        try:
            conn = self._connect()
            return conn.execute("SELECT 1").fetchone() is not None
        except psycopg.Error:
            return False
