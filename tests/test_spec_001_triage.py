"""Pruebas de aceptación BDD del Hito 001 (triaje multi-interfaz)."""

import json
from typing import Dict

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

TRIAGE_PATH = "/api/v1/incidents/triage"

EXPECTED_FIELDS = {
    "incident_id",
    "severity",
    "component",
    "recommended_team",
    "duplicate_group_key",
    "rationale",
    "consistency_ratio",
    # Campos aditivos del triaje agéntico (H007, ADR-008).
    "strategy",
    "similar_incident_ids",
}


def _post_triage(client: TestClient, incident_id: str, raw_text: str):
    return client.post(
        TRIAGE_PATH,
        json={"incident_id": incident_id, "raw_text": raw_text},
    )


def test_escenario_1_caida_critica_de_pagos_por_http(
    client: TestClient, raw_text_by_id: Dict[str, str]
) -> None:
    """Dado INC-1001, cuando se envía por HTTP, entonces responde P0 de pagos."""
    response = _post_triage(client, "INC-1001", raw_text_by_id["INC-1001"])

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json; charset=utf-8"
    assert response.headers["cache-control"] == "no-store"

    body = response.json()
    assert set(body) == EXPECTED_FIELDS
    assert body["incident_id"] == "INC-1001"
    assert body["severity"] == "P0"
    assert body["component"] == "payments-gateway"
    assert body["recommended_team"] == "Backend-Core"
    assert body["duplicate_group_key"] == "payments-gateway:http-502-outage"
    assert body["consistency_ratio"] == 1.0
    assert body["rationale"].strip()


def test_escenario_2_cuenta_individual_bloqueada(
    client: TestClient, raw_text_by_id: Dict[str, str]
) -> None:
    """Dado INC-1002, cuando se envía por HTTP, entonces responde P3 de identidad."""
    response = _post_triage(client, "INC-1002", raw_text_by_id["INC-1002"])

    assert response.status_code == 200
    body = response.json()
    assert set(body) == EXPECTED_FIELDS
    assert body["incident_id"] == "INC-1002"
    assert body["severity"] == "P3"
    assert body["severity"] != "P0"
    assert body["component"] == "auth-identity"
    assert body["recommended_team"] == "Security-IAM"
    assert body["duplicate_group_key"] == "auth-identity:account-lockout"
    assert body["consistency_ratio"] == 1.0


@pytest.mark.parametrize(
    ("payload", "expected_field"),
    [
        ({"incident_id": "INC-1001", "raw_text": " "}, "raw_text"),
        ({"incident_id": "", "raw_text": "texto de prueba"}, "incident_id"),
    ],
)
def test_escenario_3_entradas_vacias_por_http(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    payload: Dict[str, str],
    expected_field: str,
) -> None:
    """Dado un campo vacío, cuando se envía por HTTP, entonces responde 422 sin clasificar."""

    def _no_clasificar(*_args, **_kwargs):
        raise AssertionError("la clasificación no debe ejecutarse con entradas inválidas")

    monkeypatch.setattr("src.application.services.classify_incident_report", _no_clasificar)

    response = client.post(TRIAGE_PATH, json=payload)

    assert response.status_code == 422
    assert response.headers["content-type"] == "application/problem+json"

    body = response.json()
    assert body["type"] == "urn:incidentops:problem:validation-error"
    assert body["title"] == "Solicitud inválida"
    assert body["status"] == 422
    assert body["detail"]
    assert expected_field in [error["field"] for error in body["errors"]]


def test_http_json_malformado_responde_400_problem_json(client: TestClient) -> None:
    """Un cuerpo que no es JSON responde 400 con el formato de problema."""
    response = client.post(
        TRIAGE_PATH,
        content="{no es json",
        headers={"Content-Type": "application/json"},
    )

    assert response.status_code == 400
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["type"] == "urn:incidentops:problem:malformed-json"


def test_http_campo_faltante_responde_422_problem_json(client: TestClient) -> None:
    """Un campo obligatorio ausente responde 422 e identifica el campo."""
    response = client.post(TRIAGE_PATH, json={"incident_id": "INC-1001"})

    assert response.status_code == 422
    assert response.headers["content-type"] == "application/problem+json"
    assert "raw_text" in [error["field"] for error in response.json()["errors"]]


def test_escenario_4_paridad_de_la_cli(
    client: TestClient,
    cli_app,
    cli_runner: CliRunner,
    raw_text_by_id: Dict[str, str],
) -> None:
    """Dado INC-1001, cuando se ejecuta la CLI, entonces devuelve el mismo JSON que HTTP."""
    raw_text = raw_text_by_id["INC-1001"]

    result = cli_runner.invoke(
        cli_app,
        ["triage", "--incident-id", "INC-1001", "--raw-text", raw_text],
    )

    assert result.exit_code == 0
    lines = result.stdout.strip().splitlines()
    assert len(lines) == 1

    cli_body = json.loads(lines[0])
    http_body = _post_triage(client, "INC-1001", raw_text).json()

    assert cli_body == http_body
    assert set(cli_body) == EXPECTED_FIELDS
    assert cli_body["severity"] == "P0"
    assert cli_body["recommended_team"] == "Backend-Core"


@pytest.mark.parametrize(
    ("args", "expected_field"),
    [
        (
            ["triage", "--incident-id", "INC-1001", "--raw-text", " "],
            "raw_text",
        ),
        (
            ["triage", "--incident-id", "", "--raw-text", "texto de prueba"],
            "incident_id",
        ),
    ],
)
def test_escenario_5_entradas_vacias_por_cli(
    cli_app, cli_runner: CliRunner, args, expected_field: str
) -> None:
    """Dado un campo vacío, cuando se ejecuta la CLI, entonces sale 1 sin JSON."""
    result = cli_runner.invoke(cli_app, args)

    assert result.exit_code == 1
    assert result.stdout == ""
    assert f"error: {expected_field}:" in result.stderr


def test_escenario_6_contrato_completo_y_operacion_stateless(
    client: TestClient,
    cli_app,
    cli_runner: CliRunner,
    raw_text_by_id: Dict[str, str],
) -> None:
    """Dado un reporte válido, dos invocaciones producen el mismo resultado sin estado."""
    raw_text = raw_text_by_id["INC-1001"]

    first = _post_triage(client, "INC-1001", raw_text).json()
    second = _post_triage(client, "INC-1001", raw_text).json()
    assert first == second
    assert set(first) == EXPECTED_FIELDS
    assert first["consistency_ratio"] == 1.0

    result = cli_runner.invoke(
        cli_app,
        ["triage", "--incident-id", "INC-1001", "--raw-text", raw_text],
    )
    assert result.exit_code == 0
    assert json.loads(result.stdout) == first
