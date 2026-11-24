"""Pruebas de aceptación BDD del ciclo de vida, duplicados y auditoría de SLA (H003).

Mapean 1:1 los escenarios canónicos de specs/003-incident-lifecycle-sla/spec.md,
recorriendo los adaptadores primarios con TestClient (FastAPI) y CliRunner
(Typer), con almacenamiento aislado (`:memory:` o `tmp_path`).
"""

import json
import re
from datetime import datetime

from src.adapters.outbound.factory import create_repository
from src.application.services import IncidentService
from tests.conftest import (
    ACCOUNT_LOCKOUT_RAW_TEXT,
    DB_POOL_RAW_TEXT,
    PAYMENTS_OUTAGE_RAW_TEXT,
    SLOW_EXCEL_RAW_TEXT,
)

CREATE_PATH = "/api/v1/incidents"
SLA_PATH = "/api/v1/incidents/{incident_id}/sla"
INCIDENT_PATH = "/api/v1/incidents/{incident_id}"

AUTOGEN_ID_PATTERN = re.compile(r"^INC-[0-9A-F]{8}$")

# Escenario canónico del spec: P2 creado viernes 17:00, auditado lunes 09:00.
P2_CREATED_AT = "2026-11-06T17:00:00"
P2_REFERENCE_TIME = "2026-11-09T09:00:00"


def _create_payload(
    title: str = "Caída total del gateway de pagos",
    raw_text: str = PAYMENTS_OUTAGE_RAW_TEXT,
    **overrides,
) -> dict:
    """Cuerpo de creación con defaults canónicos y sobrescrituras por caso."""
    payload = {"title": title, "raw_text": raw_text}
    payload.update(overrides)
    return payload


# --- User Story 1: creación persistente del incidente (T007, T008) ---


def test_bdd_creacion_inicial_sin_duplicados_previos(lifecycle_client, repository):
    """Dado un almacén sin incidentes abiertos equivalentes, cuando se crea un
    incidente con título y texto válidos, entonces responde 201 con la
    clasificación completa, is_duplicate=false y duplicate_of=[]."""
    response = lifecycle_client.post(
        CREATE_PATH, json=_create_payload(incident_id="INC-3001")
    )

    assert response.status_code == 201
    body = response.json()
    assert body["incident_id"] == "INC-3001"
    assert body["title"] == "Caída total del gateway de pagos"
    assert body["severity"] == "P0"
    assert body["component"] == "payments-gateway"
    assert body["status"] == "OPEN"
    assert body["recommended_team"] == "Backend-Core"
    assert body["duplicate_group_key"] == "payments-gateway:http-502-outage"
    assert body["rationale"]
    assert body["is_duplicate"] is False
    assert body["duplicate_of"] == []

    stored = repository.get_incident("INC-3001")
    assert stored is not None
    assert stored.recommended_team == "Backend-Core"
    assert stored.duplicate_group_key == "payments-gateway:http-502-outage"


def test_creacion_rechaza_titulo_y_texto_vacios(lifecycle_client, lifecycle_cli_app, cli_runner):
    """Dado un título o texto vacío o de solo espacios, cuando se intenta crear,
    entonces se rechaza con 422 (HTTP) o exit 1 (CLI) sin almacenar nada."""
    http_title = lifecycle_client.post(
        CREATE_PATH, json=_create_payload(title="   ", incident_id="INC-V1")
    )
    assert http_title.status_code == 422
    assert http_title.headers["content-type"].startswith("application/problem+json")
    assert http_title.json()["errors"][0]["field"] == "title"

    http_text = lifecycle_client.post(
        CREATE_PATH, json=_create_payload(raw_text="   ", incident_id="INC-V2")
    )
    assert http_text.status_code == 422
    assert http_text.json()["errors"][0]["field"] == "raw_text"

    cli_title = cli_runner.invoke(
        lifecycle_cli_app, ["create", "--title", "   ", "--raw-text", "texto válido"]
    )
    assert cli_title.exit_code == 1
    assert "error: title: no puede estar vacío" in cli_title.stderr

    cli_text = cli_runner.invoke(
        lifecycle_cli_app, ["create", "--title", "Título", "--raw-text", "   "]
    )
    assert cli_text.exit_code == 1
    assert "error: raw_text: no puede estar vacío" in cli_text.stderr


def test_creacion_sin_identificador_lo_autogenera(lifecycle_client):
    """Dado una creación sin identificador, cuando se crea el incidente, entonces
    el sistema autogenera un identificador único con formato INC-<HEX8>."""
    response = lifecycle_client.post(CREATE_PATH, json=_create_payload())

    assert response.status_code == 201
    incident_id = response.json()["incident_id"]
    assert AUTOGEN_ID_PATTERN.match(incident_id)


