"""Adaptador primario CLI de IncidentOps."""

from dataclasses import asdict
import json
from typing import Optional

import typer

from src.adapters.outbound.factory import create_repository
from src.application.services import IncidentService, ValidationError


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

    return cli


app = create_cli()

if __name__ == "__main__":
    app()
