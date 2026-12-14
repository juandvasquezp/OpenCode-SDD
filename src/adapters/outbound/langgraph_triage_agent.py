"""Adaptadores de clasificación de triaje (ADR-008).

Dos implementaciones del puerto `TriageClassifierPort`:

- `RuleBasedTriageClassifier`: envuelve el motor determinista del dominio
  (`classify_incident_report`). Es el *baseline* compuesto por defecto y el
  mecanismo de respaldo obligatorio.
- `LangGraphTriageAgent`: grafo de estados que consulta el historial de
  incidentes similares como referencia de contexto y delega la clasificación en
  un LLM con salida estructurada, validada contra los vocabularios cerrados del
  dominio. Ante falta de credencial, error del modelo o salida fuera de
  vocabulario degrada automáticamente al motor de reglas.

El adaptador escribe diagnóstico exclusivamente por `stderr`: la clasificación
nunca deja de responder por un fallo del proveedor de IA (constitución,
Principio I, enmienda ADR-008).
"""

import os
import sys
from dataclasses import replace
from typing import Dict, List, Optional, TypedDict, get_args

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

from src.adapters.outbound.observability import configure_mlflow_tracing
from src.application.ports import IncidentSemanticSearchPort, TriageClassifierPort
from src.domain.models import (
    VALID_DUPLICATE_GROUP_KEYS,
    VALID_TEAMS,
    SeverityLevel,
    SimilarIncidentMatch,
    TriageResult,
)
from src.domain.triage_rules import classify_incident_report

DEFAULT_CHAT_MODEL = "gemini-3.5-flash-lite"
MIN_SIMILARITY = 0.45
MAX_SIMILAR_REFERENCES = 3
LLM_TIMEOUT_SECONDS = 30

STRATEGY_HEURISTIC = "heuristic"
STRATEGY_AGENT = "langgraph_agent"
STRATEGY_FALLBACK = "heuristic_fallback"

# Vocabulario cerrado de severidades: única fuente es el tipo del dominio.
VALID_SEVERITIES = frozenset(get_args(SeverityLevel))

# Componentes derivados del vocabulario cerrado de claves (componente:síntoma).
VALID_COMPONENTS = frozenset(
    key.split(":", 1)[0] for key in VALID_DUPLICATE_GROUP_KEYS
)

_LOG_PREFIX = "incidentops.triage"


def _log(message: str) -> None:
    """Emite diagnóstico por `stderr`: la clasificación no se aborta."""
    print(f"{_LOG_PREFIX}: {message}", file=sys.stderr, flush=True)


class _TriageVerdict(BaseModel):
    """Salida estructurada que se exige al LLM (esquema interno del adaptador).

    No cruza hacia el dominio: se traduce a `TriageResult`, cuya construcción
    valida los vocabularios cerrados y falla ruidosamente fuera de ellos.
    """

    severity: str = Field(description="Severidad P0-P3 según el impacto real.")
    component: str = Field(description="Componente afectado del vocabulario válido.")
    recommended_team: str = Field(
        description="Uno de los cuatro equipos válidos de IncidentOps."
    )
    duplicate_group_key: str = Field(
        description="Clave de agrupación de duplicados del vocabulario cerrado."
    )
    rationale: str = Field(
        description="Justificación breve en español de la clasificación."
    )


class RuleBasedTriageClassifier(TriageClassifierPort):
    """Clasificación determinista por las reglas ordenadas del dominio.

    En modo por defecto reporta `heuristic` (composición sin credencial); en
    modo respaldo reporta `heuristic_fallback` (degradación del agente).
    """

    def __init__(self, fallback_mode: bool = False) -> None:
        self._fallback_mode = fallback_mode

    def classify(self, incident_id: str, raw_text: str) -> TriageResult:
        """Aplica las reglas del dominio y marca la estrategia del camino."""
        result = classify_incident_report(incident_id, raw_text)
        strategy = STRATEGY_FALLBACK if self._fallback_mode else STRATEGY_HEURISTIC
        return replace(result, strategy=strategy)


class TriageAgentState(TypedDict, total=False):
    """Estado tipado del grafo: entrada del reporte y clasificación acumulada."""

    incident_id: str
    raw_text: str
    similar_incidents: List[SimilarIncidentMatch]
    similar_incident_ids: List[str]
    store_error: Optional[str]
    severity: str
    component: str
    recommended_team: str
    duplicate_group_key: str
    rationale: str
    strategy: str
    needs_fallback: bool