def test_creacion_con_identificador_existente_rechaza_conflicto(
    lifecycle_client, lifecycle_cli_app, cli_runner, repository
):
    """Dado un identificador ya registrado, cuando se intenta crear otro incidente
    con ese mismo identificador, entonces se rechaza con 409 (HTTP) o exit 1
    (CLI) y el existente queda intacto."""
    first = lifecycle_client.post(
        CREATE_PATH, json=_create_payload(incident_id="INC-3002")
    )
    assert first.status_code == 201

    second = lifecycle_client.post(
        CREATE_PATH, json=_create_payload(title="Reporte distinto", incident_id="INC-3002")
    )
    assert second.status_code == 409
    assert second.headers["content-type"].startswith("application/problem+json")

    stored = repository.get_incident("INC-3002")
    assert stored is not None
    assert stored.title == "Caída total del gateway de pagos"

    cli_conflict = cli_runner.invoke(
        lifecycle_cli_app,
        [
            "create",
            "--title",
            "Reporte distinto",
            "--raw-text",
            PAYMENTS_OUTAGE_RAW_TEXT,
            "--incident-id",
            "INC-3002",
        ],
    )
    assert cli_conflict.exit_code == 1
    assert "error: incident_id: ya existe un incidente con ese identificador" in (
        cli_conflict.stderr
    )


def test_creacion_con_estado_invalido_rechaza_422(lifecycle_client):
    """Dado un estado fuera del vocabulario cerrado, cuando se crea el incidente,
    entonces la creación se rechaza con 422 identificando el campo."""
    response = lifecycle_client.post(
        CREATE_PATH, json=_create_payload(incident_id="INC-3003", status="CLOSED")
    )

    assert response.status_code == 422
    assert response.json()["errors"][0]["field"] == "status"


def test_creacion_sin_regla_de_triaje_es_error_explicito(
    lifecycle_service, repository, monkeypatch
):
    """Dado un reporte al que no se aplica ninguna regla de triaje, cuando se
    intenta crear, entonces se rechaza con un error explícito y nada queda
    almacenado.

    Con el triaje vigente `fallback-reporting` captura cualquier texto, por lo
    que el fallo de clasificación se simula reemplazando el clasificador: el
    contrato verificado es que el error es explícito y el almacén queda vacío.
    """
    import src.application.services as services_module

    def _no_rule_applies(incident_id: str, raw_text: str):
        raise RuntimeError(f"No se pudo determinar una regla de triaje para {incident_id}")

    monkeypatch.setattr(services_module, "classify_incident_report", _no_rule_applies)

    # `raise_server_exceptions=False`: el contrato a verificar es la respuesta
    # 500 problem+json del adaptador, no la excepción propagada.
    from fastapi.testclient import TestClient

    from src.adapters.inbound.api.app import create_app

    client = TestClient(
        create_app(service=lifecycle_service), raise_server_exceptions=False
    )
    response = client.post(
        CREATE_PATH,
        json=_create_payload(
            title="Reporte ambiguo",
            raw_text="qwerty zzz sin palabras reconocibles",
            incident_id="INC-3004",
        ),
    )

    assert response.status_code == 500
    assert response.headers["content-type"].startswith("application/problem+json")
    assert repository.list_active_incidents() == []


def test_creacion_durable_entre_sesiones(tmp_path, monkeypatch):
    """Dado un incidente creado sobre un almacén de archivo, cuando se abre una
    segunda instancia del repositorio, entonces el registro sobrevive al
    proceso que lo creó (SC-001)."""
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/h003-durability.db")

    first_service = IncidentService(repository=create_repository())
    created = first_service.create_incident(
        title="Incidente persistente",
        raw_text=PAYMENTS_OUTAGE_RAW_TEXT,
        incident_id="INC-DURABLE",
        created_at="2026-11-24T09:00:00",
    )
    assert created["incident_id"] == "INC-DURABLE"

    second_repository = create_repository()
    stored = second_repository.get_incident("INC-DURABLE")
    assert stored is not None
    assert stored.title == "Incidente persistente"
    assert stored.recommended_team == "Backend-Core"


