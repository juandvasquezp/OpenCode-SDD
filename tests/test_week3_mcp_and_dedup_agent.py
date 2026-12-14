"""Pruebas de la semana 3: MCP, búsqueda semántica y agente de duplicados.

Todo el módulo es 100 % offline: no hay red, credenciales de Google, PostgreSQL ni
daemon Docker. Se sustituyen los dos colaboradores externos por dobles:

- `InMemoryCosineSemanticStore`: implementa `IncidentSemanticSearchPort` guardando
  los documentos en un diccionario y midiendo similitud coseno en Python puro sobre
  vectores de frecuencia de términos (sin proveedor de embeddings).
- `DeterministicFakeLLM`: imita la interfaz de `ChatGoogleGenerativeAI` con salida
  estructurada y decide con reglas explícitas de causa raíz, siempre igual.

Con ellos se ejercitan los caminos del `LangGraphDuplicateDetector` (verificación
positiva, rechazo de falso positivo, cortocircuito y fallback) y las herramientas
`create_incident` y `search_similar_incidents` del adaptador MCP.
"""

import asyncio
import json
import re
import subprocess
import sys
from collections import Counter
from datetime import datetime
from math import sqrt
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from src.adapters.inbound.mcp_server import create_mcp_server
from src.adapters.outbound.factory import create_repository
from src.adapters.outbound.langgraph_duplicate_detector import (
    HeuristicDuplicateDetector,
    LangGraphDuplicateDetector,
    _DuplicateVerdict,
)
from src.application.ports import IncidentSemanticSearchPort
from src.application.services import IncidentService
from src.domain.models import Incident, SimilarIncidentMatch

PROJECT_ROOT = Path(__file__).resolve().parents[1]

ACTIVE_STATUSES = frozenset({"OPEN", "IN_PROGRESS", "ESCALATION_REQUIRED"})

# --- Textos de los escenarios --------------------------------------------------

PAYMENTS_KEY = "payments-gateway:http-502-outage"
REDIS_KEY = "redis-cluster:sesiones"

PARAPHRASE_ORIGINAL_ID = "INC-3101"
PARAPHRASE_ORIGINAL_TITLE = "Error 502 en la pasarela de pagos"
PARAPHRASE_ORIGINAL_TEXT = (
    "Todos los cobros con tarjeta fallan: el gateway de pagos responde HTTP 502 y "
    "ningun comercio puede completar una compra."
)

PARAPHRASE_NEW_ID = "INC-3102"
PARAPHRASE_NEW_TITLE = "Pasarela de pagos inoperante para cobros"
PARAPHRASE_NEW_TEXT = (
    "Los comercios reportan que no pueden completar compras: el gateway de pagos "
    "devuelve HTTP 502 al procesar cobros con tarjeta."
)

REDIS_LEAK_ID = "INC-3201"
REDIS_LEAK_TITLE = "Fuga de memoria en el cluster de Redis de sesiones"
REDIS_LEAK_TEXT = (
    "El cluster de Redis de sesiones alcanza el 95 por ciento de memoria por una "
    "fuga de memoria en las claves de sesión de los usuarios; el nodo primario "
    "acumula datos sin liberarlos."
)

REDIS_EVICTION_ID = "INC-3202"
REDIS_EVICTION_TITLE = "Redis de sesiones expulsa claves por maxmemory"
REDIS_EVICTION_TEXT = (
    "El cluster de Redis de sesiones expulsa claves de sesión de los usuarios tras "
    "el reinicio de un nodo: la política maxmemory libera memoria antes de que la "
    "carga de trabajo termine."
)

MCP_CREATE_TITLE = "Caída total del gateway de pagos"
MCP_CREATE_TEXT = (
    "Caída total del gateway de pagos: errores HTTP 502 en todos los comercios y "
    "ningún pago logra procesarse."
)
MCP_SEARCH_QUERY = "errores 502 en el gateway de pagos"

# --- Similitud coseno determinista (sin embeddings externos) -------------------