class LangGraphTriageAgent(TriageClassifierPort):
    """Clasificación agéntica con referencia de historial y fallback determinista.

    Grafo: `retrieve_similar_incidents` → `reason_triage` → (enrutador) →
    `fallback_rule_based` o fin. La recuperación de contexto nunca aborta: sin
    almacén, sin antecedentes o con error el agente clasifica igualmente; ante
    falta de credencial, fallo del modelo o salida fuera de vocabulario degrada
    al motor de reglas conservando las referencias consultadas.
    """

    def __init__(
        self,
        semantic_store: Optional[IncidentSemanticSearchPort] = None,
        llm=None,
    ) -> None:
        # Trazabilidad opt-in (no-op con MLFLOW_TRACING_ENABLED=false): al
        # vivir aquí, también los evals que instancian el agente directamente
        # quedan instrumentados sin tocar el dominio.
        configure_mlflow_tracing()
        self.semantic_store = semantic_store
        self._llm = llm
        self._structured = None
        self._fallback = RuleBasedTriageClassifier(fallback_mode=True)
        self._graph = self._build_graph()

    # --- construcción del grafo -------------------------------------------------

    def _build_graph(self):
        """Compila el grafo una sola vez: los nodos son métodos del adaptador."""
        builder = StateGraph(TriageAgentState)
        builder.add_node("retrieve_similar_incidents", self._retrieve_similar_incidents)
        builder.add_node("reason_triage", self._reason_triage)
        builder.add_node("fallback_rule_based", self._fallback_rule_based)
        builder.add_edge(START, "retrieve_similar_incidents")
        builder.add_edge("retrieve_similar_incidents", "reason_triage")
        builder.add_conditional_edges(
            "reason_triage",
            self._route_after_reasoning,
            {"fallback_rule_based": "fallback_rule_based", END: END},
        )
        builder.add_edge("fallback_rule_based", END)
        return builder.compile()

    # --- nodos ------------------------------------------------------------------

    def _retrieve_similar_incidents(self, state: TriageAgentState) -> Dict[str, object]:
        """Nodo 1: consulta hasta 3 incidentes similares, abiertos o resueltos.

        La recuperación es evidencia de contexto, no respuesta: si el almacén no
        está configurado, viene vacío o falla, la clasificación continúa con el
        texto del reporte (FR-005 del spec 007).
        """
        if self.semantic_store is None:
            return {"similar_incidents": [], "similar_incident_ids": [], "store_error": None}
        try:
            matches = self.semantic_store.search_similar(
                state["raw_text"],
                limit=MAX_SIMILAR_REFERENCES,
                only_open=False,
                min_similarity=MIN_SIMILARITY,
            )
        except Exception as exc:  # cualquier fallo: se continúa sin referencia
            _log(f"búsqueda de antecedentes no disponible: {exc!r}")
            return {"similar_incidents": [], "similar_incident_ids": [], "store_error": repr(exc)}
        return {
            "similar_incidents": list(matches),
            "similar_incident_ids": [match.incident_id for match in matches],
            "store_error": None,
        }

    def _reason_triage(self, state: TriageAgentState) -> Dict[str, object]:
        """Nodo 2: pide al LLM una clasificación dentro de los vocabularios.

        La construcción de `TriageResult` valida equipos y claves cerradas
        (`__post_init__` del dominio); una severidad fuera de `P0`-`P3` se
        valida aquí. Cualquier salida inválida degrada al motor de reglas.
        """
        try:
            verdict = self._ask_model(state)
            if verdict.severity not in VALID_SEVERITIES:
                raise ValueError(f"Severidad fuera del vocabulario: {verdict.severity}")
            result = TriageResult(
                incident_id=state["incident_id"],
                severity=verdict.severity,
                component=verdict.component,
                recommended_team=verdict.recommended_team,
                duplicate_group_key=verdict.duplicate_group_key,
                rationale=verdict.rationale.strip() or "El modelo no justificó la decisión.",
            )
        except Exception as exc:  # credencial, timeout, red o vocabulario: se degrada
            _log(f"clasificación con LLM no disponible: {exc!r}")
            return {"needs_fallback": True}

        return {
            "severity": result.severity,
            "component": result.component,
            "recommended_team": result.recommended_team,
            "duplicate_group_key": result.duplicate_group_key,
            "rationale": result.rationale,
            "strategy": STRATEGY_AGENT,
            "needs_fallback": False,
        }

    def _fallback_rule_based(self, state: TriageAgentState) -> Dict[str, object]:
        """Nodo 3: reproduce la clasificación determinista y conserva evidencia.

        Las referencias consultadas antes del fallo se conservan en el
        resultado (decisión de clarificación del spec 007): documentan qué
        historial se revisó aunque la clasificación sea la de las reglas.
        """
        result = self._fallback.classify(state["incident_id"], state["raw_text"])
        return {
            "severity": result.severity,
            "component": result.component,
            "recommended_team": result.recommended_team,
            "duplicate_group_key": result.duplicate_group_key,
            "rationale": result.rationale,
            "strategy": result.strategy,
            "similar_incident_ids": list(state.get("similar_incident_ids") or []),
            "needs_fallback": False,
        }
    # --- enrutadores condicionales ----------------------------------------------

    def _route_after_reasoning(self, state: TriageAgentState) -> str:
        """Si el modelo falló o salió del vocabulario, degrada; si no, termina."""
        return "fallback_rule_based" if state.get("needs_fallback") else END

    # --- modelo -----------------------------------------------------------------

    def _ask_model(self, state: TriageAgentState) -> _TriageVerdict:
        """Invoca al LLM con salida estructurada sobre el reporte y su contexto."""
        return self._structured_chain().invoke(self._build_prompt(state))

    def _structured_chain(self):
        """Construye perezosamente la cadena con salida estructurada."""
        if self._structured is None:
            self._structured = self._chat_model().with_structured_output(_TriageVerdict)
        return self._structured

    def _chat_model(self):
        """Construye perezosamente el modelo de chat; sin clave, cae al fallback."""
        if self._llm is None:
            api_key = os.environ.get("GEMINI_API_KEY")
            if not api_key:
                raise ValueError("Falta GEMINI_API_KEY para clasificar con el modelo")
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
    def _build_prompt(state: TriageAgentState) -> str:
        """Compone el prompt en español con vocabularios del dominio y contexto."""
        lineas = [
            "Eres el ingeniero de guardia de IncidentOps y clasificas reportes de "
            "incidentes de producción.",
            "Clasifica por impacto real (radio de afectación, caída global vs. caso "
            "individual, brechas de seguridad), nunca por palabras sueltas como "
            "hoy o urgente.",
            "",
            "Criterios de severidad:",
            "- P0: caída total o brecha de seguridad activa en producción que "
            "afecta a todos los clientes o bloquea el flujo crítico de ingresos.",
            "- P1: degradación severa con riesgo inminente de caída, o incidente "
            "de seguridad confirmado sin explotación masiva activa.",
            "- P2: degradación de rendimiento parcial sin errores, acotada a un "
            "segmento de clientes.",
            "- P3: solicitud individual de un usuario o tarea programada sin "
            "impacto de producción.",
            "",
            f"Equipos válidos (valor único): {', '.join(sorted(VALID_TEAMS))}.",
            f"Componentes válidos: {', '.join(sorted(VALID_COMPONENTS))}.",
            "Claves de agrupación válidas (vocabulario cerrado):",
        ]
        for key in sorted(VALID_DUPLICATE_GROUP_KEYS):
            lineas.append(f"- {key}")
        lineas.extend(
            [
                "",
                "Incidente:",
                f"- id: {state['incident_id']}",
                f"- reporte: {state['raw_text']}",
            ]
        )
        references = state.get("similar_incidents") or []
        if references:
            lineas.extend(
                [
                    "",
                    "Incidentes similares recuperados del historial como referencia "
                    "de contexto (inspiran componente, equipo y clave de forma "
                    "consistente con la historia):",
                ]
            )
            for match in references:
                lineas.append(
                    f"- id: {match.incident_id} | componente: {match.component} "
                    f"| estado: {match.status} "
                    f"| similitud: {match.similarity_score:.3f}"
                )
                lineas.append(f"  titulo: {match.title}")
                lineas.append(f"  fragmento: {match.snippet}")
        lineas.extend(
            [
                "",
                "Devuelve severidad, componente, equipo y clave exclusivamente de "
                "los vocabularios válidos y justifica la clasificación en español.",
            ]
        )
        return "\n".join(lineas)

    # --- puerto -----------------------------------------------------------------

    def classify(self, incident_id: str, raw_text: str) -> TriageResult:
        """Ejecuta el grafo y traduce el estado final al resultado del dominio.

        Ambos nodos terminales (`reason_triage` y `fallback_rule_based`) fijan
        todos los campos, así que el acceso directo es seguro; un estado
        incompleto fallaría ruidosamente en lugar de inventar una clasificación.
        """
        final: TriageAgentState = self._graph.invoke(
            {"incident_id": incident_id, "raw_text": raw_text}
        )
        return TriageResult(
            incident_id=incident_id,
            severity=final["severity"],
            component=final["component"],
            recommended_team=final["recommended_team"],
            duplicate_group_key=final["duplicate_group_key"],
            rationale=final["rationale"],
            strategy=final["strategy"],
            similar_incident_ids=tuple(final.get("similar_incident_ids") or ()),
        )
