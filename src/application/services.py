"""Caso de uso compartido de triaje para todos los adaptadores primarios."""

from src.domain.models import TriageResult
from src.domain.triage_rules import classify_incident_report

MAX_INCIDENT_ID_LENGTH = 64
MAX_RAW_TEXT_LENGTH = 8_000


class ValidationError(Exception):
    """Error de validación de entrada del caso de uso, con campo y mensaje explícitos."""

    def __init__(self, field: str, message: str) -> None:
        self.field = field
        self.message = message
        super().__init__(f"{field}: {message}")


# Alias para mantener el nombre usado por la especificación 001.
InvalidTriageInput = ValidationError


class IncidentService:
    """Orquesta el triaje determinista sin estado, I/O ni fuentes de tiempo implícitas."""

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
