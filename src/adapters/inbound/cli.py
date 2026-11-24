"""Adaptador primario CLI de IncidentOps."""

from dataclasses import asdict
import json
from typing import Optional

import typer

from src.adapters.outbound.factory import create_repository
from src.application.services import (
    IncidentAlreadyExistsError,
    IncidentNotFoundError,
    IncidentService,
    ValidationError,
)


def create_cli(service: Optional[IncidentService] = None) -> typer.Typer:
    """Crea la aplicación Typer inyectando el caso de uso compartido."""
    incident_service = service or IncidentService(repository=create_repository())
    cli = typer.Typer(
        no_args_is_help=True,
        add_completion=False,
        help="Interfaz de línea de comandos de IncidentOps.",
    )

    @cli.callback()
    def _root() -> None:
        """Interfaz de línea de comandos de IncidentOps."""

    @cli.command("triage")
    def triage(
        incident_id: str = typer.Option(
            ...,
            "--incident-id",
            help="Identificador del incidente (máximo 64 caracteres).",
        ),
        raw_text: str = typer.Option(
            ...,
            "--raw-text",
            help="Texto crudo del reporte de incidente.",
        ),
    ) -> None:
        """Clasifica un reporte y escribe el resultado como JSON en stdout."""
        try:
            result = incident_service.triage_incident(incident_id, raw_text)
        except ValidationError as exc:
            typer.echo(f"error: {exc.field}: {exc.message}", err=True)
            raise typer.Exit(code=1)
        except Exception:
            typer.echo("error: internal: fallo interno no controlado", err=True)
            raise typer.Exit(code=1)

        typer.echo(json.dumps(asdict(result), ensure_ascii=False))

    @cli.command("create")
    def create(
        title: str = typer.Option(
            ...,
            "--title",
            help="Título del incidente.",
        ),
        raw_text: str = typer.Option(
            ...,
            "--raw-text",
            help="Texto crudo del reporte de incidente.",
        ),
        incident_id: Optional[str] = typer.Option(
            None,
            "--incident-id",
            help="Identificador del incidente (máximo 64 caracteres); se autogenera si se omite.",
        ),
        created_at: Optional[str] = typer.Option(
            None,
            "--created-at",
            help="Marca de creación ISO 8601; por defecto, el instante actual.",
        ),
        status: Optional[str] = typer.Option(
            "OPEN",
            "--status",
            help="Estado inicial del incidente (default OPEN).",
        ),
    ) -> None:
        """Crea un incidente de forma persistente y escribe el resultado como JSON."""
        try:
            result = incident_service.create_incident(
                title=title,
                raw_text=raw_text,
                incident_id=incident_id,
                created_at=created_at,
                status=status or "OPEN",
            )
        except ValidationError as exc:
            typer.echo(f"error: {exc.field}: {exc.message}", err=True)
            raise typer.Exit(code=1)
        except IncidentAlreadyExistsError:
            typer.echo(
                "error: incident_id: ya existe un incidente con ese identificador",
                err=True,
            )
            raise typer.Exit(code=1)
        except Exception:
            typer.echo("error: internal: fallo interno no controlado", err=True)
            raise typer.Exit(code=1)

        typer.echo(json.dumps(result, ensure_ascii=False))

    @cli.command("sla")
    def sla(
        incident_id: str = typer.Option(
            ...,
            "--incident-id",
            help="Identificador del incidente a auditar.",
        ),
        reference_time: Optional[str] = typer.Option(
            None,
            "--reference-time",
            help="Marca de referencia ISO 8601; por defecto, el instante actual.",
        ),
    ) -> None:
        """Audita el SLA de un incidente y escribe la evaluación como JSON."""
        try:
            result = incident_service.evaluate_incident_sla(
                incident_id=incident_id,
                reference_time=reference_time,
            )
        except ValidationError as exc:
            typer.echo(f"error: {exc.field}: {exc.message}", err=True)
            raise typer.Exit(code=1)
        except IncidentNotFoundError:
            typer.echo("error: incident_id: no existe el incidente", err=True)
            raise typer.Exit(code=1)
        except Exception:
            typer.echo("error: internal: fallo interno no controlado", err=True)
            raise typer.Exit(code=1)

        typer.echo(json.dumps(result, ensure_ascii=False))

    @cli.command("show")
    def show(
        incident_id: str = typer.Option(
            ...,
            "--incident-id",
            help="Identificador del incidente a consultar.",
        ),
    ) -> None:
        """Imprime el ciclo de vida de un incidente como JSON en una línea."""
        try:
            result = incident_service.get_incident_lifecycle(incident_id=incident_id)
        except ValidationError as exc:
            typer.echo(f"error: {exc.field}: {exc.message}", err=True)
            raise typer.Exit(code=1)
        except IncidentNotFoundError:
            typer.echo("error: incident_id: no existe el incidente", err=True)
            raise typer.Exit(code=1)
        except Exception:
            typer.echo("error: internal: fallo interno no controlado", err=True)
            raise typer.Exit(code=1)

        typer.echo(json.dumps(result, ensure_ascii=False))

    @cli.command("summary")
    def summary(
        component: Optional[str] = typer.Option(
            None,
            "--component",
            help="Filtro opcional por componente (coincidencia exacta, insensible a mayúsculas).",
        ),
        reference_time: Optional[str] = typer.Option(
            None,
            "--reference-time",
            help="Marca de referencia ISO 8601; por defecto, el instante actual.",
        ),
    ) -> None:
        """Imprime el resumen de incidentes activos como JSON en una línea."""
        try:
            result = incident_service.get_active_incidents_summary(
                component_filter=component,
                reference_time=reference_time,
            )
        except ValidationError as exc:
            typer.echo(f"error: {exc.field}: {exc.message}", err=True)
            raise typer.Exit(code=1)
        except Exception:
            typer.echo("error: internal: fallo interno no controlado", err=True)
            raise typer.Exit(code=1)

        typer.echo(json.dumps(result, ensure_ascii=False))

    @cli.command("health")
    def health() -> None:
        """Verifica la conectividad del almacén activo y escribe el estado como JSON."""
        if incident_service.check_health():
            typer.echo(
                json.dumps({"status": "ok", "database": "connected"}, ensure_ascii=False)
            )
            return
        typer.echo(
            json.dumps(
                {"status": "error", "database": "unavailable"}, ensure_ascii=False
            )
        )
        raise typer.Exit(code=1)

    return cli


app = create_cli()

if __name__ == "__main__":
    app()