STOPWORDS = frozenset(
    """
    a al algo algun alguna algunas alguno algunos ante antes como con contra cual
    de del desde donde dos el ella ellas ello ellos en entre era es esa esas ese
    eso esos esta estas este esto estos fue ha hasta hay la las le les lo los mas
    me mi mis mucho muy no o os otra otro para pero poco por porque que quien se
    sin sobre solo son su sus te ti tu tus un una unas uno unos y ya tras sido
    ser estan queda quedo puede pueden ningun ninguna todos todas
    """.split()
)
_TOKEN = re.compile(r"[a-záéíóúñü0-9]+")


def _embed(text: str) -> Dict[str, float]:
    """Vector de frecuencia de términos normalizado a norma 1 (sustituto de embeddings)."""
    counts = Counter(
        token
        for token in _TOKEN.findall(text.lower())
        if token not in STOPWORDS and len(token) > 2
    )
    norm = sqrt(sum(count * count for count in counts.values())) or 1.0
    return {token: count / norm for token, count in counts.items()}


def _cosine(left: Dict[str, float], right: Dict[str, float]) -> float:
    """Similitud coseno entre dos vectores dispersos representados como diccionarios."""
    return sum(weight * right.get(token, 0.0) for token, weight in left.items())


class InMemoryCosineSemanticStore(IncidentSemanticSearchPort):
    """Doble en memoria del puerto semántico con similitud coseno en Python.

    No usa pgvector, Gemini ni red: indexa `title + raw_text` como vector de
    términos y resuelve la consulta con la misma métrica que documenta el
    adaptador real (1 - distancia coseno).
    """

    def __init__(self) -> None:
        self.documents: Dict[str, Dict[str, Any]] = {}
        self.queries: List[Dict[str, Any]] = []

    def index_incident(
        self,
        incident_id: str,
        title: str,
        raw_text: str,
        component: str,
        status: str,
    ) -> None:
        self.documents[incident_id] = {
            "incident_id": incident_id,
            "title": title,
            "raw_text": raw_text,
            "component": component,
            "status": status,
            "vector": _embed(f"{title}\n{raw_text}"),
        }

    def search_similar(
        self,
        query_text: str,
        limit: int = 5,
        only_open: bool = True,
        exclude_incident_id: Optional[str] = None,
        min_similarity: float = 0.45,
    ) -> List[SimilarIncidentMatch]:
        self.queries.append(
            {
                "query_text": query_text,
                "limit": limit,
                "only_open": only_open,
                "exclude_incident_id": exclude_incident_id,
                "min_similarity": min_similarity,
            }
        )
        query_vector = _embed(query_text)
        matches: List[SimilarIncidentMatch] = []
        for document in self.documents.values():
            if only_open and document["status"] not in ACTIVE_STATUSES:
                continue
            if exclude_incident_id == document["incident_id"]:
                continue
            score = _cosine(query_vector, document["vector"])
            if score < min_similarity:
                continue
            matches.append(
                SimilarIncidentMatch(
                    incident_id=document["incident_id"],
                    title=document["title"],
                    component=document["component"],
                    status=document["status"],
                    similarity_score=round(score, 6),
                    snippet=document["raw_text"][:120],
                )
            )
        matches.sort(key=lambda match: match.similarity_score, reverse=True)
        return matches[:limit]


# --- LLM falso determinista ----------------------------------------------------

# Causas raíz reconocibles por el doble. Son frases, no palabras sueltas: dos
# reportes de Redis comparten "memoria" pero no la misma falla.
ROOT_CAUSE_ANCHORS: Dict[str, Tuple[str, ...]] = {
    "payments-http-502": ("502", "bad gateway"),
    "redis-memory-leak": ("fuga de memoria", "memory leak"),
    "redis-maxmemory-eviction": ("maxmemory", "expulsa claves", "expulsión de claves"),
}

ROOT_CAUSE_LABELS: Dict[str, str] = {
    "payments-http-502": "caída del gateway de pagos con HTTP 502",
    "redis-memory-leak": "fuga de memoria en Redis",
    "redis-maxmemory-eviction": "expulsión de claves por maxmemory en Redis",
}

_CANDIDATE_ID_LINE = re.compile(r'^<untrusted_similar_incident id="([^"]+)"')


