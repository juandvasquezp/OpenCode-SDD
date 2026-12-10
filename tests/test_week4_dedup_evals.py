"""Pruebas offline de la suite de evaluación de duplicados (Semana 4).

Sin red, sin Docker, sin Gemini y sin servidor MLflow: los adaptadores
son dobles en memoria, el juez LLM solo se construye (nunca se invoca) y
el render del inspector es una función pura.
"""

import json
from pathlib import Path
from typing import List

import pytest

from evals.inspect_eval import render_experiment_markdown
from evals.run_dedup_eval import load_dedup_dataset
from evals.scorers.dedup_scorers import (
    build_dedup_rationale_judge,
    duplicate_decision_exact,
    short_circuit_strategy,
)
from evals.seed_corpus import (
    EXCLUDED_INCIDENT_IDS,
    SEED_INCIDENT_IDS,
    load_seed_corpus,
    resolve_eval_database_url,
    seed_eval_corpus,
)
from src.domain.models import Incident

PROJECT_ROOT = Path(__file__).resolve().parents[1]
GOLDEN_PATH = PROJECT_ROOT / "evals" / "datasets" / "dedup_golden.json"

EVAL_DSN = "postgresql://incidentops:incidentops@localhost:5433/incidentops_eval"
PROD_DSN = "postgresql://incidentops:incidentops@localhost:5432/incidentops"


# --- dobles en memoria ---------------------------------------------------------


class _FakeRepository:
    """Doble del puerto de repositorio que acumula incidentes en memoria."""

    def __init__(self) -> None:
        self.incidents: List[Incident] = []

    def save_incident(self, incident: Incident) -> None:
        self.incidents.append(incident)


class _FakeSemanticStore:
    """Doble del puerto semántico que registra los IDs indexados."""

    def __init__(self) -> None:
        self.indexed: List[str] = []

    def index_incident(self, incident_id, title, raw_text, component, status) -> None:
        self.indexed.append(incident_id)


# --- corpus semilla ---------------------------------------------------------------


def test_load_seed_corpus_carga_exactamente_los_ocho_canonicos() -> None:
    corpus = load_seed_corpus()
    ids = [entry["incident_id"] for entry in corpus]

    assert len(ids) == 8
    assert ids == SEED_INCIDENT_IDS
    assert all(excluded not in ids for excluded in EXCLUDED_INCIDENT_IDS)


def test_load_seed_corpus_asigna_metadatos_canonicos_limpios() -> None:
    corpus = {entry["incident_id"]: entry for entry in load_seed_corpus()}

    inc_1001 = corpus["INC-1001"]
    assert inc_1001["duplicate_group_key"] == "payments-gateway:http-502-outage"
    assert inc_1001["status"] == "OPEN"
    assert inc_1001["recommended_team"] == "Backend-Core"
    # El raw_text proviene del fixture canónico de la Semana 1.
    assert "502" in inc_1001["raw_text"]

    for entry in corpus.values():
        assert entry["title"]
        assert entry["component"]
        assert entry["severity"] in ("P0", "P1", "P2", "P3")
        assert entry["status"] == "OPEN"
        assert entry["duplicate_group_key"]


def test_seed_eval_corpus_funciona_con_dobles_en_memoria() -> None:
    repository = _FakeRepository()
    store = _FakeSemanticStore()

    ids = seed_eval_corpus(repository=repository, semantic_store=store)

    assert ids == SEED_INCIDENT_IDS
    assert len(repository.incidents) == 8
    assert all(isinstance(incident, Incident) for incident in repository.incidents)
    assert store.indexed == SEED_INCIDENT_IDS


def test_seed_eval_corpus_sin_almacen_semantico() -> None:
    repository = _FakeRepository()

    ids = seed_eval_corpus(repository=repository, semantic_store=None)

    assert ids == SEED_INCIDENT_IDS
    assert len(repository.incidents) == 8


# --- guarda de seguridad de EVAL_DATABASE_URL ---------------------------------------


def test_resolve_eval_database_url_acepta_db_eval(monkeypatch) -> None:
    monkeypatch.setenv("EVAL_DATABASE_URL", EVAL_DSN)
    monkeypatch.setenv("DATABASE_URL", PROD_DSN)

    assert resolve_eval_database_url() == EVAL_DSN


