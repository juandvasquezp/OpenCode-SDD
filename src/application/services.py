"""Casos de uso compartidos de IncidentOps para todos los adaptadores primarios."""

import secrets
from datetime import datetime
from typing import Any, Dict, List, Optional, Union, get_args

from src.application.ports import IncidentRepositoryPort
from src.domain.models import Incident, IncidentStatus, TriageResult
from src.domain.sla_calculator import evaluate_sla_status, normalize_timestamps
from src.domain.triage_rules import classify_incident_report

MAX_INCIDENT_ID_LENGTH = 64
MAX_RAW_TEXT_LENGTH = 8_000
MAX_TITLE_LENGTH = 256
AUTOGEN_MAX_ATTEMPTS = 5
DEFAULT_INCIDENT_STATUS = "OPEN"

# Vocabulario cerrado de estados: única fuente es el tipo del dominio (Principio I).
VALID_INCIDENT_STATUSES = get_args(IncidentStatus)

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


class IncidentNotFoundError(Exception):
    """El incidente solicitado no existe en el almacén."""

    def __init__(self, incident_id: str) -> None:
        self.incident_id = incident_id
        super().__init__(f"incident_id: no existe el incidente {incident_id}")


class IncidentAlreadyExistsError(Exception):
    """Ya existe un incidente con el identificador dado; el existente no se modifica."""

    def __init__(self, incident_id: str) -> None:
        self.incident_id = incident_id
        super().__init__(
            f"incident_id: ya existe un incidente con ese identificador ({incident_id})"
        )


