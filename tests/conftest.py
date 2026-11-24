"""Fixtures compartidas de las pruebas de aceptación de IncidentOps."""

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from src.adapters.inbound.api.app import create_app
from src.adapters.inbound.cli import create_cli
from src.adapters.outbound.factory import create_repository
from src.application.ports import IncidentRepositoryPort
from src.application.services import IncidentService
from src.domain.models import Incident

PROJECT_ROOT = Path(__file__).resolve().parents[1]

# Lunes dentro del horario hábil: marca de referencia determinista del resumen.
SUMMARY_REFERENCE_TIME = "2026-11-23T12:00:00"

# Reportes canónicos de los escenarios del ciclo de vida (H003): clasifican de
# forma determinista con las reglas de triaje vigentes.
PAYMENTS_OUTAGE_RAW_TEXT = (
    "Caída total del gateway de pagos: errores HTTP 502 en todos los comercios "
    "y ningún pago logra procesarse."
)
SLOW_EXCEL_RAW_TEXT = (
    "La exportación mensual a Excel tarda 40 segundos en completarse desde el "
    "reporte de facturación."
)
DB_POOL_RAW_TEXT = (
    "PostgreSQL reporta el pool de conexiones con 94% de uso y timeouts "
    "intermitentes en el nodo primario."
)
ACCOUNT_LOCKOUT_RAW_TEXT = (
    "El usuario no puede ingresar: cuenta bloqueada tras intentar acceder tres "
    "veces seguidas."
)


