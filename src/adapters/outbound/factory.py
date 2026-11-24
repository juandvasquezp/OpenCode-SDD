"""Selección del adaptador de persistencia activo a partir de `DATABASE_URL`.

El esquema por defecto es `sqlite:///:memory:`; un motor nuevo exige su propio
ADR previo (constitución, §2), por lo que los esquemas desconocidos fallan de
forma explícita en lugar de adivinarse. PostgreSQL está habilitado por ADR-004
(constitución v1.1.0, Principio III).
"""

import os
from typing import Optional

from src.adapters.outbound.postgres_repository import PostgresIncidentRepository
from src.adapters.outbound.sqlite_repository import SQLiteIncidentRepository
from src.application.ports import IncidentRepositoryPort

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
