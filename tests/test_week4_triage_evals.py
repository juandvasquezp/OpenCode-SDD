"""Pruebas offline de la suite de evaluación de triaje (Semana 4, H008).

Sin red, sin Docker, sin Gemini y sin servidor MLflow: los clasificadores
son dobles en memoria, el juez LLM solo se construye (nunca se invoca) y
el golden dataset se valida como archivo puro.
"""

import json
from pathlib import Path
from typing import List

from evals.run_triage_eval import build_predict_fn, load_triage_dataset
from evals.scorers.triage_scorers import (
    DEFAULT_JUDGE_MODEL,
    STRATEGY_AGENT,
    STRATEGY_FALLBACK,
    STRATEGY_HEURISTIC,
    build_triage_rationale_judge,
    domain_contract_and_strategy,
    severity_exact_match,
    team_exact_match,
)
from src.domain.models import VALID_TEAMS, TriageResult

PROJECT_ROOT = Path(__file__).resolve().parents[1]
GOLDEN_PATH = PROJECT_ROOT / "evals" / "datasets" / "triage_golden.json"

VALID_SEVERITIES = {"P0", "P1", "P2", "P3"}


def _triage_result(**overrides) -> TriageResult:
    """Clasificación válida de control dentro del vocabulario cerrado."""
    defaults = dict(
        incident_id="INC-1001",
        severity="P0",
        component="payments-gateway",
        recommended_team="Backend-Core",
        duplicate_group_key="payments-gateway:http-502-outage",
        rationale="Caída total del gateway de pagos con errores 502.",
        strategy=STRATEGY_AGENT,
        similar_incident_ids=("INC-1001",),
    )
    defaults.update(overrides)
    return TriageResult(**defaults)


# --- golden dataset -------------------------------------------------------------


def test_golden_dataset_diez_casos_con_cobertura_completa() -> None:
    """Dado el golden dataset de triaje, al validar su estructura, cubre
    severidades P0–P3 y los cuatro equipos válidos."""
    with open(GOLDEN_PATH, encoding="utf-8") as file:
        cases = json.load(file)

    assert len(cases) == 10
    severities = set()
    teams = set()
    case_ids = []
    for case in cases:
        assert set(case.keys()) == {"case_id", "category", "inputs", "expectations"}
        assert set(case["inputs"].keys()) == {"incident_id", "title", "raw_text"}
        assert set(case["expectations"].keys()) == {
            "severity",
            "recommended_team",
            "expected_agent_strategy",
            "notes",
        }
        assert case["inputs"]["incident_id"].strip()
        assert case["inputs"]["title"].strip()
        assert case["inputs"]["raw_text"].strip()
        assert case["expectations"]["severity"] in VALID_SEVERITIES
        assert case["expectations"]["recommended_team"] in VALID_TEAMS
        assert case["expectations"]["expected_agent_strategy"] == STRATEGY_AGENT
        assert case["expectations"]["notes"].strip()
        severities.add(case["expectations"]["severity"])
        teams.add(case["expectations"]["recommended_team"])
        case_ids.append(case["case_id"])

    assert case_ids == [f"TRIAGE-{number:02d}" for number in range(1, 11)]
    assert severities == VALID_SEVERITIES
    assert teams == set(VALID_TEAMS)


def test_load_triage_dataset_devuelve_inputs_y_expectations() -> None:
    dataset = load_triage_dataset()

    assert len(dataset) == 10
    for item in dataset:
        assert set(item.keys()) == {"inputs", "expectations"}
        assert set(item["inputs"].keys()) == {"incident_id", "title", "raw_text"}


# --- scorers deterministas ------------------------------------------------------


def test_severity_exact_match_casos_positivo_y_negativo() -> None:
    expectations = {"severity": "P0"}

    positive = severity_exact_match(
        outputs={"severity": "P0"}, expectations=expectations
    )
    assert positive.name == "severity_exact_match"
    assert positive.value == "yes"
    assert positive.rationale

    negative = severity_exact_match(
        outputs={"severity": "P2"}, expectations=expectations
    )
    assert negative.value == "no"
    assert negative.rationale


def test_team_exact_match_casos_positivo_y_negativo() -> None:
    expectations = {"recommended_team": "Backend-Core"}

    positive = team_exact_match(
        outputs={"recommended_team": "Backend-Core"}, expectations=expectations
    )
    assert positive.name == "team_exact_match"
    assert positive.value == "yes"
    assert positive.rationale

    negative = team_exact_match(
        outputs={"recommended_team": "Platform-SRE"}, expectations=expectations
    )
    assert negative.value == "no"
    assert negative.rationale


def test_domain_contract_and_strategy_contrato_pleno_puntua_yes() -> None:
    feedback = domain_contract_and_strategy(
        outputs={
            "severity": "P0",
            "recommended_team": "Backend-Core",
            "strategy": STRATEGY_AGENT,
        },
        expectations={"expected_agent_strategy": STRATEGY_AGENT},
    )
    assert feedback.name == "domain_contract_and_strategy"
    assert feedback.value == "yes"
    assert feedback.rationale