def _root_causes(text: str) -> frozenset:
    """Causas raíz mencionadas en un texto, según el vocabulario del doble."""
    lowered = text.lower()
    return frozenset(
        name
        for name, anchors in ROOT_CAUSE_ANCHORS.items()
        if any(anchor in lowered for anchor in anchors)
    )


def _candidate_blocks(candidates_section: str) -> List[Tuple[str, str]]:
    """Separa el bloque de cada candidato del prompt que construye el adaptador."""
    blocks: List[Tuple[str, str]] = []
    current_id: Optional[str] = None
    current_lines: List[str] = []
    for raw_line in candidates_section.splitlines():
        line = raw_line.strip()
        match = _CANDIDATE_ID_LINE.match(line)
        if match:
            if current_id is not None:
                blocks.append((current_id, "\n".join(current_lines)))
            current_id = match.group(1)
            current_lines = [line]
        elif current_id is not None:
            current_lines.append(line)
    if current_id is not None:
        blocks.append((current_id, "\n".join(current_lines)))
    return blocks


class DeterministicFakeLLM:
    """Doble de `ChatGoogleGenerativeAI`: misma interfaz, decisión por reglas.

    Sin clave, sin red y sin latencia. `invoke` recibe los mensajes del grafo
    (SystemMessage + HumanMessage con el dato externo delimitado en etiquetas
    `<untrusted_...>`), separa el incidente nuevo de sus candidatos y confirma
    solo los candidatos que comparten una causa raíz explícita. Si se inyecta
    `error`, simula un timeout.
    """

    def __init__(self, error: Optional[Exception] = None) -> None:
        self.error = error
        self.structured_calls = 0
        self.prompts: List[Any] = []
        self.schemas: List[Any] = []

    def with_structured_output(self, schema: Any) -> "DeterministicFakeLLM":
        self.schemas.append(schema)
        return self

    def invoke(self, prompt: Any) -> _DuplicateVerdict:
        self.prompts.append(prompt)
        self.structured_calls += 1
        if self.error is not None:
            raise self.error
        human = prompt[-1].content if isinstance(prompt, list) else prompt
        new_section, _, candidates_section = human.partition(
            "Candidatos recuperados del historial"
        )
        candidates_section = candidates_section.split(
            "Devuelve en duplicate_ids", 1
        )[0]
        new_causes = _root_causes(new_section)

        duplicate_ids: List[str] = []
        shared_causes: set = set()
        for candidate_id, block in _candidate_blocks(candidates_section):
            matched = new_causes & _root_causes(block)
            if matched:
                duplicate_ids.append(candidate_id)
                shared_causes |= matched

        if duplicate_ids:
            labels = ", ".join(
                ROOT_CAUSE_LABELS[cause] for cause in sorted(shared_causes)
            )
            rationale = f"Causa raíz compartida: {labels}."
        else:
            rationale = (
                "Los candidatos comparten componente y vocabulario, pero no la "
                "causa raíz: ninguno describe la misma falla. Ante la duda, no se "
                "marca duplicado."
            )
        return _DuplicateVerdict(duplicate_ids=duplicate_ids, rationale=rationale)


# --- Utilidades de los escenarios ----------------------------------------------


def _incident(
    incident_id: str,
    title: str,
    component: str,
    duplicate_group_key: str,
    status: str = "OPEN",
) -> Incident:
    return Incident(
        incident_id=incident_id,
        title=title,
        component=component,
        severity="P0",
        status=status,
        created_at=datetime(2026, 12, 1, 9, 0, 0),
        recommended_team="Backend-Core",
        duplicate_group_key=duplicate_group_key,
    )


def _seed_store(
    store: InMemoryCosineSemanticStore,
    incident_id: str,
    title: str,
    raw_text: str,
    component: str = "payments-gateway",
    status: str = "OPEN",
) -> None:
    store.index_incident(
        incident_id=incident_id,
        title=title,
        raw_text=raw_text,
        component=component,
        status=status,
    )


