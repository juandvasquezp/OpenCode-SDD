# -*- coding: utf-8 -*-
"""Inspector de resultados de la evaluación de duplicados (Semana 4).

Lee del servidor MLflow autohospedado las corridas del experimento
`incidentops-dedup-evals`, selecciona la más reciente por `run_name`,
imprime la tabla comparativa de métricas `*/mean` y el detalle caso por
caso (salida estructurada, rationale del sistema, expectativas y cada
Feedback del scorer o juez), con exportación opcional a Markdown.

Uso:
    uv run --env-file .env python -m evals.inspect_eval \
        --experiment incidentops-dedup-evals
    uv run --env-file .env python -m evals.inspect_eval \
        --experiment incidentops-dedup-evals --output evals/dedup_report.md
"""

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

import mlflow

EXPERIMENT_NAME = "incidentops-dedup-evals"
DEFAULT_TRACKING_URI = "http://localhost:5000"


# --- recolección desde MLflow --------------------------------------------------


def _trace_to_case(trace) -> Dict[str, Any]:
    """Traduce una traza de `predict_fn` al detalle de un caso del golden set."""
    inputs = json.loads(trace.data.request or "{}")
    outputs = json.loads(trace.data.response or "{}")

    expectations: Dict[str, Any] = {}
    feedbacks: List[Dict[str, Any]] = []
    for assessment in trace.info.assessments or []:
        if getattr(assessment, "feedback", None) is not None:
            feedbacks.append(
                {
                    "name": assessment.name,
                    "value": assessment.value,
                    "rationale": assessment.rationale,
                }
            )
        elif getattr(assessment, "expectation", None) is not None:
            expectations[assessment.name] = assessment.value

    return {
        "incident_id": str(inputs.get("incident_id", "")),
        "inputs": inputs,
        "outputs": outputs,
        "expectations": expectations,
        "feedbacks": feedbacks,
    }