class IncidentService:
    """Orquesta el triaje determinista, el resumen y el ciclo de vida de incidentes.

    El triaje sigue siendo stateless; el resumen y el ciclo de vida delegan la
    lectura/escritura en el puerto de repositorio inyectado y el cálculo de SLA
    en el dominio.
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

    def create_incident(
        self,
        title: str,
        raw_text: str,
        incident_id: Optional[str] = None,
        created_at: Optional[Union[str, datetime]] = None,
        status: str = DEFAULT_INCIDENT_STATUS,
    ) -> Dict[str, Any]:
        """Valida la entrada, clasifica, persiste y confirma la creación del incidente."""
        clean_title = title.strip() if title else ""
        clean_raw_text = raw_text.strip() if raw_text else ""

        if not clean_title:
            raise ValidationError("title", "no puede estar vacío")
        if len(clean_title) > MAX_TITLE_LENGTH:
            raise ValidationError(
                "title", f"no puede exceder {MAX_TITLE_LENGTH} caracteres"
            )
        if not clean_raw_text:
            raise ValidationError("raw_text", "no puede estar vacío")
        if len(clean_raw_text) > MAX_RAW_TEXT_LENGTH:
            raise ValidationError(
                "raw_text", f"no puede exceder {MAX_RAW_TEXT_LENGTH} caracteres"
            )

        clean_status = (status or DEFAULT_INCIDENT_STATUS).strip()
        if clean_status not in VALID_INCIDENT_STATUSES:
            raise ValidationError("status", "debe pertenecer al vocabulario de estados")

        resolved_created_at = self._resolve_created_at(created_at)

        if self.repository is None:
            raise RepositoryNotConfiguredError(
                "La creación requiere un repositorio: inyecta IncidentRepositoryPort."
            )

        final_incident_id = self._resolve_incident_id(incident_id)
        if self.repository.get_incident(final_incident_id) is not None:
            raise IncidentAlreadyExistsError(final_incident_id)

        triage = classify_incident_report(final_incident_id, clean_raw_text)
        incident = Incident(
            incident_id=final_incident_id,
            title=clean_title,
            component=triage.component,
            severity=triage.severity,
            status=clean_status,
            created_at=resolved_created_at,
            recommended_team=triage.recommended_team,
            duplicate_group_key=triage.duplicate_group_key,
        )
        self.repository.save_incident(incident)

        # Aviso de duplicado: equivalentes abiertos (nunca RESOLVED), excluyendo
        # el propio identificador, del más antiguo al más reciente (orden del puerto).
        open_duplicates = self.repository.find_open_duplicates(triage.duplicate_group_key)
        duplicate_of = [
            duplicate.incident_id
            for duplicate in open_duplicates
            if duplicate.incident_id != final_incident_id
        ]

        return {
            "incident_id": incident.incident_id,
            "title": incident.title,
            "component": triage.component,
            "severity": triage.severity,
            "status": incident.status,
            "recommended_team": triage.recommended_team,
            "duplicate_group_key": triage.duplicate_group_key,
            "rationale": triage.rationale,
            "consistency_ratio": triage.consistency_ratio,
            "created_at": incident.created_at.isoformat(),
            "is_duplicate": len(duplicate_of) > 0,
            "duplicate_of": duplicate_of,
        }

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

        resolved_reference = self._resolve_reference_time(reference_time)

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

    def evaluate_incident_sla(
        self,
        incident_id: str,
        reference_time: Optional[Union[str, datetime]] = None,
    ) -> Dict[str, Any]:
        """Audita el SLA de un incidente registrado para una marca de referencia dada.

        La referencia es opcional (None → instante actual) y puede ser pasada o
        presente; la evaluación es determinista para una referencia dada.
        """
        clean_incident_id = incident_id.strip() if incident_id else ""
        if not clean_incident_id:
            raise ValidationError("incident_id", "no puede estar vacío")

        resolved_reference = self._resolve_reference_time(reference_time)

        if self.repository is None:
            raise RepositoryNotConfiguredError(
                "La auditoría de SLA requiere un repositorio: inyecta IncidentRepositoryPort."
            )

        incident = self.repository.get_incident(clean_incident_id)
        if incident is None:
            raise IncidentNotFoundError(clean_incident_id)

        normalized_created_at, normalized_reference = normalize_timestamps(
            incident.created_at, resolved_reference
        )
        if normalized_reference < normalized_created_at:
            raise ValidationError(
                "reference_time", "no puede ser anterior a la creación del incidente"
            )

        evaluation = evaluate_sla_status(incident, reference_time=resolved_reference)
        return {
            "incident_id": evaluation.incident_id,
            "severity": evaluation.severity,
            "elapsed_minutes": evaluation.elapsed_minutes,
            "allowed_minutes": evaluation.allowed_minutes,
            "remaining_minutes": evaluation.remaining_minutes,
            "is_breached": evaluation.is_breached,
            "requires_escalation": evaluation.requires_escalation,
        }

    def check_health(self) -> bool:
        """Verifica en vivo la conectividad del almacén activo (sin caché, FR-005)."""
        if self.repository is None:
            raise RepositoryNotConfiguredError(
                "El chequeo de salud requiere un repositorio: inyecta IncidentRepositoryPort."
            )
        return self.repository.check_health()

    def get_incident_lifecycle(self, incident_id: str) -> Dict[str, Any]:
        """Devuelve el ciclo de vida de un incidente registrado por identificador."""
        clean_incident_id = incident_id.strip() if incident_id else ""
        if not clean_incident_id:
            raise ValidationError("incident_id", "no puede estar vacío")

        if self.repository is None:
            raise RepositoryNotConfiguredError(
                "La consulta del ciclo de vida requiere un repositorio: "
                "inyecta IncidentRepositoryPort."
            )

        incident = self.repository.get_incident(clean_incident_id)
        if incident is None:
            raise IncidentNotFoundError(clean_incident_id)

        return {
            "incident_id": incident.incident_id,
            "title": incident.title,
            "component": incident.component,
            "severity": incident.severity,
            "status": incident.status,
            "recommended_team": incident.recommended_team,
            "duplicate_group_key": incident.duplicate_group_key,
            "created_at": incident.created_at.isoformat(),
            "resolved_at": incident.resolved_at.isoformat()
            if incident.resolved_at
            else None,
        }

    @staticmethod
    def _resolve_reference_time(
        reference_time: Optional[Union[str, datetime]],
    ) -> datetime:
        """Resuelve la marca de referencia: None → instante actual; cadena → ISO 8601."""
        if reference_time is None:
            return datetime.now()
        if isinstance(reference_time, str):
            try:
                return datetime.fromisoformat(reference_time.strip())
            except ValueError:
                raise ValidationError(
                    "reference_time", "debe estar en formato ISO 8601"
                ) from None
        return reference_time

    @staticmethod
    def _resolve_created_at(
        created_at: Optional[Union[str, datetime]],
    ) -> datetime:
        """Resuelve la marca de creación: None → instante actual; cadena → ISO 8601."""
        if created_at is None:
            return datetime.now()
        if isinstance(created_at, str):
            try:
                return datetime.fromisoformat(created_at.strip())
            except ValueError:
                raise ValidationError(
                    "created_at", "debe estar en formato ISO 8601"
                ) from None
        return created_at

    def _resolve_incident_id(self, incident_id: Optional[str]) -> str:
        """Valida el identificador provisto o autogenera uno único INC-<HEX8>."""
        if incident_id is None:
            for _ in range(AUTOGEN_MAX_ATTEMPTS):
                candidate = f"INC-{secrets.token_hex(4).upper()}"
                if self.repository.get_incident(candidate) is None:
                    return candidate
            raise ValidationError(
                "incident_id", "no se pudo generar un identificador único"
            )

        clean_incident_id = incident_id.strip()
        if not clean_incident_id:
            raise ValidationError("incident_id", "no puede estar vacío")
        if len(clean_incident_id) > MAX_INCIDENT_ID_LENGTH:
            raise ValidationError(
                "incident_id",
                f"no puede exceder {MAX_INCIDENT_ID_LENGTH} caracteres",
            )
        return clean_incident_id