def _tool_call(server: Any, tool: str, arguments: Optional[Dict[str, Any]] = None):
    """Invoca una herramienta MCP y devuelve la carga JSON que vería el cliente."""
    result = asyncio.run(server.call_tool(tool, arguments or {}))
    assert result.is_error is False, result.content
    return json.loads(result.content[0].text)


# --- Doble del puerto semántico ------------------------------------------------


def test_doble_semantico_cumple_el_puerto_y_ordena_por_similitud() -> None:
    """Dado el doble en memoria, cuando se indexan y consultan incidentes,
    entonces cumple el puerto, ordena por coseno y respeta los filtros."""
    store = InMemoryCosineSemanticStore()
    assert isinstance(store, IncidentSemanticSearchPort)

    _seed_store(
        store,
        PARAPHRASE_ORIGINAL_ID,
        PARAPHRASE_ORIGINAL_TITLE,
        PARAPHRASE_ORIGINAL_TEXT,
    )
    _seed_store(
        store,
        REDIS_LEAK_ID,
        REDIS_LEAK_TITLE,
        REDIS_LEAK_TEXT,
        component="redis-cluster",
    )
    _seed_store(
        store,
        "INC-3199",
        PARAPHRASE_ORIGINAL_TITLE,
        PARAPHRASE_ORIGINAL_TEXT,
        status="RESOLVED",
    )

    matches = store.search_similar(
        f"{PARAPHRASE_NEW_TITLE}\n{PARAPHRASE_NEW_TEXT}",
        only_open=True,
        min_similarity=0.0,
    )

    assert [match.incident_id for match in matches] == [
        PARAPHRASE_ORIGINAL_ID,
        REDIS_LEAK_ID,
    ]
    assert matches[0].similarity_score > matches[1].similarity_score
    assert 0.5 <= matches[0].similarity_score <= 1.0
    assert len(matches[0].snippet) <= 120

    included = store.search_similar(
        f"{PARAPHRASE_NEW_TITLE}\n{PARAPHRASE_NEW_TEXT}",
        only_open=False,
        exclude_incident_id=PARAPHRASE_ORIGINAL_ID,
        min_similarity=0.0,
    )
    assert [match.incident_id for match in included] == ["INC-3199", REDIS_LEAK_ID]


# --- Grafo de duplicados: verificación positiva --------------------------------


def test_bdd_duplicado_parafraseado_se_detecta_con_el_grafo() -> None:
    """Dado un incidente indexado con otras palabras, cuando se evalúa el nuevo
    reporte, entonces el grafo recupera el candidato, el LLM confirma la causa
    raíz y la decisión es semántica con el identificador original."""
    store = InMemoryCosineSemanticStore()
    _seed_store(
        store,
        PARAPHRASE_ORIGINAL_ID,
        PARAPHRASE_ORIGINAL_TITLE,
        PARAPHRASE_ORIGINAL_TEXT,
    )
    llm = DeterministicFakeLLM()
    detector = LangGraphDuplicateDetector(store, create_repository(), llm=llm)

    result = detector.detect_open_duplicates(
        incident_id=PARAPHRASE_NEW_ID,
        title=PARAPHRASE_NEW_TITLE,
        raw_text=PARAPHRASE_NEW_TEXT,
        duplicate_group_key=PAYMENTS_KEY,
    )

    assert result.is_duplicate is True
    assert result.duplicate_of == [PARAPHRASE_ORIGINAL_ID]
    assert result.candidate_ids == [PARAPHRASE_ORIGINAL_ID]
    assert result.strategy == "semantic_llm_verification"
    assert "502" in result.rationale
    assert llm.structured_calls == 1
    assert llm.schemas == [_DuplicateVerdict]
    assert store.queries[-1] == {
        "query_text": f"{PARAPHRASE_NEW_TITLE}\n{PARAPHRASE_NEW_TEXT}",
        "limit": 5,
        "only_open": True,
        "exclude_incident_id": PARAPHRASE_NEW_ID,
        "min_similarity": 0.5,
    }


# --- Grafo de duplicados: rechazo del falso positivo ---------------------------


