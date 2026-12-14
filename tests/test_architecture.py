"""Prueba de arquitectura: la dirección de dependencias se verifica con `ast`."""

import ast
from pathlib import Path
import sys
from typing import Iterator

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC = PROJECT_ROOT / "src"

FRAMEWORKS = {"fastapi", "pydantic", "psycopg", "sqlite3", "typer", "uvicorn"}

# Drivers de salida autorizados exclusivamente en src/adapters/outbound/ (ADR-004, ADR-006, ADR-007).
OUTPUT_DRIVERS = {
    "psycopg",
    "pgvector",
    "langchain_google_genai",
    "langgraph",
    # Mensajería LangChain para separar instrucciones de sistema del dato
    # externo delimitado (guardrails V2, Semana 5, ADR-010).
    "langchain_core",
    "pydantic",
    # Instrumentación de trazas opt-in (Semana 5, ADR-010): solo en outbound.
    "mlflow",
}


def _imports(path: Path) -> Iterator[str]:
    """Devuelve los módulos importados por un archivo Python."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            yield node.module


def _top_level(module: str) -> str:
    return module.split(".", 1)[0]


def test_domain_no_importa_frameworks_ni_adaptadores() -> None:
    """`src/domain/` solo depende de la biblioteca estándar y de sí mismo."""
    for path in (SRC / "domain").rglob("*.py"):
        for module in _imports(path):
            assert _top_level(module) not in FRAMEWORKS, f"{path} importa {module}"
            assert not module.startswith("src.adapters"), f"{path} importa {module}"
            assert not module.startswith("src.application"), f"{path} importa {module}"
            if module.startswith("src."):
                assert module.startswith("src.domain"), f"{path} importa {module}"


def test_application_solo_depende_del_dominio_y_de_la_stdlib() -> None:
    """`src/application/` no conoce frameworks, persistencia ni adaptadores."""
    for path in (SRC / "application").rglob("*.py"):
        for module in _imports(path):
            if module.startswith("src."):
                assert module.startswith(
                    ("src.domain", "src.application")
                ), f"{path} importa {module}"
            else:
                assert _top_level(module) in sys.stdlib_module_names, (
                    f"{path} importa una dependencia no permitida: {module}"
                )


def test_outbound_solo_stdlib_dominio_y_aplicacion() -> None:
    """`src/adapters/outbound/` no conoce frameworks de transporte ni esquemas de transporte."""
    for path in (SRC / "adapters" / "outbound").rglob("*.py"):
        for module in _imports(path):
            if module.startswith("src."):
                assert module.startswith(
                    ("src.domain", "src.application", "src.adapters.outbound")
                ), f"{path} importa {module}"
            else:
                allowed = sys.stdlib_module_names | OUTPUT_DRIVERS
                assert _top_level(module) in allowed, (
                    f"{path} importa una dependencia no permitida: {module}"
                )


def test_inbound_no_importa_repositorios_concretos() -> None:
    """Los adaptadores inbound acceden a la persistencia solo vía factory."""
    for path in (SRC / "adapters" / "inbound").rglob("*.py"):
        for module in _imports(path):
            if module.startswith("src.adapters.outbound"):
                assert module == "src.adapters.outbound.factory", f"{path} importa {module}"
