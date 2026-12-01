"""Adaptadores de detección de duplicados (ADR-007).

Dos implementaciones del puerto `DuplicateDetectorPort`:

- `HeuristicDuplicateDetector`: encapsula la búsqueda determinista clásica por
  `duplicate_group_key` del repositorio. Es el camino por defecto y el fallback.
- `LangGraphDuplicateDetector`: grafo de estados que recupera candidatos por
  similitud semántica y delega la verificación final en un LLM con salida
  estructurada. Solo se compone cuando hay PostgreSQL vectorial y credencial de
  Gemini; ante cualquier fallo degrada al heurístico sin romper el registro.

El adaptador escribe diagnóstico exclusivamente por `stderr`: el registro del
incidente nunca aborta por un fallo de indexación o del modelo.
"""

import os
import sys
from dataclasses import replace
from typing import Dict, List, Optional, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

from src.application.ports import (
    DuplicateDetectorPort,
    IncidentRepositoryPort,
    IncidentSemanticSearchPort,
)
from src.domain.models import DuplicateDetectionResult, SimilarIncidentMatch

DEFAULT_CHAT_MODEL = "gemini-3.5-flash-lite"
SIMILARITY_THRESHOLD = 0.50
MAX_CANDIDATES = 5
LLM_TIMEOUT_SECONDS = 30

STRATEGY_HEURISTIC = "heuristic"
STRATEGY_SHORT_CIRCUIT = "semantic_short_circuit"
STRATEGY_LLM = "semantic_llm_verification"
STRATEGY_FALLBACK = "heuristic_fallback"

_LOG_PREFIX = "incidentops.duplicates"


def _log(message: str) -> None:
    """Emite diagnóstico por `stderr`: el registro del incidente no se aborta."""
    print(f"{_LOG_PREFIX}: {message}", file=sys.stderr, flush=True)


class _DuplicateVerdict(BaseModel):
    """Salida estructurada que se exige al LLM (esquema interno del adaptador).

    No cruza hacia el dominio: se traduce a `DuplicateDetectionResult`.
    """

    duplicate_ids: List[str] = Field(
        default_factory=list,
        description=(
            "Identificadores de los candidatos que son duplicados reales del "
            "incidente nuevo (misma falla o causa raíz probable). Lista vacía si "
            "ninguno lo es."
        ),
    )
    rationale: str = Field(
        description="Justificación breve en español de la decisión, citando la causa raíz."
    )


class HeuristicDuplicateDetector(DuplicateDetectorPort):
    """Detección determinista por igualdad de `duplicate_group_key`."""

    def __init__(self, repository: IncidentRepositoryPort) -> None:
        self.repository = repository

    def detect_open_duplicates(
        self,
        incident_id: str,
        title: str,
        raw_text: str,
        duplicate_group_key: str,
    ) -> DuplicateDetectionResult:
        """Devuelve los incidentes abiertos con la misma clave, excluyendo el propio.

        Es el comportamiento histórico de la creación: solo la clave determinista
        decide, el orden es del más antiguo al más reciente (orden del puerto) y
        nunca se consideran incidentes `RESOLVED`.
        """
        if not duplicate_group_key:
            return DuplicateDetectionResult(
                is_duplicate=False,
                duplicate_of=[],
                strategy=STRATEGY_HEURISTIC,
                rationale="El reporte no tiene clave de agrupación de duplicados.",
                candidate_ids=[],
            )

        open_duplicates = self.repository.find_open_duplicates(duplicate_group_key)
        duplicate_of = [
            duplicate.incident_id
            for duplicate in open_duplicates
            if duplicate.incident_id != incident_id
        ]
        if duplicate_of:
            rationale = (
                f"{len(duplicate_of)} incidente(s) abierto(s) comparten la clave "
                f"{duplicate_group_key}."
            )
        else:
            rationale = (
                f"Ningún incidente abierto comparte la clave {duplicate_group_key}."
            )
        return DuplicateDetectionResult(
            is_duplicate=bool(duplicate_of),
            duplicate_of=duplicate_of,
            strategy=STRATEGY_HEURISTIC,
            rationale=rationale,
            candidate_ids=list(duplicate_of),
        )


class DetectorState(TypedDict, total=False):
    """Estado tipado del grafo: entrada del reporte y decisión acumulada."""

    incident_id: str
    title: str
    raw_text: str
    duplicate_group_key: str
    candidates: List[SimilarIncidentMatch]
    duplicate_of: List[str]
    is_duplicate: bool
    strategy: str
    rationale: str
    candidate_ids: List[str]
    store_error: Optional[str]
    needs_fallback: bool


