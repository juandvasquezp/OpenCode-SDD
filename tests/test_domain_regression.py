"""Regresión de los 10 casos canónicos tras la migración al dominio."""

from typing import Dict, Tuple

import pytest

from src.application.services import IncidentService


EXPECTED_RESULTS: Dict[str, Tuple[str, str, str, str]] = {
    "INC-1001": (
        "P0",
        "payments-gateway",
        "Backend-Core",
        "payments-gateway:http-502-outage",
    ),
    "INC-1002": (
        "P3",
        "auth-identity",
        "Security-IAM",
        "auth-identity:account-lockout",
    ),
    "INC-1003": (
        "P2",
        "reporting-api",
        "Backend-Core",
        "reporting-api:high-latency-large-dataset",
    ),
    "INC-1004": (
        "P3",
        "frontend-ui",
        "Backend-Core",
        "frontend-ui:ui-styling-request",
    ),
    "INC-1005": (
        "P1",
        "database-cluster",
        "Data-DBA",
        "database-cluster:connection-pool-exhaustion",
    ),
    "INC-1006": (
        "P0",
        "payments-gateway",
        "Backend-Core",
        "payments-gateway:http-502-outage",
    ),
    "INC-1007": (
        "P0",
        "reporting-api",
        "Security-IAM",
        "reporting-api:idor-cross-tenant-exposure",
    ),
    "INC-1008": (
        "P2",
        "reporting-api",
        "Backend-Core",
        "reporting-api:high-latency-large-dataset",
    ),
    "INC-1009": (
        "P2",
        "reporting-api",
        "Backend-Core",
        "reporting-api:slow-excel-export",
    ),
    "INC-1010": (
        "P3",
        "infra-certificates",
        "Platform-SRE",
        "infra-certificates:tls-certificate-expiry",
    ),
}


@pytest.mark.parametrize(("incident_id", "expected"), EXPECTED_RESULTS.items())
def test_casos_canonicos_conservan_su_clasificacion(
    incident_id: str,
    expected: Tuple[str, str, str, str],
    raw_text_by_id: Dict[str, str],
) -> None:
    """Los mismos 10 casos producen idéntica severidad, componente, equipo y clave."""
    result = IncidentService().triage_incident(incident_id, raw_text_by_id[incident_id])

    assert (
        result.severity,
        result.component,
        result.recommended_team,
        result.duplicate_group_key,
    ) == expected