def test_creacion_directa_como_resuelto(lifecycle_client, repository):
    """Dado un incidente creado directamente con estado resuelto, cuando se
    consulta el almacén, entonces queda sin marca de resolución y nunca cuenta
    como duplicado abierto (caso borde del spec)."""
    response = lifecycle_client.post(
        CREATE_PATH,
        json=_create_payload(
            title="Exportación lenta ya atendida",
            raw_text=SLOW_EXCEL_RAW_TEXT,
            incident_id="INC-RESOLVED-1",
            status="RESOLVED",
        ),
    )

    assert response.status_code == 201
    assert response.json()["status"] == "RESOLVED"

    stored = repository.get_incident("INC-RESOLVED-1")
    assert stored is not None
    assert stored.resolved_at is None
    duplicates = repository.find_open_duplicates(stored.duplicate_group_key)
    assert all(duplicate.incident_id != "INC-RESOLVED-1" for duplicate in duplicates)


# --- User Story 2: aviso de duplicado equivalente abierto (T013, T014) ---


def test_bdd_deteccion_de_duplicado_abierto(lifecycle_client):
    """Dado un incidente abierto por caída del gateway de pagos, cuando llega un
    reporte equivalente (misma clave de agrupación), entonces la creación
    responde 201 con is_duplicate=true y duplicate_of contiene el identificador
    del incidente existente."""
    first = lifecycle_client.post(
        CREATE_PATH, json=_create_payload(incident_id="INC-4001")
    )
    assert first.status_code == 201
    assert first.json()["is_duplicate"] is False

    second = lifecycle_client.post(
        CREATE_PATH,
        json=_create_payload(
            title="Pagos rechazados en toda la plataforma",
            incident_id="INC-4002",
        ),
    )

    assert second.status_code == 201
    body = second.json()
    assert body["is_duplicate"] is True
    assert body["duplicate_of"] == ["INC-4001"]


def test_bdd_duplicado_resuelto_no_genera_aviso(lifecycle_client, seed_incident):
    """Dado un incidente equivalente que ya fue resuelto, cuando llega un reporte
    con la misma clave de agrupación, entonces no hay aviso de duplicado: solo
    los incidentes no resueltos cuentan como duplicados abiertos."""
    seed_incident(
        incident_id="INC-RES-LOCKOUT",
        title="Bloqueo de cuenta ya atendido",
        component="auth-identity",
        severity="P3",
        status="RESOLVED",
        created_at=datetime(2026, 11, 20, 9, 0, 0),
        duplicate_group_key="auth-identity:account-lockout",
        recommended_team="Security-IAM",
    )

    response = lifecycle_client.post(
        CREATE_PATH,
        json=_create_payload(
            title="Usuario bloqueado",
            raw_text=ACCOUNT_LOCKOUT_RAW_TEXT,
            incident_id="INC-4003",
        ),
    )

    assert response.status_code == 201
    assert response.json()["is_duplicate"] is False
    assert response.json()["duplicate_of"] == []


def test_bdd_duplicado_ordenado_del_mas_antiguo(lifecycle_client, seed_incident):
    """Dados dos incidentes abiertos equivalentes de distinta antigüedad, cuando
    llega un tercer reporte con la misma clave de agrupación, entonces
    duplicate_of lista ambos identificadores del más antiguo al más reciente."""
    seed_incident(
        incident_id="INC-POOL-OLD",
        title="Pool de conexiones agotado (antiguo)",
        component="database-cluster",
        severity="P1",
        status="OPEN",
        created_at=datetime(2026, 11, 20, 9, 0, 0),
        duplicate_group_key="database-cluster:connection-pool-exhaustion",
        recommended_team="Data-DBA",
    )
    seed_incident(
        incident_id="INC-POOL-NEW",
        title="Pool de conexiones agotado (reciente)",
        component="database-cluster",
        severity="P1",
        status="IN_PROGRESS",
        created_at=datetime(2026, 11, 21, 10, 0, 0),
        duplicate_group_key="database-cluster:connection-pool-exhaustion",
        recommended_team="Data-DBA",
    )

    response = lifecycle_client.post(
        CREATE_PATH,
        json=_create_payload(
            title="PostgreSQL saturado",
            raw_text=DB_POOL_RAW_TEXT,
            incident_id="INC-4004",
        ),
    )

    assert response.status_code == 201
    body = response.json()
    assert body["is_duplicate"] is True
    assert body["duplicate_of"] == ["INC-POOL-OLD", "INC-POOL-NEW"]


# --- User Story 3: auditoría de SLA reproducible (T015-T019) ---