@pytest.fixture(scope="session")
def sample_incidents() -> List[Dict[str, Any]]:
    """Carga el fixture canónico de 10 incidentes."""
    data_path = PROJECT_ROOT / "data" / "sample_incidents.json"
    return json.loads(data_path.read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def raw_text_by_id(sample_incidents: List[Dict[str, Any]]) -> Dict[str, str]:
    """Indexa el texto crudo de cada incidente por su identificador."""
    return {item["id"]: item["raw_text"] for item in sample_incidents}


@pytest.fixture
def client() -> TestClient:
    """Cliente HTTP de la aplicación FastAPI recién creada."""
    return TestClient(create_app())


@pytest.fixture
def cli_app():
    """Aplicación Typer recién creada."""
    return create_cli()


@pytest.fixture
def cli_runner() -> CliRunner:
    """Ejecutor de comandos Typer/Click."""
    return CliRunner()


@pytest.fixture
def repository():
    """Repositorio SQLite en memoria aislado por prueba."""
    return create_repository()


@pytest.fixture
def summary_service(repository):
    """Caso de uso con repositorio en memoria para el resumen de activos."""
    return IncidentService(repository=repository)


@pytest.fixture
def summary_client(summary_service):
    """Cliente HTTP con el servicio del resumen inyectado."""
    return TestClient(create_app(service=summary_service))


@pytest.fixture
def summary_cli_app(summary_service):
    """Aplicación Typer con el servicio del resumen inyectado."""
    return create_cli(service=summary_service)


@pytest.fixture
def lifecycle_service(repository):
    """Caso de uso con repositorio en memoria para el ciclo de vida (H003)."""
    return IncidentService(repository=repository)


@pytest.fixture
def lifecycle_client(lifecycle_service):
    """Cliente HTTP con el servicio del ciclo de vida inyectado."""
    return TestClient(create_app(service=lifecycle_service))


@pytest.fixture
def lifecycle_cli_app(lifecycle_service):
    """Aplicación Typer con el servicio del ciclo de vida inyectado."""
    return create_cli(service=lifecycle_service)


class UnavailableIncidentRepository(IncidentRepositoryPort):
    """Doble de prueba que reporta el almacén como no disponible.

    `health_results` configura la secuencia de respuestas de `check_health()`
    (una por llamada), lo que permite alternar entre consultas y verificar que
    el chequeo es en vivo, sin caché (FR-005).
    """

    def __init__(self, health_results: Optional[List[bool]] = None) -> None:
        self.health_results = list(health_results or [False])
        self.health_calls = 0

    def check_health(self) -> bool:
        index = min(self.health_calls, len(self.health_results) - 1)
        self.health_calls += 1
        return self.health_results[index]

    def save_incident(self, incident: Incident) -> None:
        raise NotImplementedError("doble no-disponible: no persiste")

    def get_incident(self, incident_id: str):
        return None

    def find_open_duplicates(self, duplicate_group_key: str):
        return []

    def list_active_incidents(self, component_filter: Optional[str] = None):
        return []


@pytest.fixture
def health_service(repository):
    """Caso de uso con repositorio SQLite :memory: para el chequeo de salud."""
    return IncidentService(repository=repository)


@pytest.fixture
def health_client(health_service):
    """Cliente HTTP con el servicio del chequeo de salud inyectado."""
    return TestClient(create_app(service=health_service))


@pytest.fixture
def health_cli_app(health_service):
    """Aplicación Typer con el servicio del chequeo de salud inyectado."""
    return create_cli(service=health_service)


@pytest.fixture
def unhealthy_service():
    """Caso de uso con el doble no-disponible (check_health() falso)."""
    return IncidentService(repository=UnavailableIncidentRepository())


@pytest.fixture
def unhealthy_client(unhealthy_service):
    """Cliente HTTP con el doble no-disponible inyectado."""
    return TestClient(create_app(service=unhealthy_service))


@pytest.fixture
def unhealthy_cli_app(unhealthy_service):
    """Aplicación Typer con el doble no-disponible inyectado."""
    return create_cli(service=unhealthy_service)


@pytest.fixture
def seed_incident(repository):
    """Helper de siembra de duplicados: construye y persiste un incidente directo.

    Permite sembrar equivalentes abiertos o resueltos con una clave de
    agrupación concreta sin pasar por el triaje (estados de control de H003).
    """

    def _seed(
        *,
        incident_id: str,
        title: str,
        component: str,
        severity: str,
        status: str,
        created_at: datetime,
        duplicate_group_key: str,
        recommended_team: str,
        resolved_at=None,
    ):
        incident = Incident(
            incident_id=incident_id,
            title=title,
            component=component,
            severity=severity,
            status=status,
            created_at=created_at,
            resolved_at=resolved_at,
            recommended_team=recommended_team,
            duplicate_group_key=duplicate_group_key,
        )
        repository.save_incident(incident)
        return incident

    return _seed


@pytest.fixture
def seeded_repository(repository):
    """Siembra incidentes variados: severidades P0-P3, estados activos y RESOLVED de control.

    Con la marca de referencia `SUMMARY_REFERENCE_TIME` (lunes 12:00):
    - INC-2001 (P0, 60 min): en el máximo sin incumplir, requiere escalamiento.
    - INC-2002 (P1, 480 min): SLA incumplido (máximo 240).
    - INC-2003 (P2, 240 min hábiles): dentro del SLA, sin escalamiento.
    - INC-2004 (P3, 600 min hábiles): estado escalado, sin escalamiento derivado.
    - INC-2005 (P0, RESOLVED): control excluido del resumen.
    - INC-2006 (P2, sábado): el fin de semana no consume SLA (240 min hábiles).
    """
    seed = [
        Incident(
            incident_id="INC-2001",
            title="Caída total del gateway de pagos",
            component="payments-gateway",
            severity="P0",
            status="OPEN",
            created_at=datetime(2026, 11, 23, 11, 0, 0),
        ),
        Incident(
            incident_id="INC-2002",
            title="Errores 502 intermitentes en pagos",
            component="payments-gateway",
            severity="P1",
            status="IN_PROGRESS",
            created_at=datetime(2026, 11, 23, 4, 0, 0),
        ),
        Incident(
            incident_id="INC-2003",
            title="Bloqueos de cuenta en el login",
            component="auth",
            severity="P2",
            status="OPEN",
            created_at=datetime(2026, 11, 23, 8, 0, 0),
        ),
        Incident(
            incident_id="INC-2004",
            title="Pool de conexiones agotado",
            component="database-cluster",
            severity="P3",
            status="ESCALATION_REQUIRED",
            created_at=datetime(2026, 11, 20, 12, 0, 0),
        ),
        Incident(
            incident_id="INC-2005",
            title="Incidente resuelto de control",
            component="payments-gateway",
            severity="P0",
            status="RESOLVED",
            created_at=datetime(2026, 11, 23, 10, 0, 0),
            resolved_at=datetime(2026, 11, 23, 10, 30, 0),
        ),
        Incident(
            incident_id="INC-2006",
            title="Latencia de consultas pesadas",
            component="database-cluster",
            severity="P2",
            status="OPEN",
            created_at=datetime(2026, 11, 21, 10, 0, 0),
        ),
    ]
    for incident in seed:
        repository.save_incident(incident)
    return repository