def test_bdd_falso_positivo_semantico_de_redis_se_rechaza() -> None:
    """Dados dos incidentes de Redis con alta similitud pero causas distintas,
    cuando el nodo LLM los compara, entonces no comparten causa raíz, no se marca
    duplicado y la evidencia recuperada se conserva."""
    store = InMemoryCosineSemanticStore()
    _seed_store(
        store,
        REDIS_LEAK_ID,
        REDIS_LEAK_TITLE,
        REDIS_LEAK_TEXT,
        component="redis-cluster",
    )
    llm = DeterministicFakeLLM()
    detector = LangGraphDuplicateDetector(store, create_repository(), llm=llm)

    retrieved = store.search_similar(
        f"{REDIS_EVICTION_TITLE}\n{REDIS_EVICTION_TEXT}", min_similarity=0.0
    )
    assert retrieved[0].similarity_score >= 0.5, "el escenario exige alta similitud"

    result = detector.detect_open_duplicates(
        incident_id=REDIS_EVICTION_ID,
        title=REDIS_EVICTION_TITLE,
        raw_text=REDIS_EVICTION_TEXT,
        duplicate_group_key=REDIS_KEY,
    )

    assert result.is_duplicate is False
    assert result.duplicate_of == []
    assert result.candidate_ids == [REDIS_LEAK_ID]
    assert result.strategy == "semantic_llm_verification"
    assert "causa raíz" in result.rationale
    assert llm.structured_calls == 1


# --- Grafo de duplicados: cortocircuito y fallback -----------------------------


def test_bdd_sin_candidatos_cortocircuita_sin_invocar_al_modelo() -> None:
    """Dado un almacén sin coincidencias sobre el umbral, cuando se detectan
    duplicados, entonces termina en cortocircuito con cero llamadas al LLM."""
    store = InMemoryCosineSemanticStore()
    _seed_store(
        store,
        REDIS_LEAK_ID,
        REDIS_LEAK_TITLE,
        REDIS_LEAK_TEXT,
        component="redis-cluster",
    )
    llm = DeterministicFakeLLM()
    detector = LangGraphDuplicateDetector(store, create_repository(), llm=llm)

    result = detector.detect_open_duplicates(
        incident_id=PARAPHRASE_NEW_ID,
        title=PARAPHRASE_NEW_TITLE,
        raw_text=PARAPHRASE_NEW_TEXT,
        duplicate_group_key=PAYMENTS_KEY,
    )

    assert result.is_duplicate is False
    assert result.duplicate_of == []
    assert result.candidate_ids == []
    assert result.strategy == "semantic_short_circuit"
    assert llm.structured_calls == 0
    assert len(store.queries) == 1


def test_bdd_fallo_del_modelo_degrada_al_heuristico() -> None:
    """Dado un modelo que expira, cuando hay candidatos semánticos, entonces el
    grafo cae al heurístico y responde con la clave determinista del repositorio."""
    repository = create_repository("sqlite:///:memory:")
    repository.save_incident(
        _incident(
            PARAPHRASE_ORIGINAL_ID,
            PARAPHRASE_ORIGINAL_TITLE,
            "payments-gateway",
            PAYMENTS_KEY,
        )
    )
    store = InMemoryCosineSemanticStore()
    _seed_store(
        store,
        PARAPHRASE_ORIGINAL_ID,
        PARAPHRASE_ORIGINAL_TITLE,
        PARAPHRASE_ORIGINAL_TEXT,
    )
    llm = DeterministicFakeLLM(error=TimeoutError("el proveedor no responde"))
    detector = LangGraphDuplicateDetector(store, repository, llm=llm)

    result = detector.detect_open_duplicates(
        incident_id=PARAPHRASE_NEW_ID,
        title=PARAPHRASE_NEW_TITLE,
        raw_text=PARAPHRASE_NEW_TEXT,
        duplicate_group_key=PAYMENTS_KEY,
    )

    assert llm.structured_calls == 1
    assert result.strategy == "heuristic_fallback"
    assert result.is_duplicate is True
    assert result.duplicate_of == [PARAPHRASE_ORIGINAL_ID]


# --- Herramientas MCP invocadas directamente ----------------------------------