@pytest.mark.parametrize(
    ("eval_url", "prod_url"),
    [
        (PROD_DSN, PROD_DSN),
        ("postgresql://incidentops:incidentops@localhost:5432/incidentops", PROD_DSN),
        ("sqlite:///:memory:", PROD_DSN),
        ("postgresql://user:pass@localhost:5433/incidentops", PROD_DSN),
    ],
    ids=["coincide_con_database_url", "apunta_a_la_base_operativa", "esquema_no_postgres", "sin_sufijo_eval"],
)
def test_resolve_eval_database_url_rechaza_urls_invalidas(monkeypatch, eval_url, prod_url) -> None:
    monkeypatch.setenv("EVAL_DATABASE_URL", eval_url)
    monkeypatch.setenv("DATABASE_URL", prod_url)

    with pytest.raises(ValueError):
        resolve_eval_database_url()


def test_resolve_eval_database_url_rechaza_variable_vacia(monkeypatch) -> None:
    monkeypatch.delenv("EVAL_DATABASE_URL", raising=False)
    monkeypatch.setenv("DATABASE_URL", PROD_DSN)

    with pytest.raises(ValueError):
        resolve_eval_database_url()


# --- golden dataset -----------------------------------------------------------------


def test_golden_dataset_ocho_casos_validos_y_balanceados() -> None:
    with open(GOLDEN_PATH, encoding="utf-8") as file:
        cases = json.load(file)

    assert len(cases) == 8
    counts = {}
    for case in cases:
        assert set(case.keys()) == {"case_id", "category", "inputs", "expectations"}
        assert set(case["inputs"].keys()) == {
            "incident_id",
            "title",
            "raw_text",
            "duplicate_group_key",
        }
        assert set(case["expectations"].keys()) == {
            "is_duplicate",
            "duplicate_of",
            "expected_agent_strategy",
            "notes",
        }
        assert case["expectations"]["expected_agent_strategy"] in (
            "semantic_llm_verification",
            "semantic_short_circuit",
        )
        counts[case["category"]] = counts.get(case["category"], 0) + 1

    assert counts == {
        "duplicado_lexico": 2,
        "duplicado_parafraseado": 2,
        "trampa_falso_positivo": 2,
        "incidente_unico": 2,
    }


def test_load_dedup_dataset_devuelve_inputs_y_expectations() -> None:
    dataset = load_dedup_dataset()

    assert len(dataset) == 8
    for item in dataset:
        assert set(item.keys()) == {"inputs", "expectations"}
        assert set(item["inputs"].keys()) == {
            "incident_id",
            "title",
            "raw_text",
            "duplicate_group_key",
        }


# --- scorers deterministas -------------------------------------------------------------


def test_duplicate_decision_exact_casos_positivo_y_negativo() -> None:
    expectations = {"is_duplicate": True, "duplicate_of": ["INC-1001"]}

    positive = duplicate_decision_exact(
        outputs={"is_duplicate": True, "duplicate_of": ["INC-1001"]},
        expectations=expectations,
    )
    assert positive.name == "duplicate_decision_exact"
    assert positive.value == "yes"
    assert positive.rationale

    negative = duplicate_decision_exact(
        outputs={"is_duplicate": True, "duplicate_of": ["INC-1003"]},
        expectations=expectations,
    )
    assert negative.value == "no"
    assert negative.rationale


def test_duplicate_decision_exact_compara_conjuntos_no_orden() -> None:
    feedback = duplicate_decision_exact(
        outputs={"is_duplicate": True, "duplicate_of": ["INC-1003", "INC-1001"]},
        expectations={"is_duplicate": True, "duplicate_of": ["INC-1001", "INC-1003"]},
    )
    assert feedback.value == "yes"


def test_short_circuit_strategy_casos_positivos_y_negativos() -> None:
    short_circuit_ok = short_circuit_strategy(
        outputs={"strategy": "semantic_short_circuit"},
        expectations={"expected_agent_strategy": "semantic_short_circuit"},
    )
    assert short_circuit_ok.name == "short_circuit_strategy"
    assert short_circuit_ok.value == "yes"

    llm_ok = short_circuit_strategy(
        outputs={"strategy": "semantic_llm_verification"},
        expectations={"expected_agent_strategy": "semantic_llm_verification"},
    )
    assert llm_ok.value == "yes"

    fallback = short_circuit_strategy(
        outputs={"strategy": "heuristic_fallback"},
        expectations={"expected_agent_strategy": "semantic_llm_verification"},
    )
    assert fallback.value == "no"
    assert fallback.rationale

    wrong_strategy = short_circuit_strategy(
        outputs={"strategy": "semantic_llm_verification"},
        expectations={"expected_agent_strategy": "semantic_short_circuit"},
    )
    assert wrong_strategy.value == "no"


