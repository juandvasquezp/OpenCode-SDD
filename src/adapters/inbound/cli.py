"""Adaptador primario CLI del triaje de IncidentOps."""

from dataclasses import asdict
import json
from typing import Optional

import typer

from src.application.services import IncidentService, ValidationError


def create_cli(service: Optional[IncidentService] = None) -> typer.Typer:
    """Crea la aplicación Typer inyectando el caso de uso compartido."""
    incident_service = service or IncidentService()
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

    return cli


app = create_cli()

if __name__ == "__main__":
    app()