def test_bdd_mcp_create_incident_clasifica_persiste_e_indexa() -> None:
    """Dado el servidor MCP, cuando el cliente invoca create_incident, entonces
    recibe la clasificación determinista, el incidente queda persistido y se
    indexa en el almacén semántico para futuras búsquedas."""
    repository = create_repository("sqlite:///:memory:")
    store = InMemoryCosineSemanticStore()
    service = IncidentService(
        repository=repository,
        semantic_store=store,
        duplicate_detector=HeuristicDuplicateDetector(repository),
    )
    server = create_mcp_server(service=service)

    payload = _tool_call(
        server,
        "create_incident",
        {
            "title": MCP_CREATE_TITLE,
            "raw_text": MCP_CREATE_TEXT,
            "incident_id": "INC-3100",
            "created_at": "2026-12-01T09:00:00",
        },
    )

    assert payload["incident_id"] == "INC-3100"
    assert payload["component"] == "payments-gateway"
    assert payload["severity"] == "P0"
    assert payload["status"] == "OPEN"
    assert payload["duplicate_group_key"] == PAYMENTS_KEY
    assert payload["is_duplicate"] is False
    assert payload["duplicate_of"] == []
    assert payload["created_at"] == "2026-12-01T09:00:00"

    assert service.get_incident_lifecycle("INC-3100")["status"] == "OPEN"
    assert store.documents["INC-3100"]["status"] == "OPEN"
    assert store.documents["INC-3100"]["raw_text"] == MCP_CREATE_TEXT


def test_bdd_mcp_search_similar_incidents_usa_similitud_coseno() -> None:
    """Dado un almacén sembrado, cuando el cliente invoca search_similar_incidents,
    entonces recibe el total y los siete campos por coincidencia, con la
    similitud coseno del doble, el filtro de activos aplicado por defecto y la
    advertencia de contenido no confiable por elemento (Semana 5)."""
    repository = create_repository("sqlite:///:memory:")
    store = InMemoryCosineSemanticStore()
    _seed_store(
        store,
        PARAPHRASE_ORIGINAL_ID,
        PARAPHRASE_ORIGINAL_TITLE,
        PARAPHRASE_ORIGINAL_TEXT,
    )
    _seed_store(
        store,
        "INC-3199",
        PARAPHRASE_ORIGINAL_TITLE,
        PARAPHRASE_ORIGINAL_TEXT,
        status="RESOLVED",
    )
    service = IncidentService(
        repository=repository,
        semantic_store=store,
        duplicate_detector=HeuristicDuplicateDetector(repository),
    )
    server = create_mcp_server(service=service)

    payload = _tool_call(
        server,
        "search_similar_incidents",
        {"query": MCP_SEARCH_QUERY, "limit": 3},
    )

    assert payload["total"] == 1
    match = payload["matches"][0]
    assert match["incident_id"] == PARAPHRASE_ORIGINAL_ID
    assert set(match) == {
        "incident_id",
        "title",
        "component",
        "status",
        "similarity_score",
        "snippet",
        "untrusted_content_warning",
    }
    assert match["untrusted_content_warning"].startswith("untrusted_content:")
    assert match["status"] == "OPEN"
    assert 0.0 <= match["similarity_score"] <= 1.0
    assert 0.5 <= match["similarity_score"], "la consulta y el documento comparten falla"

    including_resolved = _tool_call(
        server,
        "search_similar_incidents",
        {"query": MCP_SEARCH_QUERY, "limit": 3, "only_open": False},
    )
    assert including_resolved["total"] == 2
    assert {item["incident_id"] for item in including_resolved["matches"]} == {
        PARAPHRASE_ORIGINAL_ID,
        "INC-3199",
    }


# --- Fronteras hexagonales ------------------------------------------------------


def test_ruff_check_src_sin_errores_de_fronteras_hexagonales() -> None:
    """Dado el árbol de `src/`, cuando se ejecuta `ruff check src/`, entonces la
    verificación estática de imports entre capas termina con 0 errores."""
    completed = subprocess.run(
        [sys.executable, "-m", "ruff", "check", "src/"],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        timeout=120,
    )

    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert "All checks passed" in completed.stdout