def _create_p2_slow_excel(lifecycle_client, incident_id="INC-5001"):
    """Crea el incidente P2 canónico del spec (viernes 17:00, exportación lenta)."""
    response = lifecycle_client.post(
        CREATE_PATH,
        json=_create_payload(
            title="Exportación mensual a Excel lenta",
            raw_text=SLOW_EXCEL_RAW_TEXT,
            incident_id=incident_id,
            created_at=P2_CREATED_AT,
        ),
    )
    assert response.status_code == 201
    return response.json()


def test_bdd_auditoria_determinista_horario_habil(lifecycle_client):
    """Dado un incidente P2 registrado el viernes 2026-11-06T17:00:00, cuando
    audito su SLA con referencia el lunes 2026-11-09T09:00:00, entonces devuelve
    elapsed_minutes=120, allowed_minutes=480, remaining_minutes=360,
    is_breached=false y requires_escalation=false; repetir produce idéntico."""
    _create_p2_slow_excel(lifecycle_client)

    response = lifecycle_client.get(
        SLA_PATH.format(incident_id="INC-5001"),
        params={"reference_time": P2_REFERENCE_TIME},
    )

    assert response.status_code == 200
    body = response.json()
    assert body == {
        "incident_id": "INC-5001",
        "severity": "P2",
        "elapsed_minutes": 120,
        "allowed_minutes": 480,
        "remaining_minutes": 360,
        "is_breached": False,
        "requires_escalation": False,
    }

    repeat = lifecycle_client.get(
        SLA_PATH.format(incident_id="INC-5001"),
        params={"reference_time": P2_REFERENCE_TIME},
    )
    assert repeat.json() == body