def collect_run_summaries(
    experiment_name: str = EXPERIMENT_NAME,
    run_name_filter: Optional[str] = None,
    tracking_uri: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Selecciona la corrida más reciente por `run_name` y recolecta su detalle.

    Devuelve una lista de diccionarios con `run_name`, `run_id`, `metrics`
    (solo `*/mean`) y `cases` (detalle por incidente ordenado por
    `incident_id`), lista para renderizar con `render_experiment_markdown`.
    """
    mlflow.set_tracking_uri(
        tracking_uri or os.environ.get("MLFLOW_TRACKING_URI", DEFAULT_TRACKING_URI)
    )
    experiment = mlflow.get_experiment_by_name(experiment_name)
    if experiment is None:
        raise ValueError(f"El experimento {experiment_name!r} no existe en el servidor MLflow")

    runs = mlflow.search_runs(
        experiment_ids=[experiment.experiment_id],
        order_by=["attributes.start_time DESC"],
        output_format="list",
    )

    latest_by_name: Dict[str, Any] = {}
    for run in runs:  # ya viene del más reciente al más antiguo
        name = run.info.run_name
        if run_name_filter and name != run_name_filter:
            continue
        if name not in latest_by_name:
            latest_by_name[name] = run

    summaries: List[Dict[str, Any]] = []
    for name, run in latest_by_name.items():
        metrics = {
            metric_name: value
            for metric_name, value in run.data.metrics.items()
            if metric_name.endswith("/mean")
        }
        traces = mlflow.search_traces(
            locations=[experiment.experiment_id],
            run_id=run.info.run_id,
            return_type="list",
        )
        cases = [
            case
            for trace in traces
            # Solo las trazas de `predict_fn` llevan el incidente como request;
            # las internas de LangGraph (request vacío) no son casos del golden set.
            if (case := _trace_to_case(trace))["incident_id"]
        ]
        cases.sort(key=lambda c: c["incident_id"])
        summaries.append(
            {
                "run_name": name,
                "run_id": run.info.run_id,
                "metrics": metrics,
                "cases": cases,
            }
        )
    return summaries


# --- render puro (testeable offline) ---------------------------------------------


def _format_value(value: Any) -> str:
    if isinstance(value, float):
        return f"{value:.3f}"
    return json.dumps(value, ensure_ascii=False)


def render_experiment_markdown(experiment_name: str, runs: List[Dict[str, Any]]) -> str:
    """Renderiza el reporte comparativo en Markdown (función pura).

    `runs` es la estructura producida por `collect_run_summaries`:
    `{"run_name", "run_id", "metrics": {..}, "cases": [..]}`. No toca
    red ni MLflow: se prueba offline en pytest.
    """
    lines: List[str] = [f"# Evaluación: {experiment_name}", ""]

    run_names = [run["run_name"] for run in runs]
    metric_names = sorted({name for run in runs for name in run["metrics"]})

    lines.append("## Comparativa de métricas")
    lines.append("")
    header = "| Métrica | " + " | ".join(run_names) + " |"
    lines.append(header)
    lines.append("|" + "---|" * (len(run_names) + 1))
    for metric in metric_names:
        cells = [
            _format_value(run["metrics"].get(metric)) if metric in run["metrics"] else "—"
            for run in runs
        ]
        lines.append(f"| {metric} | " + " | ".join(cells) + " |")
    lines.append("")

    for run in runs:
        lines.append(f"## Corrida: {run['run_name']}")
        lines.append("")
        lines.append(f"- Run ID: `{run['run_id']}`")
        lines.append("")
        for case in run["cases"]:
            lines.append(f"### {case['incident_id']}")
            lines.append("")
            lines.append("**Entrada:**")
            lines.append("```json")
            lines.append(json.dumps(case["inputs"], ensure_ascii=False, indent=2))
            lines.append("```")
            lines.append("")
            lines.append("**Salida del sistema:**")
            lines.append("```json")
            lines.append(json.dumps(case["outputs"], ensure_ascii=False, indent=2))
            lines.append("```")
            lines.append("")
            lines.append("**Expectativas:**")
            lines.append("```json")
            lines.append(json.dumps(case["expectations"], ensure_ascii=False, indent=2))
            lines.append("```")
            lines.append("")
            lines.append("**Feedbacks (scorers y juez):**")
            for feedback in case["feedbacks"]:
                rationale = feedback.get("rationale") or "(sin rationale)"
                lines.append(f"- `{feedback['name']}` = **{feedback['value']}** — {rationale}")
            lines.append("")
    return "\n".join(lines)


# --- punto de entrada --------------------------------------------------------------


def main(argv: Optional[List[str]] = None) -> int:
    """Inspecciona las corridas del experimento e imprime (o exporta) el reporte."""
    parser = argparse.ArgumentParser(
        prog="python -m evals.inspect_eval",
        description="Inspecciona y compara corridas de evaluación desde MLflow.",
    )
    parser.add_argument("--experiment", default=EXPERIMENT_NAME, help="Nombre del experimento.")
    parser.add_argument(
        "--run-name", default=None, help="Filtra una sola corrida por su nombre."
    )
    parser.add_argument(
        "--tracking-uri",
        default=None,
        help="URI del servidor MLflow (default: MLFLOW_TRACKING_URI o http://localhost:5000).",
    )
    parser.add_argument(
        "--output", default=None, help="Ruta opcional para exportar el reporte en Markdown."
    )
    args = parser.parse_args(argv)

    try:
        summaries = collect_run_summaries(
            experiment_name=args.experiment,
            run_name_filter=args.run_name,
            tracking_uri=args.tracking_uri,
        )
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    if not summaries:
        print("No se encontraron corridas para los criterios dados.", file=sys.stderr)
        return 1

    report = render_experiment_markdown(args.experiment, summaries)
    print(report)

    if args.output:
        Path(args.output).write_text(report, encoding="utf-8")
        print(f"\nReporte exportado a: {args.output}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