class LangGraphDuplicateDetector(DuplicateDetectorPort):
    """Detección semántica con verificación por LLM y fallback determinista.

    Grafo: `retrieve_candidates` → (enrutador) → `verify_duplicates` → (enrutador)
    → `fallback_heuristic` o fin. Sin candidatos no se invoca al modelo; ante un
    error del almacén vectorial o del modelo se degrada al heurístico.
    """

    def __init__(
        self,
        semantic_store: IncidentSemanticSearchPort,
        repository: IncidentRepositoryPort,
        llm=None,
    ) -> None:
        self.semantic_store = semantic_store
        self._heuristic = HeuristicDuplicateDetector(repository)
        self._llm = llm
        self._structured = None
        self._graph = self._build_graph()

    # --- construcción del grafo -------------------------------------------------

    def _build_graph(self):
        """Compila el grafo una sola vez: los nodos son métodos del adaptador."""
        builder = StateGraph(DetectorState)
        builder.add_node("retrieve_candidates", self._retrieve_candidates)
        builder.add_node("verify_duplicates", self._verify_duplicates)
        builder.add_node("fallback_heuristic", self._fallback_heuristic)
        builder.add_edge(START, "retrieve_candidates")
        builder.add_conditional_edges(
            "retrieve_candidates",
            self._route_after_retrieval,
            {
                "fallback_heuristic": "fallback_heuristic",
                "verify_duplicates": "verify_duplicates",
                END: END,
            },
        )
        builder.add_conditional_edges(
            "verify_duplicates",
            self._route_after_verification,
            {"fallback_heuristic": "fallback_heuristic", END: END},
        )
        builder.add_edge("fallback_heuristic", END)
        return builder.compile()

    # --- nodos ------------------------------------------------------------------

    def _retrieve_candidates(self, state: DetectorState) -> Dict[str, object]:
        """Nodo 1: recupera hasta 5 incidentes abiertos parecidos por similitud."""
        try:
            candidates = self.semantic_store.search_similar(
                f"{state['title']}\n{state['raw_text']}",
                limit=MAX_CANDIDATES,
                only_open=True,
                exclude_incident_id=state["incident_id"],
                min_similarity=SIMILARITY_THRESHOLD,
            )
        except Exception as exc:  # cualquier fallo degrada al fallback determinista
            _log(f"almacén semántico no disponible: {exc!r}")
            return {"candidates": [], "store_error": repr(exc)}

        if not candidates:
            # Cortocircuito: sin evidencia semántica no se invoca al modelo.
            return {
                "candidates": [],
                "store_error": None,
                "is_duplicate": False,
                "duplicate_of": [],
                "strategy": STRATEGY_SHORT_CIRCUIT,
                "rationale": (
                    "Ningún incidente abierto supera el umbral de similitud; "
                    "no se invocó al modelo."
                ),
                "candidate_ids": [],
            }
        return {"candidates": list(candidates), "store_error": None}

    def _verify_duplicates(self, state: DetectorState) -> Dict[str, object]:
        """Nodo 2: pide al LLM que descarte falsos positivos entre los candidatos."""
        candidates = state.get("candidates") or []
        try:
            verdict = self._ask_model(state, candidates)
        except Exception as exc:  # cuota, timeout, clave o red: se degrada
            _log(f"verificación con LLM no disponible: {exc!r}")
            return {"needs_fallback": True}

        valid_ids = {candidate.incident_id for candidate in candidates}
        duplicate_of = [
            incident_id
            for incident_id in verdict.duplicate_ids
            if incident_id in valid_ids
        ]
        rationale = verdict.rationale.strip() or (
            "El modelo no justificó la decisión; se conservan los duplicados confirmados."
        )
        return {
            "is_duplicate": bool(duplicate_of),
            "duplicate_of": duplicate_of,
            "strategy": STRATEGY_LLM,
            "rationale": rationale,
            "candidate_ids": [candidate.incident_id for candidate in candidates],
            "needs_fallback": False,
        }

    def _fallback_heuristic(self, state: DetectorState) -> Dict[str, object]:
        """Nodo 3: reproduce la decisión determinista y la marca como fallback."""
        result = self._heuristic.detect_open_duplicates(
            incident_id=state["incident_id"],
            title=state["title"],
            raw_text=state["raw_text"],
            duplicate_group_key=state["duplicate_group_key"],
        )
        result = replace(result, strategy=STRATEGY_FALLBACK)
        return {
            "is_duplicate": result.is_duplicate,
            "duplicate_of": list(result.duplicate_of),
            "strategy": result.strategy,
            "rationale": result.rationale,
            "candidate_ids": list(result.candidate_ids),
            "needs_fallback": False,
        }

    # --- enrutadores condicionales ----------------------------------------------

    def _route_after_retrieval(self, state: DetectorState) -> str:
        """Sin almacén → fallback; sin candidatos → fin directo; si no, verificar."""
        if state.get("store_error"):
            return "fallback_heuristic"
        if not state.get("candidates"):
            return END
        return "verify_duplicates"

    def _route_after_verification(self, state: DetectorState) -> str:
        """Si el modelo falló, degrada al heurístico; si respondió, termina."""
        return "fallback_heuristic" if state.get("needs_fallback") else END

    # --- modelo -----------------------------------------------------------------

    def _ask_model(
        self, state: DetectorState, candidates: List[SimilarIncidentMatch]
    ) -> _DuplicateVerdict:
        """Invoca el LLM con salida estructurada sobre el incidente y sus candidatos."""
        return self._structured_chain().invoke(self._build_prompt(state, candidates))

    def _structured_chain(self):
        """Construye perezosamente la cadena con salida estructurada."""
        if self._structured is None:
            self._structured = self._chat_model().with_structured_output(
                _DuplicateVerdict
            )
        return self._structured

    def _chat_model(self):
        """Construye perezosamente el modelo de chat; sin clave, falla y cae al fallback."""
        if self._llm is None:
            api_key = os.environ.get("GEMINI_API_KEY")
            if not api_key:
                raise ValueError(
                    "Falta GEMINI_API_KEY para verificar duplicados con el modelo"
                )
            # Import local: el paquete solo se necesita en el camino con LLM.
            from langchain_google_genai import ChatGoogleGenerativeAI

            self._llm = ChatGoogleGenerativeAI(
                model=os.environ.get("GEMINI_MODEL", DEFAULT_CHAT_MODEL),
                api_key=api_key,
                temperature=0,
                max_retries=1,
                timeout=LLM_TIMEOUT_SECONDS,
            )
        return self._llm

    @staticmethod
    def _build_prompt(
        state: DetectorState, candidates: List[SimilarIncidentMatch]
    ) -> str:
        """Compone el prompt en español con el incidente nuevo y sus candidatos."""
        lineas = [
            "Eres un ingeniero de guardia que decide si un incidente nuevo duplica "
            "a alguno de los incidentes abiertos recuperados por similitud.",
            "Criterio: es duplicado solo si describe la MISMA falla o una causa raíz "
            "probable compartida. Compartir componente sin compartir síntoma NO es "
            "duplicado. Ante la duda, no lo marques.",
            "",
            "Incidente nuevo:",
            f"- id: {state['incident_id']}",
            f"- titulo: {state['title']}",
            f"- clave de agrupacion: {state['duplicate_group_key']}",
            f"- reporte: {state['raw_text']}",
            "",
            "Candidatos:",
        ]
        for candidate in candidates:
            lineas.append(
                f"- id: {candidate.incident_id} | componente: {candidate.component} "
                f"| estado: {candidate.status} "
                f"| similitud: {candidate.similarity_score:.3f}"
            )
            lineas.append(f"  titulo: {candidate.title}")
            lineas.append(f"  fragmento: {candidate.snippet}")
        lineas.extend(
            [
                "",
                "Devuelve en duplicate_ids solo los identificadores confirmados y "
                "explica en rationale la causa raíz compartida o por que ninguno lo es.",
            ]
        )
        return "\n".join(lineas)

    # --- puerto -----------------------------------------------------------------

    def detect_open_duplicates(
        self,
        incident_id: str,
        title: str,
        raw_text: str,
        duplicate_group_key: str,
    ) -> DuplicateDetectionResult:
        """Ejecuta el grafo y traduce el estado final al resultado del dominio."""
        final: DetectorState = self._graph.invoke(
            {
                "incident_id": incident_id,
                "title": title,
                "raw_text": raw_text,
                "duplicate_group_key": duplicate_group_key,
            }
        )
        return DuplicateDetectionResult(
            is_duplicate=bool(final.get("is_duplicate", False)),
            duplicate_of=list(final.get("duplicate_of", [])),
            strategy=str(final.get("strategy", STRATEGY_SHORT_CIRCUIT)),
            rationale=str(final.get("rationale", "")),
            candidate_ids=list(final.get("candidate_ids", [])),
        )
