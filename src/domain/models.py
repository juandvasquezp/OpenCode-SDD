from dataclasses import dataclass
from datetime import datetime
from typing import FrozenSet, List, Literal, Optional, Tuple

SeverityLevel = Literal["P0", "P1", "P2", "P3"]
IncidentStatus = Literal["OPEN", "IN_PROGRESS", "ESCALATION_REQUIRED", "RESOLVED"]
TeamName = Literal["Backend-Core", "Platform-SRE", "Data-DBA", "Security-IAM"]

VALID_TEAMS: FrozenSet[str] = frozenset(
    {
        "Backend-Core",
        "Platform-SRE",
        "Data-DBA",
        "Security-IAM",
    }
)

VALID_DUPLICATE_GROUP_KEYS: FrozenSet[str] = frozenset(
    {
        "payments-gateway:http-502-outage",
        "auth-identity:account-lockout",
        "reporting-api:high-latency-large-dataset",
        "reporting-api:idor-cross-tenant-exposure",
        "reporting-api:slow-excel-export",
        "database-cluster:connection-pool-exhaustion",
        "infra-certificates:tls-certificate-expiry",
        "frontend-ui:ui-styling-request",
    }
)


@dataclass
class SLARule:
    """Define el acuerdo de nivel de servicio (SLA) para un nivel de severidad."""

    severity: SeverityLevel
    max_resolution_minutes: int
    operates_24x7: bool
    escalation_threshold_ratio: float = 0.75


@dataclass
class Incident:
    """Representa un incidente registrado en la plataforma IncidentOps."""

    incident_id: str
    title: str
    component: str
    severity: SeverityLevel
    status: IncidentStatus
    created_at: datetime
    resolved_at: Optional[datetime] = None
    recommended_team: Optional[TeamName] = None
    duplicate_group_key: Optional[str] = None


@dataclass
class SLAEvaluation:
    """Resultado determinista de la evaluación de SLA de un incidente."""

    incident_id: str
    severity: SeverityLevel
    elapsed_minutes: int
    allowed_minutes: int
    remaining_minutes: int
    is_breached: bool
    requires_escalation: bool


@dataclass(frozen=True)
class SimilarIncidentMatch:
    """Coincidencia semántica de un incidente indexado frente a una consulta.

    Es un registro de datos inmutable: el dominio no conoce vectores, motores
    ni proveedores de embeddings; el adaptador traduce su respuesta a esta
    entidad.
    """

    incident_id: str
    title: str
    component: str
    status: IncidentStatus
    similarity_score: float
    snippet: str


@dataclass(frozen=True)
class DuplicateDetectionResult:
    """Resultado de la detección de duplicados abiertos de un reporte entrante.

    `strategy` nombra la técnica que produjo la decisión y `rationale` la
    explica en lenguaje natural; `candidate_ids` conserva la evidencia
    considerada, aunque finalmente no se marque duplicado.
    """

    is_duplicate: bool
    duplicate_of: List[str]
    strategy: str
    rationale: str
    candidate_ids: List[str]


@dataclass
class TriageResult:
    """Resultado estructurado de toda clasificación de triaje.

    El motor de reglas es el *baseline* determinista (constitución, Principio I,
    enmienda ADR-008); un clasificador con IA tras `TriageClassifierPort` puede
    producir la clasificación enriquecida, siempre dentro de los vocabularios
    cerrados que `__post_init__` valida.
    """

    incident_id: str
    severity: SeverityLevel
    component: str
    recommended_team: TeamName
    duplicate_group_key: str
    rationale: str
    consistency_ratio: float = 1.0
    strategy: str = "heuristic"
    similar_incident_ids: Tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.recommended_team not in VALID_TEAMS:
            raise ValueError(f"Equipo recomendado inválido: {self.recommended_team}")
        if self.duplicate_group_key not in VALID_DUPLICATE_GROUP_KEYS:
            raise ValueError(
                f"Clave duplicate_group_key fuera del vocabulario cerrado: {self.duplicate_group_key}"
            )