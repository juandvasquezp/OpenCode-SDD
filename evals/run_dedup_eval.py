# -*- coding: utf-8 -*-
"""Runner de la evaluación de duplicados con MLflow 3 (Semana 4).

Compara lado a lado el baseline determinista
(`HeuristicDuplicateDetector`) contra el agente de la Semana 3
(`LangGraphDuplicateDetector`) sobre el golden dataset
`evals/datasets/dedup_golden.json`, con el corpus canónico sembrado en el
almacén aislado `db-eval` (puerto 5433) y los resultados en el servidor
MLflow autohospedado (puerto 5000).

Uso:
    uv run --env-file .env python -m evals.run_dedup_eval
    uv run --env-file .env python -m evals.run_dedup_eval --skip-judge
"""

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Callable, Dict, List, Optional

import mlflow

from evals.scorers.dedup_scorers import (
    build_dedup_rationale_judge,
    duplicate_decision_exact,
    short_circuit_strategy,
)
from evals.seed_corpus import prepare_eval_environment
from src.adapters.outbound.langgraph_duplicate_detector import (
    HeuristicDuplicateDetector,
    LangGraphDuplicateDetector,
)

DATASET_PATH = Path(__file__).resolve().parent / "datasets" / "dedup_golden.json"
EXPERIMENT_NAME = "incidentops-dedup-evals"
RUN_BASELINE = "dedup_heuristic_baseline"
RUN_AGENT = "dedup_langgraph_agent"
DEFAULT_TRACKING_URI = "http://localhost:5000"


# --- golden dataset -----------------------------------------------------------


def load_dedup_dataset(path: Path = DATASET_PATH) -> List[dict]:
    """Devuelve el golden dataset como `[{"inputs": ..., "expectations": ...}]`."""
    with open(path, encoding="utf-8") as file:
        cases = json.load(file)
    return [
        {"inputs": case["inputs"], "expectations": case["expectations"]}
        for case in cases
    ]


# --- función de predicción ------------------------------------------------------


def build_predict_fn(detector) -> Callable[..., dict]:
    """Cablea un detector del puerto a la firma que MLflow 3 desempaqueta.

    Nota crítica de MLflow 3: `mlflow.genai.evaluate` invoca
    `predict_fn(**inputs)`, por lo que la función debe aceptar
    exactamente las 4 llaves del golden dataset.
    """

    def predict_fn(
        incident_id: str,
        title: str,
        raw_text: str,
        duplicate_group_key: str,
    ) -> dict:
        result = detector.detect_open_duplicates(
            incident_id=incident_id,
            title=title,
            raw_text=raw_text,
            duplicate_group_key=duplicate_group_key,
        )
        return {
            "is_duplicate": result.is_duplicate,
            "duplicate_of": list(result.duplicate_of),
            "strategy": result.strategy,
            "rationale": result.rationale,
            "candidate_ids": list(result.candidate_ids),
        }

    return predict_fn


# --- corridas nombradas ---------------------------------------------------------


def _run_named_evaluation(
    run_name: str,
    detector_name: str,
    detector,
    dataset: List[dict],
    scorers: list,
    skip_judge: bool,
) -> Dict[str, float]:
    """Ejecuta una corrida nombrada y devuelve sus métricas agregadas."""
    with mlflow.start_run(run_name=run_name):
        mlflow.log_params(
            {
                "detector": detector_name,
                "judge_enabled": not skip_judge,
                "dataset_size": len(dataset),
                "dataset": str(DATASET_PATH),
            }
        )
        result = mlflow.genai.evaluate(
            data=dataset,
            scorers=scorers,
            predict_fn=build_predict_fn(detector),
        )
        return {name: float(value) for name, value in dict(result.metrics).items()}


def run_evaluations(
    skip_judge: bool = False,
    tracking_uri: Optional[str] = None,
) -> Dict[str, Dict[str, float]]:
    """Prepara el entorno aislado y ejecuta las dos corridas comparativas.

    La siembra ocurre una sola vez (en `db-eval`, sin tocar la base
    operativa `db`): ambas corridas evalúan exactamente el mismo corpus.
    """
    resolved_uri = tracking_uri or os.environ.get(
        "MLFLOW_TRACKING_URI", DEFAULT_TRACKING_URI
    )
    mlflow.set_tracking_uri(resolved_uri)
    mlflow.set_experiment(EXPERIMENT_NAME)

    # Las trazas de `predict_fn` deben llevar los assessments del caso. Sin
    # esto, el auto-tracing del SDK de Gemini (LangGraph ejecuta sus nodos en
    # hilos que pierden el contexto de trazas) crea trazas competidoras
    # ("Models.generate_content") que se quedan con los assessments y degradan
    # el detalle caso por caso en el inspector.
    mlflow.langchain.autolog(disable=True)
    mlflow.gemini.autolog(disable=True)

    # La cuota gratuita de Gemini (~20 req/min de `generate_content`) se
    # comparte entre las verificaciones del detector y los veredictos del
    # juez: en ráfaga, el juez agota la cuota y falla con SCORER_ERROR.
    # Espaciar los scorers (~6 req/min) deja margen para ambas cargas.
    os.environ.setdefault("MLFLOW_GENAI_EVAL_SCORER_RATE_LIMIT", "0.1")

    environment = prepare_eval_environment()

    scorers = [duplicate_decision_exact, short_circuit_strategy]
    if not skip_judge:
        scorers.append(build_dedup_rationale_judge())

    dataset = load_dedup_dataset()

    summary: Dict[str, Dict[str, float]] = {}

    baseline_detector = HeuristicDuplicateDetector(repository=environment.repository)
    summary[RUN_BASELINE] = _run_named_evaluation(
        RUN_BASELINE, "HeuristicDuplicateDetector", baseline_detector, dataset, scorers, skip_judge
    )

    agent_detector = LangGraphDuplicateDetector(
        semantic_store=environment.semantic_store,
        repository=environment.repository,
    )
    summary[RUN_AGENT] = _run_named_evaluation(
        RUN_AGENT, "LangGraphDuplicateDetector", agent_detector, dataset, scorers, skip_judge
    )

    return summary


def print_comparative_summary(summary: Dict[str, Dict[str, float]]) -> None:
    """Imprime la tabla comparativa de métricas `*/mean` de ambas corridas."""
    run_names = list(summary.keys())
    metric_names = sorted({name for metrics in summary.values() for name in metrics})

    print("\n=== Resumen comparativo (incidentops-dedup-evals) ===")
    header = f"{'Métrica':<40}" + "".join(f"{run:<28}" for run in run_names)
    print(header)
    print("-" * len(header))
    for metric in metric_names:
        row = f"{metric:<40}"
        for run in run_names:
            value = summary[run].get(metric)
            row += f"{value:<28.3f}" if value is not None else f"{'—':<28}"
        print(row)


# --- punto de entrada ------------------------------------------------------------


def main(argv: Optional[List[str]] = None) -> int:
    """Ejecuta la evaluación completa y imprime el resumen comparativo."""
    parser = argparse.ArgumentParser(
        prog="python -m evals.run_dedup_eval",
        description="Evalúa el detector de duplicados (baseline vs agente) con MLflow 3.",
    )
    parser.add_argument(
        "--skip-judge",
        action="store_true",
        help="Corrida rápida solo con scorers deterministas (sin llamadas al juez LLM).",
    )
    args = parser.parse_args(argv)

    try:
        summary = run_evaluations(skip_judge=args.skip_judge)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    print_comparative_summary(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