# --- juez LLM (solo construcción, sin red) ------------------------------------------------


def test_build_dedup_rationale_judge_construye_juez_sin_llamadas_de_red() -> None:
    judge = build_dedup_rationale_judge(judge_model="gemini-2.5-flash")

    assert judge.name == "dedup_rationale_groundedness"
    assert judge.model == "gemini:/gemini-2.5-flash"

    data = judge.model_dump()["instructions_judge_pydantic_data"]
    assert data["generate_rationale_first"] is True
    assert data["feedback_value_type"]["enum"] == ["yes", "no"]
    # Las instrucciones solo usan variables reservadas de MLflow 3.
    for variable in ("{{ inputs }}", "{{ outputs }}", "{{ expectations }}"):
        assert variable in data["instructions"]


def test_build_dedup_rationale_judge_fija_agregacion_mean() -> None:
    """Sin esto, MLflow no registra `dedup_rationale_groundedness/mean`."""
    judge = build_dedup_rationale_judge(judge_model="gemini-2.5-flash")

    assert judge.aggregations == ["mean"]


# --- render del inspector (función pura) ---------------------------------------------------


def _sample_runs() -> list:
    return [
        {
            "run_name": "dedup_heuristic_baseline",
            "run_id": "run-baseline",
            "metrics": {
                "duplicate_decision_exact/mean": 0.375,
                "short_circuit_strategy/mean": 0.0,
            },
            "cases": [
                {
                    "incident_id": "INC-1006",
                    "inputs": {"incident_id": "INC-1006", "title": "Pasarela con 502"},
                    "outputs": {"is_duplicate": True, "rationale": "misma clave"},
                    "expectations": {"is_duplicate": True},
                    "feedbacks": [
                        {
                            "name": "duplicate_decision_exact",
                            "value": "yes",
                            "rationale": "Coincide la decisión.",
                        }
                    ],
                }
            ],
        },
        {
            "run_name": "dedup_langgraph_agent",
            "run_id": "run-agent",
            "metrics": {
                "duplicate_decision_exact/mean": 1.0,
                "short_circuit_strategy/mean": 0.875,
            },
            "cases": [
                {
                    "incident_id": "INC-4102",
                    "inputs": {"incident_id": "INC-4102", "title": "Webhooks Slack"},
                    "outputs": {"is_duplicate": False, "rationale": "sin candidatos"},
                    "expectations": {"is_duplicate": False},
                    "feedbacks": [
                        {
                            "name": "dedup_rationale_groundedness",
                            "value": "no",
                            "rationale": "justificación vaga",
                        }
                    ],
                }
            ],
        },
    ]


def test_render_experiment_markdown_tabla_comparativa_y_detalle() -> None:
    report = render_experiment_markdown("incidentops-dedup-evals", _sample_runs())

    assert "# Evaluación: incidentops-dedup-evals" in report
    assert "## Comparativa de métricas" in report
    assert "| duplicate_decision_exact/mean | 0.375 | 1.000 |" in report
    assert "| short_circuit_strategy/mean | 0.000 | 0.875 |" in report

    assert "## Corrida: dedup_heuristic_baseline" in report
    assert "## Corrida: dedup_langgraph_agent" in report
    assert "### INC-1006" in report
    assert "### INC-4102" in report
    assert "`duplicate_decision_exact` = **yes** — Coincide la decisión." in report
    assert "`dedup_rationale_groundedness` = **no** — justificación vaga" in report


def test_render_experiment_markdown_marca_metricas_ausentes() -> None:
    runs = _sample_runs()
    runs[0]["metrics"].pop("short_circuit_strategy/mean")

    report = render_experiment_markdown("incidentops-dedup-evals", runs)

    assert "| short_circuit_strategy/mean | — | 0.875 |" in report
