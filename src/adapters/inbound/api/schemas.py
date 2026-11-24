"""Esquemas de transporte del adaptador HTTP, independientes de las reglas de negocio."""

from typing import List

from pydantic import BaseModel, ConfigDict, Field

from src.domain.models import SeverityLevel, TeamName


class TriageRequest(BaseModel):
    """Cuerpo de entrada del endpoint de triaje."""

    model_config = ConfigDict(extra="ignore")

    incident_id: str
    raw_text: str


class TriageResponse(BaseModel):
    """Representación de transporte de un `TriageResult`."""

    incident_id: str
    severity: SeverityLevel
    component: str
    recommended_team: TeamName
    duplicate_group_key: str
    rationale: str
    consistency_ratio: float = 1.0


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
