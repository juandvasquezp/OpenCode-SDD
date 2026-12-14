"""Esquemas de transporte del adaptador HTTP, independientes de las reglas de negocio."""

from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field

from src.domain.models import IncidentStatus, SeverityLevel, TeamName


class TriageRequest(BaseModel):
    """Cuerpo de entrada del endpoint de triaje.

    Banda anti-DoS del transporte (H009, contrato C4): los límites
    `max_length` son deliberadamente más estrictos que las reglas de negocio
    y se rechazan con `422` antes de tocar el servicio. No replican
    validaciones de negocio (vacíos, ISO 8601, vocabularios): esas siguen
    viviendo solo en `IncidentService` (constitución §2).
    """

    model_config = ConfigDict(extra="ignore")

    incident_id: str = Field(max_length=64)
    raw_text: str = Field(max_length=4000)


class TriageResponse(BaseModel):
    """Representación de transporte de un `TriageResult`."""

    incident_id: str
    severity: SeverityLevel
    component: str
    recommended_team: TeamName
    duplicate_group_key: str
    rationale: str
    consistency_ratio: float = 1.0
    strategy: str = "heuristic"
    similar_incident_ids: List[str] = Field(default_factory=list)


class CreateIncidentRequest(BaseModel):
    """Cuerpo de entrada del endpoint de creación.

    Entradas con `str` planos: la validación de negocio vive solo en
    `IncidentService` (constitución §2); ningún validador Pydantic la replica.
    Banda anti-DoS del transporte (H009, contrato C4): los límites `max_length`
    son deliberadamente más estrictos que las reglas del servicio y se
    rechazan con `422` antes de tocar el negocio.
    """

    model_config = ConfigDict(extra="ignore")

    title: str = Field(max_length=200)
    raw_text: str = Field(max_length=4000)
    incident_id: Optional[str] = Field(default=None, max_length=64)
    created_at: Optional[str] = None
    status: Optional[str] = "OPEN"


class IncidentCreatedResponse(BaseModel):
    """Confirmación de creación con la clasificación completa y el aviso de duplicado."""

    incident_id: str
    title: str
    component: str
    severity: SeverityLevel
    status: IncidentStatus
    recommended_team: TeamName
    duplicate_group_key: str
    rationale: str
    consistency_ratio: float = 1.0
    created_at: str
    is_duplicate: bool
    duplicate_of: List[str] = Field(default_factory=list)
    triage_strategy: str = "heuristic"
    similar_incident_ids: List[str] = Field(default_factory=list)


class SLAEvaluationResponse(BaseModel):
    """Evaluación determinista del SLA de un incidente para una marca de referencia."""

    incident_id: str
    severity: SeverityLevel
    elapsed_minutes: int
    allowed_minutes: int
    remaining_minutes: int
    is_breached: bool
    requires_escalation: bool


class IncidentDetailResponse(BaseModel):
    """Ciclo de vida de un incidente registrado, consultable por identificador."""

    incident_id: str
    title: str
    component: str
    severity: SeverityLevel
    status: IncidentStatus
    recommended_team: Optional[TeamName] = None
    duplicate_group_key: Optional[str] = None
    created_at: str
    resolved_at: Optional[str] = None


class ActiveIncidentItem(BaseModel):
    """Elemento del detalle del resumen de incidentes activos."""

    incident_id: str
    title: str
    component: str
    severity: SeverityLevel
    status: IncidentStatus
    elapsed_minutes: int
    requires_escalation: bool


class ActiveIncidentsSummaryResponse(BaseModel):
    """Cuerpo del resumen de solo lectura de incidentes activos."""

    total_active: int
    breached_count: int
    incidents: List[ActiveIncidentItem] = Field(default_factory=list)


class HealthResponse(BaseModel):
    """Cuerpo del chequeo de salud de conectividad (GET /health y CLI health)."""

    status: str
    database: str


class ProblemError(BaseModel):
    """Detalle de un campo inválido dentro de un problema RFC 9457."""

    field: str
    message: str


class ProblemDetail(BaseModel):
    """Cuerpo de error uniforme para todos los fallos del endpoint."""

    type: str
    title: str
    status: int
    detail: str
    errors: List[ProblemError] = Field(default_factory=list)
