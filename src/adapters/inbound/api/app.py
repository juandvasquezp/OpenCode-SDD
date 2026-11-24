"""Adaptador primario HTTP de IncidentOps."""

from dataclasses import asdict
from typing import List, Optional

from fastapi import FastAPI, Query, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from src.adapters.inbound.api.schemas import (
    ActiveIncidentsSummaryResponse,
    CreateIncidentRequest,
    HealthResponse,
    IncidentCreatedResponse,
    IncidentDetailResponse,
    ProblemDetail,
    ProblemError,
    SLAEvaluationResponse,
    TriageRequest,
    TriageResponse,
)
from src.adapters.outbound.factory import create_repository
from src.application.services import (
    IncidentAlreadyExistsError,
    IncidentNotFoundError,
    IncidentService,
    ValidationError,
)

TRIAGE_PATH = "/api/v1/incidents/triage"
SUMMARY_PATH = "/api/v1/incidents/summary"
CREATE_PATH = "/api/v1/incidents"
SLA_PATH = "/api/v1/incidents/{incident_id}/sla"
INCIDENT_PATH = "/api/v1/incidents/{incident_id}"
HEALTH_PATH = "/health"

PROBLEM_VALIDATION = "urn:incidentops:problem:validation-error"
PROBLEM_MALFORMED_JSON = "urn:incidentops:problem:malformed-json"
PROBLEM_INTERNAL = "urn:incidentops:problem:internal-error"
PROBLEM_CONFLICT = "urn:incidentops:problem:incident-conflict"
PROBLEM_NOT_FOUND = "urn:incidentops:problem:incident-not-found"


def _problem_response(
    status_code: int,
    problem_type: str,
    title: str,
    detail: str,
    errors: Optional[List[ProblemError]] = None,
) -> JSONResponse:
    """Construye una respuesta `application/problem+json` según RFC 9457."""
    body = ProblemDetail(
        type=problem_type,
        title=title,
        status=status_code,
        detail=detail,
        errors=errors or [],
    )
    return JSONResponse(
        status_code=status_code,
        content=body.model_dump(),
        media_type="application/problem+json",
    )


