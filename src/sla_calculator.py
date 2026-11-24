"""Shim de compatibilidad para el motor de SLA movido a `src.domain.sla_calculator`."""

from src.domain.sla_calculator import (
    BUSINESS_DAY_END,
    BUSINESS_DAY_START,
    SLA_POLICY_TABLE,
    _run_verification,
    evaluate_sla_status,
    get_sla_rule_for_severity,
)

__all__ = [
    "BUSINESS_DAY_END",
    "BUSINESS_DAY_START",
    "SLA_POLICY_TABLE",
    "evaluate_sla_status",
    "get_sla_rule_for_severity",
]

if __name__ == "__main__":
    _run_verification()