def test_bdd_auditoria_posterior_al_vencimiento(lifecycle_client):
    """Dado un incidente P2 registrado el viernes 17:00, cuando audito su SLA
    con una referencia posterior al vencimiento, entonces la auditoría muestra
    el SLA incumplido y requiere escalamiento."""
    _create_p2_slow_excel(lifecycle_client)

    response = lifecycle_client.get(
        SLA_PATH.format(incident_id="INC-5001"),
        params={"reference_time": "2026-11-13T09:00:00"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["elapsed_minutes"] == 2520
    assert body["is_breached"] is True
    assert body["requires_escalation"] is True


def test_bdd_auditoria_id_inexistente(lifecycle_client, lifecycle_cli_app, cli_runner):
    """Dado un identificador de incidente que no está registrado, cuando audito
    su SLA, entonces la consulta responde 404 (HTTP) o exit 1 (CLI), sin
    resultado parcial."""
    http_response = lifecycle_client.get(SLA_PATH.format(incident_id="INC-INEXISTENTE"))
    assert http_response.status_code == 404
    assert http_response.headers["content-type"].startswith("application/problem+json")

    cli_result = cli_runner.invoke(
        lifecycle_cli_app, ["sla", "--incident-id", "INC-INEXISTENTE"]
    )
    assert cli_result.exit_code == 1
    assert "error: incident_id: no existe el incidente" in cli_result.stderr


def test_bdd_auditoria_referencia_anterior_a_creacion(
    lifecycle_client, lifecycle_cli_app, cli_runner
):
    """Dada una marca de referencia anterior a la creación del incidente, cuando
    audito su SLA, entonces la consulta se rechaza con 422 (HTTP) o exit 1
    (CLI), nunca con minutos negativos."""
    _create_p2_slow_excel(lifecycle_client, incident_id="INC-5002")

    http_response = lifecycle_client.get(
        SLA_PATH.format(incident_id="INC-5002"),
        params={"reference_time": "2020-01-01T00:00:00"},
    )
    assert http_response.status_code == 422
    assert http_response.headers["content-type"].startswith("application/problem+json")
    assert http_response.json()["errors"][0]["field"] == "reference_time"

    cli_result = cli_runner.invoke(
        lifecycle_cli_app,
        [
            "sla",
            "--incident-id",
            "INC-5002",
            "--reference-time",
            "2020-01-01T00:00:00",
        ],
    )
    assert cli_result.exit_code == 1
    assert "error: reference_time:" in cli_result.stderr


# --- User Story 5: paridad entre web y terminal (T020, T021) ---


def test_bdd_operacion_equivalente_cli(cli_runner):
    """Dado el mismo reporte sobre almacenes idénticos y aislados (uno por
    interfaz, sembrados con el mismo duplicado abierto), cuando lo creo por HTTP
    y por CLI, entonces ambas respuestas son idénticas campo por campo; y la
    auditoría del mismo incidente con la misma referencia también lo es."""
    from fastapi.testclient import TestClient

    from src.adapters.inbound.api.app import create_app
    from src.adapters.inbound.cli import create_cli
    from src.domain.models import Incident

    repositories = [create_repository(), create_repository()]
    for repository in repositories:
        repository.save_incident(
            Incident(
                incident_id="INC-PARITY-SEED",
                title="Caída del gateway ya reportada",
                component="payments-gateway",
                severity="P0",
                status="OPEN",
                created_at=datetime(2026, 11, 24, 8, 0, 0),
                recommended_team="Backend-Core",
                duplicate_group_key="payments-gateway:http-502-outage",
            )
        )

    http_client = TestClient(
        create_app(service=IncidentService(repository=repositories[0]))
    )
    cli_app = create_cli(service=IncidentService(repository=repositories[1]))

    http_body = http_client.post(
        CREATE_PATH,
        json=_create_payload(incident_id="INC-PARITY", created_at="2026-11-24T09:00:00"),
    ).json()

    cli_result = cli_runner.invoke(
        cli_app,
        [
            "create",
            "--title",
            "Caída total del gateway de pagos",
            "--raw-text",
            PAYMENTS_OUTAGE_RAW_TEXT,
            "--incident-id",
            "INC-PARITY",
            "--created-at",
            "2026-11-24T09:00:00",
        ],
    )
    assert cli_result.exit_code == 0
    assert json.loads(cli_result.stdout) == http_body
    assert http_body["is_duplicate"] is True
    assert http_body["duplicate_of"] == ["INC-PARITY-SEED"]

    sla_reference = "2026-11-24T10:00:00"
    http_sla = http_client.get(
        SLA_PATH.format(incident_id="INC-PARITY"),
        params={"reference_time": sla_reference},
    ).json()
    cli_sla = cli_runner.invoke(
        cli_app,
        ["sla", "--incident-id", "INC-PARITY", "--reference-time", sla_reference],
    )
    assert cli_sla.exit_code == 0
    assert json.loads(cli_sla.stdout) == http_sla


def test_cli_errores_y_formato(lifecycle_cli_app, cli_runner):
    """Dada la CLI, las entradas inválidas de create y sla salen con exit 1 y el
    error del campo en stderr con el formato heredado."""
    empty_title = cli_runner.invoke(
        lifecycle_cli_app, ["create", "--title", "   ", "--raw-text", "texto válido"]
    )
    assert empty_title.exit_code == 1
    assert "error: title: no puede estar vacío" in empty_title.stderr

    bad_reference = cli_runner.invoke(
        lifecycle_cli_app,
        ["sla", "--incident-id", "INC-X", "--reference-time", "no-una-fecha"],
    )
    assert bad_reference.exit_code == 1
    assert "error: reference_time: debe estar en formato ISO 8601" in bad_reference.stderr


# --- User Story 4: ciclo de vida consultable (T022-T026) ---


def test_bdd_consulta_ciclo_de_vida(lifecycle_client, lifecycle_cli_app, cli_runner):
    """Dado un incidente registrado, cuando consulto su ciclo de vida por
    identificador, entonces obtengo estado, clasificación y marcas de tiempo;
    un identificador no registrado responde 404 (HTTP) o exit 1 (CLI)."""
    lifecycle_client.post(
        CREATE_PATH,
        json=_create_payload(
            title="Exportación lenta",
            raw_text=SLOW_EXCEL_RAW_TEXT,
            incident_id="INC-6001",
            created_at="2026-11-23T12:00:00",
        ),
    )

    http_response = lifecycle_client.get(INCIDENT_PATH.format(incident_id="INC-6001"))
    assert http_response.status_code == 200
    http_body = http_response.json()
    assert http_body == {
        "incident_id": "INC-6001",
        "title": "Exportación lenta",
        "component": "reporting-api",
        "severity": "P2",
        "status": "OPEN",
        "recommended_team": "Backend-Core",
        "duplicate_group_key": "reporting-api:slow-excel-export",
        "created_at": "2026-11-23T12:00:00",
        "resolved_at": None,
    }

    cli_result = cli_runner.invoke(lifecycle_cli_app, ["show", "--incident-id", "INC-6001"])
    assert cli_result.exit_code == 0
    assert json.loads(cli_result.stdout) == http_body

    not_found_http = lifecycle_client.get(INCIDENT_PATH.format(incident_id="INC-INEXISTENTE"))
    assert not_found_http.status_code == 404
    assert not_found_http.headers["content-type"].startswith("application/problem+json")

    not_found_cli = cli_runner.invoke(
        lifecycle_cli_app, ["show", "--incident-id", "INC-INEXISTENTE"]
    )
    assert not_found_cli.exit_code == 1
    assert "error: incident_id: no existe el incidente" in not_found_cli.stderr