def test_domain_contract_and_strategy_rechaza_literales_fuera_de_vocabulario() -> None:
    bad_severity = domain_contract_and_strategy(
        outputs={"severity": "P9", "recommended_team": "Backend-Core", "strategy": STRATEGY_AGENT},
        expectations={"expected_agent_strategy": STRATEGY_AGENT},
    )
    assert bad_severity.value == "no"
    assert "vocabulario" in bad_severity.rationale

    bad_team = domain_contract_and_strategy(
        outputs={"severity": "P0", "recommended_team": "Frontend-Widgets", "strategy": STRATEGY_AGENT},
        expectations={"expected_agent_strategy": STRATEGY_AGENT},
    )
    assert bad_team.value == "no"
    assert "vocabulario" in bad_team.rationale


def test_domain_contract_and_strategy_detecta_baseline_y_degradacion() -> None:
    """Dado que la corrida exige estrategia agéntica, tanto el baseline
    heurístico como la degradación a heuristic_fallback puntúan `no`."""
    expectations = {"expected_agent_strategy": STRATEGY_AGENT}

    baseline = domain_contract_and_strategy(
        outputs={"severity": "P0", "recommended_team": "Backend-Core", "strategy": STRATEGY_HEURISTIC},
        expectations=expectations,
    )
    assert baseline.value == "no"
    assert "baseline" in baseline.rationale

    fallback = domain_contract_and_strategy(
        outputs={"severity": "P0", "recommended_team": "Backend-Core", "strategy": STRATEGY_FALLBACK},
        expectations=expectations,
    )
    assert fallback.value == "no"
    assert "heuristic_fallback" in fallback.rationale


# --- juez LLM (solo construcción, sin red) -----------------------------------------


def test_build_triage_rationale_judge_construye_juez_sin_llamadas_de_red() -> None:
    judge = build_triage_rationale_judge(judge_model="gemini-2.5-flash")

    assert judge.name == "triage_rationale_quality"
    assert judge.model == "gemini:/gemini-2.5-flash"

    data = judge.model_dump()["instructions_judge_pydantic_data"]
    assert data["generate_rationale_first"] is True
    assert data["feedback_value_type"]["enum"] == ["yes", "no"]
    # Las instrucciones solo usan variables reservadas de MLflow 3.
    for variable in ("{{ inputs }}", "{{ outputs }}", "{{ expectations }}"):
        assert variable in data["instructions"]


def test_build_triage_rationale_judge_respeta_gemini_judge_model(monkeypatch) -> None:
    monkeypatch.setenv("GEMINI_JUDGE_MODEL", "gemini-9.9-pro")

    from_env = build_triage_rationale_judge()
    assert from_env.model == "gemini:/gemini-9.9-pro"

    explicit = build_triage_rationale_judge(judge_model="gemini-2.5-pro")
    assert explicit.model == "gemini:/gemini-2.5-pro"

    monkeypatch.delenv("GEMINI_JUDGE_MODEL", raising=False)
    default = build_triage_rationale_judge()
    assert default.model == f"gemini:/{DEFAULT_JUDGE_MODEL}"


def test_build_triage_rationale_judge_fija_agregacion_mean() -> None:
    """Sin esto, MLflow no registra `triage_rationale_quality/mean`."""
    judge = build_triage_rationale_judge(judge_model="gemini-2.5-flash")

    assert judge.aggregations == ["mean"]


# --- función de predicción del runner ----------------------------------------------


class _FakeClassifier:
    """Doble del puerto de clasificación: registra la llamada y responde fijo."""

    def __init__(self, result: TriageResult) -> None:
        self.result = result
        self.calls: List[dict] = []

    def classify(self, incident_id: str, raw_text: str) -> TriageResult:
        self.calls.append({"incident_id": incident_id, "raw_text": raw_text})
        return self.result


def test_build_predict_fn_devuelve_el_contrato_completo() -> None:
    classifier = _FakeClassifier(_triage_result())
    predict_fn = build_predict_fn(classifier)

    outputs = predict_fn(
        incident_id="INC-1001",
        title="Gateway de pagos con HTTP 502",
        raw_text="El gateway de pagos devuelve HTTP 502 en todas las transacciones.",
    )

    assert set(outputs.keys()) == {
        "severity",
        "component",
        "recommended_team",
        "duplicate_group_key",
        "rationale",
        "strategy",
        "similar_incident_ids",
    }
    assert outputs["severity"] == "P0"
    assert outputs["recommended_team"] == "Backend-Core"
    assert outputs["strategy"] == STRATEGY_AGENT
    assert outputs["similar_incident_ids"] == ["INC-1001"]
    assert isinstance(outputs["similar_incident_ids"], list)


def test_build_predict_fn_clasifica_con_identificador_y_texto() -> None:
    """El título viaja como contexto del juez; el clasificador solo consume
    identificador y texto, igual que el contrato del puerto."""
    classifier = _FakeClassifier(_triage_result())
    predict_fn = build_predict_fn(classifier)

    predict_fn(incident_id="INC-3201", title="Checkout caído", raw_text="El checkout no procesa pagos.")

    assert len(classifier.calls) == 1
    assert classifier.calls[0] == {
        "incident_id": "INC-3201",
        "raw_text": "El checkout no procesa pagos.",
    }
