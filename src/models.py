"""Shim de compatibilidad para los tipos de dominio movidos a `src.domain.models`."""

from src.domain.models import (
    VALID_DUPLICATE_GROUP_KEYS,
    VALID_TEAMS,
    Incident,
    IncidentStatus,
    SLAEvaluation,
    SLARule,
    SeverityLevel,
    TeamName,
    TriageResult,
)

__all__ = [
    "VALID_DUPLICATE_GROUP_KEYS",
    "VALID_TEAMS",
    "Incident",
    "IncidentStatus",
    "SLAEvaluation",
    "SLARule",
    "SeverityLevel",
    "TeamName",
    "TriageResult",
]