def create_app(service: Optional[IncidentService] = None) -> FastAPI:
    """Crea la aplicación FastAPI inyectando el caso de uso compartido."""
    incident_service = service or IncidentService(repository=create_repository())
    app = FastAPI(title="IncidentOps", version="0.1.0")

    @app.post(
        TRIAGE_PATH,
        response_model=TriageResponse,
        status_code=status.HTTP_200_OK,
        summary="Clasifica un reporte de incidente",
    )
    def triage_incident(payload: TriageRequest) -> JSONResponse:
        result = incident_service.triage_incident(payload.incident_id, payload.raw_text)
        body = TriageResponse(**asdict(result)).model_dump()
        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content=body,
            media_type="application/json; charset=utf-8",
            headers={"Cache-Control": "no-store"},
        )

    @app.get(
        SUMMARY_PATH,
        response_model=None,
        status_code=status.HTTP_200_OK,
        summary="Resumen de solo lectura de incidentes activos",
    )
    def get_active_incidents_summary(
        component: Optional[str] = Query(
            default=None,
            description="Filtro opcional por componente (coincidencia exacta, insensible a mayúsculas).",
        ),
        reference_time: Optional[str] = Query(
            default=None,
            description="Marca de referencia ISO 8601; por defecto, el instante actual.",
        ),
    ) -> JSONResponse:
        summary = incident_service.get_active_incidents_summary(
            component_filter=component,
            reference_time=reference_time,
        )
        body = ActiveIncidentsSummaryResponse(**summary).model_dump()
        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content=body,
            media_type="application/json; charset=utf-8",
            headers={"Cache-Control": "no-store"},
        )

    @app.post(
        CREATE_PATH,
        response_model=None,
        status_code=status.HTTP_201_CREATED,
        summary="Crea un incidente de forma persistente con su clasificación",
    )
    def create_incident(payload: CreateIncidentRequest) -> JSONResponse:
        result = incident_service.create_incident(
            title=payload.title,
            raw_text=payload.raw_text,
            incident_id=payload.incident_id,
            created_at=payload.created_at,
            status=payload.status or "OPEN",
        )
        body = IncidentCreatedResponse(**result).model_dump()
        return JSONResponse(
            status_code=status.HTTP_201_CREATED,
            content=body,
            media_type="application/json; charset=utf-8",
            headers={"Cache-Control": "no-store"},
        )

    @app.get(
        HEALTH_PATH,
        response_model=HealthResponse,
        status_code=status.HTTP_200_OK,
        summary="Chequeo de salud de conectividad del motor de persistencia",
    )
    def check_health() -> JSONResponse:
        """Telemetría operativa: SELECT 1 en vivo por consulta, sin caché."""
        if incident_service.check_health():
            body = HealthResponse(status="ok", database="connected").model_dump()
            return JSONResponse(
                status_code=status.HTTP_200_OK,
                content=body,
                media_type="application/json; charset=utf-8",
                headers={"Cache-Control": "no-store"},
            )
        body = HealthResponse(status="error", database="unavailable").model_dump()
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=body,
            media_type="application/json; charset=utf-8",
            headers={"Cache-Control": "no-store"},
        )

    @app.exception_handler(RequestValidationError)
    async def handle_request_validation(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        raw_errors = exc.errors()
        if any(error.get("type") == "json_invalid" for error in raw_errors):
            return _problem_response(
                status.HTTP_400_BAD_REQUEST,
                PROBLEM_MALFORMED_JSON,
                "JSON malformado",
                "El cuerpo de la solicitud no es JSON válido.",
            )

        errors: List[ProblemError] = []
        for error in raw_errors:
            location = [str(part) for part in error.get("loc", ()) if part != "body"]
            errors.append(
                ProblemError(
                    field=".".join(location) or "body",
                    message=error.get("msg", "valor inválido"),
                )
            )
        detail = errors[0].message if errors else "Solicitud inválida"
        return _problem_response(
            422,
            PROBLEM_VALIDATION,
            "Solicitud inválida",
            detail,
            errors,
        )

    @app.exception_handler(ValidationError)
    async def handle_validation_error(
        _request: Request, exc: ValidationError
    ) -> JSONResponse:
        return _problem_response(
            422,
            PROBLEM_VALIDATION,
            "Solicitud inválida",
            exc.message,
            [ProblemError(field=exc.field, message=exc.message)],
        )

    @app.get(
        SLA_PATH,
        response_model=None,
        status_code=status.HTTP_200_OK,
        summary="Auditoría determinista del SLA de un incidente",
    )
    def evaluate_incident_sla(
        incident_id: str,
        reference_time: Optional[str] = Query(
            default=None,
            description="Marca de referencia ISO 8601; por defecto, el instante actual.",
        ),
    ) -> JSONResponse:
        result = incident_service.evaluate_incident_sla(
            incident_id=incident_id,
            reference_time=reference_time,
        )
        body = SLAEvaluationResponse(**result).model_dump()
        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content=body,
            media_type="application/json; charset=utf-8",
            headers={"Cache-Control": "no-store"},
        )

    @app.get(
        INCIDENT_PATH,
        response_model=None,
        status_code=status.HTTP_200_OK,
        summary="Consulta del ciclo de vida de un incidente por identificador",
    )
    def get_incident_lifecycle(incident_id: str) -> JSONResponse:
        result = incident_service.get_incident_lifecycle(incident_id=incident_id)
        body = IncidentDetailResponse(**result).model_dump()
        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content=body,
            media_type="application/json; charset=utf-8",
            headers={"Cache-Control": "no-store"},
        )

    @app.exception_handler(IncidentNotFoundError)
    async def handle_incident_not_found(
        _request: Request, exc: IncidentNotFoundError
    ) -> JSONResponse:
        message = "no existe el incidente"
        return _problem_response(
            status.HTTP_404_NOT_FOUND,
            PROBLEM_NOT_FOUND,
            "No encontrado",
            f"El incidente {exc.incident_id} no está registrado.",
            [ProblemError(field="incident_id", message=message)],
        )

    @app.exception_handler(IncidentAlreadyExistsError)
    async def handle_incident_conflict(
        _request: Request, exc: IncidentAlreadyExistsError
    ) -> JSONResponse:
        message = "ya existe un incidente con ese identificador"
        return _problem_response(
            status.HTTP_409_CONFLICT,
            PROBLEM_CONFLICT,
            "Conflicto",
            f"No se creó el incidente: {message} ({exc.incident_id}).",
            [ProblemError(field="incident_id", message=message)],
        )

    @app.exception_handler(Exception)
    async def handle_internal_error(_request: Request, _exc: Exception) -> JSONResponse:
        return _problem_response(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            PROBLEM_INTERNAL,
            "Error interno",
            "Fallo interno no controlado.",
        )

    return app


app = create_app()
