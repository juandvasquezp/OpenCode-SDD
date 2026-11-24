"""Casos de uso compartidos de IncidentOps para todos los adaptadores primarios."""

from datetime import datetime
from typing import Any, Dict, List, Optional, Union

from src.application.ports import IncidentRepositoryPort
from src.domain.models import TriageResult
from src.domain.sla_calculator import evaluate_sla_status
from src.domain.triage_rules import classify_incident_report

MAX_INCIDENT_ID_LENGTH = 64
MAX_RAW_TEXT_LENGTH = 8_000

SEVERITY_ORDER: Dict[str, int] = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}


class ValidationError(Exception):
    """Error de validación de entrada del caso de uso, con campo y mensaje explícito."""

    def __init__(self, field: str, message: str) -> None:
        self.field = field
        self.message = message
        super().__init__(f"{field}: {message}")


# Alias para mantener el nombre usado por la especificación 001.
InvalidTriageInput = ValidationError


class RepositoryNotConfiguredError(RuntimeError):
    """El caso de uso requiere un repositorio pero no fue inyectado."""


class IncidentService:
    """Orquesta el triaje determinista y el resumen de incidentes activos.

    El triaje sigue siendo stateless; el resumen delega la lectura en el puerto
    de repositorio inyectado y el cálculo de SLA en el dominio.
    """

    def __init__(self, repository: Optional[IncidentRepositoryPort] = None) -> None:
        self.repository = repository

    def triage_incident(self, incident_id: str, raw_text: str) -> TriageResult:
        """Valida la entrada y delega la clasificación en el dominio."""
        clean_incident_id = incident_id.strip()
        clean_raw_text = raw_text.strip()

        if not clean_incident_id:
            raise ValidationError("incident_id", "no puede estar vacío")
        if len(clean_incident_id) > MAX_INCIDENT_ID_LENGTH:
            raise ValidationError(
                "incident_id",
                f"no puede exceder {MAX_INCIDENT_ID_LENGTH} caracteres",
            )
        if not clean_raw_text:
            raise ValidationError("raw_text", "no puede estar vacío")
        if len(clean_raw_text) > MAX_RAW_TEXT_LENGTH:
            raise ValidationError(
                "raw_text",
                f"no puede exceder {MAX_RAW_TEXT_LENGTH} caracteres",
            )

        return classify_incident_report(clean_incident_id, clean_raw_text)

    def get_active_incidents_summary(
        self,
        component_filter: Optional[str] = None,
        reference_time: Optional[Union[str, datetime]] = None,
    ) -> Dict[str, Any]:
        """Valida la entrada y calcula el resumen de solo lectura de incidentes activos."""
        clean_component_filter: Optional[str] = None
        if component_filter is not None:
            clean_component_filter = component_filter.strip()
            if not clean_component_filter:
                raise ValidationError("component", "no puede estar vacío")

        if reference_time is None:
            resolved_reference = datetime.now()
        elif isinstance(reference_time, str):
            try:
                resolved_reference = datetime.fromisoformat(reference_time.strip())
            except ValueError:
                raise ValidationError(
                    "reference_time", "debe estar en formato ISO 8601"
                ) from None
        else:
            resolved_reference = reference_time

        if self.repository is None:
            raise RepositoryNotConfiguredError(
                "El resumen requiere un repositorio: inyecta IncidentRepositoryPort."
            )

        incidents = self.repository.list_active_incidents(clean_component_filter)
        incidents.sort(key=lambda incident: (SEVERITY_ORDER[incident.severity], incident.created_at))

        items: List[Dict[str, Any]] = []
        breached_count = 0
        for incident in incidents:
            evaluation = evaluate_sla_status(incident, reference_time=resolved_reference)
            if evaluation.is_breached:
                breached_count += 1
            items.append(
                {
                    "incident_id": incident.incident_id,
                    "title": incident.title,
                    "component": incident.component,
                    "severity": incident.severity,
                    "status": incident.status,
                    "elapsed_minutes": evaluation.elapsed_minutes,
                    "requires_escalation": evaluation.requires_escalation,
                }
            )

        return {
            "total_active": len(items),
            "breached_count": breached_count,
            "incidents": items,
        }
