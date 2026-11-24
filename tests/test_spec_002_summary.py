"""Pruebas de aceptación BDD del resumen de incidentes activos (spec 002)."""

import json
import time
from datetime import datetime

from src.adapters.outbound.sqlite_repository import SQLiteIncidentRepository
from src.application.ports import IncidentRepositoryPort
from src.application.services import IncidentService
from src.domain.models import Incident
from tests.conftest import SUMMARY_REFERENCE_TIME

SUMMARY_PATH = "/api/v1/incidents/summary"


# --- Cumplimiento del puerto (foundational, T010) ---


def test_sqlite_repository_cumple_incident_repository_port():
    """Dado el adaptador SQLite de persistencia, cumple el contrato IncidentRepositoryPort."""
    repository = SQLiteIncidentRepository(database=":memory:")
    assert isinstance(repository, IncidentRepositoryPort)


# --- User Story 1: resumen global por HTTP (T012, T013) ---


def test_bdd_resumen_global_excluyendo_resueltos(summary_client, seeded_repository):
    """Dado incidentes activos y resueltos almacenados, al consultar el resumen sin filtro,
    solo los activos aparecen y ningún RESOLVED."""
    response = summary_client.get(
        SUMMARY_PATH, params={"reference_time": SUMMARY_REFERENCE_TIME}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["total_active"] == 5
    assert body["breached_count"] == 1
    assert len(body["incidents"]) == 5
    assert all(
        item["status"] in {"OPEN", "IN_PROGRESS", "ESCALATION_REQUIRED"}
        for item in body["incidents"]
    )
    incident_ids = {item["incident_id"] for item in body["incidents"]}
    assert "INC-2005" not in incident_ids


def test_bdd_caso_vacio_responde_con_ceros(summary_client):
    """Dado un almacén sin incidentes activos, la consulta responde 200 OK con ceros."""
    response = summary_client.get(SUMMARY_PATH)
    assert response.status_code == 200
    assert response.json() == {"total_active": 0, "breached_count": 0, "incidents": []}


# --- User Story 2: detalle operativo con escalamiento (T017, T018) ---


def test_bdd_escalamiento_preventivo_al_75_por_ciento(summary_client, seeded_repository):
    """Dado un incidente P0 que alcanzó el umbral preventivo sin incumplir su SLA,
    requiere escalamiento."""
    body = summary_client.get(
        SUMMARY_PATH, params={"reference_time": SUMMARY_REFERENCE_TIME}
    ).json()
    item = next(
        incident for incident in body["incidents"] if incident["incident_id"] == "INC-2001"
    )
    assert item["elapsed_minutes"] == 60
    assert item["requires_escalation"] is True


def test_bdd_incumplimiento_estricto(summary_client, seeded_repository):
    """Dado un incidente con minutos exactamente iguales a su máximo de resolución,
    no está incumplido: se marca solo al superarlo."""
    body = summary_client.get(
        SUMMARY_PATH, params={"reference_time": SUMMARY_REFERENCE_TIME}
    ).json()
    # INC-2001 (P0) tiene 60 minutos consumidos, exactamente su máximo: no incumple.
    # Solo INC-2002 (P1, 480 > 240) incumple.
    assert body["breached_count"] == 1
    breached = next(
        incident for incident in body["incidents"] if incident["incident_id"] == "INC-2002"
    )
    assert breached["requires_escalation"] is True


def test_bdd_minutos_por_cobertura_y_orden(summary_client, seeded_repository):
    """Dado incidentes de distintas severidades, los minutos siguen la cobertura vigente
    y el detalle llega ordenado por severidad y antigüedad."""
    body = summary_client.get(
        SUMMARY_PATH, params={"reference_time": SUMMARY_REFERENCE_TIME}
    ).json()
    items = body["incidents"]
    assert [item["incident_id"] for item in items] == [
        "INC-2001",
        "INC-2002",
        "INC-2006",
        "INC-2003",
        "INC-2004",
    ]
    by_id = {item["incident_id"]: item for item in items}
    assert by_id["INC-2001"]["elapsed_minutes"] == 60  # P0: reloj 24x7
    assert by_id["INC-2002"]["elapsed_minutes"] == 480  # P1: reloj 24x7
    assert by_id["INC-2003"]["elapsed_minutes"] == 240  # P2: hábiles L-V 08:00-18:00
    assert by_id["INC-2006"]["elapsed_minutes"] == 240  # P2: el fin de semana no consume SLA
    assert by_id["INC-2004"]["elapsed_minutes"] == 600  # P3: hábiles desde el viernes
    assert by_id["INC-2003"]["requires_escalation"] is False
    assert by_id["INC-2004"]["requires_escalation"] is False


# --- User Story 3: filtro opcional por componente (T020, T021) ---


def test_bdd_resumen_filtrado_por_componente(summary_client, seeded_repository):
    """Dado incidentes activos de varios componentes, al filtrar por uno,
    el detalle y los totales corresponden al subconjunto."""
    response = summary_client.get(
        SUMMARY_PATH,
        params={"component": "payments-gateway", "reference_time": SUMMARY_REFERENCE_TIME},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["total_active"] == 2
    assert body["breached_count"] == 1
    assert {item["incident_id"] for item in body["incidents"]} == {"INC-2001", "INC-2002"}
    assert all(item["component"] == "payments-gateway" for item in body["incidents"])


def test_bdd_filtro_insensible_y_validacion(summary_client, seeded_repository):
    """Dado un filtro con mayúsculas distintas coincide; sin coincidencias responde ceros;
    filtro vacío o reference_time inválido se rechazan con 422."""
    upper = summary_client.get(
        SUMMARY_PATH,
        params={"component": "PAYMENTS-GATEWAY", "reference_time": SUMMARY_REFERENCE_TIME},
    )
    assert upper.status_code == 200
    assert upper.json()["total_active"] == 2

    no_match = summary_client.get(SUMMARY_PATH, params={"component": "nonexistent"})
    assert no_match.status_code == 200
    assert no_match.json() == {"total_active": 0, "breached_count": 0, "incidents": []}

    empty_filter = summary_client.get(SUMMARY_PATH, params={"component": "   "})
    assert empty_filter.status_code == 422
    assert empty_filter.json()["errors"][0]["field"] == "component"

    bad_reference = summary_client.get(
        SUMMARY_PATH, params={"reference_time": "no-una-fecha"}
    )
    assert bad_reference.status_code == 422
    assert bad_reference.json()["errors"][0]["field"] == "reference_time"


# --- User Story 4: paridad entre web y terminal (T023, T024) ---


def test_bdd_consulta_equivalente_por_cli(
    summary_cli_app, cli_runner, summary_client, seeded_repository
):
    """Dado el mismo almacén y marca de referencia, la CLI imprime exactamente
    el mismo resumen que HTTP."""
    http_body = summary_client.get(
        SUMMARY_PATH,
        params={"component": "payments-gateway", "reference_time": SUMMARY_REFERENCE_TIME},
    ).json()
    result = cli_runner.invoke(
        summary_cli_app,
        ["summary", "--component", "payments-gateway", "--reference-time", SUMMARY_REFERENCE_TIME],
    )
    assert result.exit_code == 0
    assert json.loads(result.stdout) == http_body


def test_cli_errores_y_formato(summary_cli_app, cli_runner, seeded_repository):
    """Dada la CLI, la salida exitosa es una línea JSON; las entradas inválidas
    salen con exit 1 y el error del campo en stderr."""
    ok = cli_runner.invoke(
        summary_cli_app, ["summary", "--reference-time", SUMMARY_REFERENCE_TIME]
    )
    assert ok.exit_code == 0
    assert json.loads(ok.stdout)["total_active"] == 5

    empty_component = cli_runner.invoke(summary_cli_app, ["summary", "--component", "   "])
    assert empty_component.exit_code == 1
    assert "error: component: no puede estar vacío" in empty_component.stderr

    bad_reference = cli_runner.invoke(
        summary_cli_app, ["summary", "--reference-time", "no-una-fecha"]
    )
    assert bad_reference.exit_code == 1
    assert "error: reference_time: debe estar en formato ISO 8601" in bad_reference.stderr


# --- Rendimiento (SC-004, T029) ---


def test_rendimiento_resumen_10_mil_incidentes(repository):
    """Dado un almacén de 10.000 incidentes, el resumen responde en menos de 2 segundos."""
    base = datetime(2026, 11, 23, 8, 0, 0)
    for index in range(10_000):
        status = "OPEN" if index < 5_000 else "RESOLVED"
        repository.save_incident(
            Incident(
                incident_id=f"INC-{index:05d}",
                title=f"Incidente {index}",
                component=f"comp-{index % 10}",
                severity="P2",
                status=status,
                created_at=base,
            )
        )
    service = IncidentService(repository=repository)

    started = time.perf_counter()
    summary = service.get_active_incidents_summary(reference_time=SUMMARY_REFERENCE_TIME)
    elapsed = time.perf_counter() - started
    assert summary["total_active"] == 5_000
    assert elapsed < 2.0

    started = time.perf_counter()
    filtered = service.get_active_incidents_summary(
        component_filter="comp-3", reference_time=SUMMARY_REFERENCE_TIME
    )
    elapsed_filtered = time.perf_counter() - started
    assert filtered["total_active"] == 500
    assert elapsed_filtered < 2.0
