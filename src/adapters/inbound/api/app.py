"""Adaptador primario HTTP de IncidentOps."""

from dataclasses import asdict
from typing import List, Optional

from fastapi import FastAPI, Query, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from src.adapters.inbound.api.schemas import (
    ActiveIncidentsSummaryResponse,
    ProblemDetail,
    ProblemError,
    TriageRequest,
    TriageResponse,
)
from src.adapters.outbound.factory import create_repository
from src.application.services import IncidentService, ValidationError

TRIAGE_PATH = "/api/v1/incidents/triage"
SUMMARY_PATH = "/api/v1/incidents/summary"

PROBLEM_VALIDATION = "urn:incidentops:problem:validation-error"
PROBLEM_MALFORMED_JSON = "urn:incidentops:problem:malformed-json"
PROBLEM_INTERNAL = "urn:incidentops:problem:internal-error"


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
