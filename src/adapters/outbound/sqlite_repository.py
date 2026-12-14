"""Adaptador secundario de persistencia SQLite de incidentes.

Implementa la Opción A de ADR-001: filtrado SQL con predicados parametrizados
sobre `component` y `status`, índices compuestos `(component, status)` y
`(duplicate_group_key, status)`, y sin tabla `sla_policies` — la evaluación de
SLA vive solo en el dominio (constitución, Principio I). La clasificación
(equipo recomendado y clave de agrupación) se persiste desde la entidad. El
módulo legado `src/incident_repository.py` permanece congelado con su deuda
documentada.
"""

import sqlite3
from datetime import datetime
from typing import List, Optional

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
_INSERT_OR_REPLACE = (
    "INSERT OR REPLACE INTO incidents "
    "(incident_id, title, component, severity, status, "
    "created_at, resolved_at, duplicate_group_key, recommended_team) "
    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)"
)

_SELECT_BY_ID = (
    "SELECT incident_id, title, component, severity, status, "
    "created_at, resolved_at, duplicate_group_key, recommended_team "
    "FROM incidents WHERE incident_id = ?"
)

_SELECT_ACTIVE_BY_DUP_KEY = (
    "SELECT incident_id, title, component, severity, status, "
    "created_at, resolved_at, duplicate_group_key, recommended_team "
    "FROM incidents "
    "WHERE duplicate_group_key = ? AND status IN (?, ?, ?) "
    "ORDER BY created_at ASC"
)

_LIST_ACTIVE = (
    "SELECT incident_id, title, component, severity, status, "
    "created_at, resolved_at, duplicate_group_key, recommended_team "
    "FROM incidents WHERE status IN (?, ?, ?)"
)

_LIST_ACTIVE_BY_COMPONENT = (
    "SELECT incident_id, title, component, severity, status, "
    "created_at, resolved_at, duplicate_group_key, recommended_team "
    "FROM incidents WHERE status IN (?, ?, ?) AND LOWER(component) = LOWER(?)"
)


def _row_to_incident(row: sqlite3.Row) -> Incident:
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


class SQLiteIncidentRepository(IncidentRepositoryPort):
    """Repositorio SQLite con consultas parametrizadas y almacenamiento configurable."""

    def __init__(self, database: str = ":memory:") -> None:
        # `check_same_thread=False`: los endpoints síncronos de FastAPI corren
        # en un pool de hilos distinto al de creación de la aplicación.
        self.conn = sqlite3.connect(database, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute(_SCHEMA)
        self.conn.execute(_INDEX)
        self.conn.execute(_INDEX_DUP)
        self._migrate_recommended_team()
        self.conn.commit()

    def _migrate_recommended_team(self) -> None:
        """Añade `recommended_team` a almacenes de archivo creados antes de H003."""
        columns = {row["name"] for row in self.conn.execute("PRAGMA table_info(incidents)")}
        if "recommended_team" not in columns:
            self.conn.execute("ALTER TABLE incidents ADD COLUMN recommended_team TEXT")

    def save_incident(self, incident: Incident) -> None:
        """Inserta o reemplaza el incidente por su identificador."""
        self.conn.execute(
            _INSERT_OR_REPLACE,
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
        self.conn.commit()

    def get_incident(self, incident_id: str) -> Optional[Incident]:
        """Devuelve el incidente con el identificador dado, o None si no existe."""
        row = self.conn.execute(_SELECT_BY_ID, (incident_id,)).fetchone()
        return _row_to_incident(row) if row is not None else None

    def find_open_duplicates(self, duplicate_group_key: str) -> List[Incident]:
        """Devuelve los incidentes activos con la clave dada, del más antiguo al más reciente."""
        rows = self.conn.execute(
            _SELECT_ACTIVE_BY_DUP_KEY,
            (duplicate_group_key, *ACTIVE_STATUSES),
        ).fetchall()
        return [_row_to_incident(row) for row in rows]

    def list_active_incidents(self, component_filter: Optional[str] = None) -> List[Incident]:
        """Devuelve los incidentes activos, con filtro opcional insensible a mayúsculas."""
        if component_filter is None:
            rows = self.conn.execute(_LIST_ACTIVE, list(ACTIVE_STATUSES)).fetchall()
            return [_row_to_incident(row) for row in rows]
        rows = self.conn.execute(
            _LIST_ACTIVE_BY_COMPONENT,
            [*ACTIVE_STATUSES, component_filter],
        ).fetchall()
        return [_row_to_incident(row) for row in rows]

    def check_health(self) -> bool:
        """Verifica la conectividad operativa del almacén (base de H004)."""
        return self.conn.execute("SELECT 1").fetchone() is not None
