"""Shim de compatibilidad para el motor de triaje movido a `src.domain.triage_rules`."""

from src.domain.triage_rules import (
    COMPONENT_DEFAULT_TEAM,
    FALLBACK_TRIAGE_RULES,
    PRIMARY_TRIAGE_RULES,
    TriageRule,
    _run_triage_audit,
    classify_incident_report,
)

__all__ = [
    "COMPONENT_DEFAULT_TEAM",
    "FALLBACK_TRIAGE_RULES",
    "PRIMARY_TRIAGE_RULES",
    "TriageRule",
    "classify_incident_report",
]

if __name__ == "__main__":
    _run_triage_audit()
