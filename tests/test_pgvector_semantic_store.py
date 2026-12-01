"""Pruebas unitarias del adaptador de búsqueda semántica con pgvector.

Corren sin PostgreSQL, sin red y sin credenciales: la conexión del adaptador es
diferida y aquí se sustituye por un doble que registra el SQL ejecutado, los
parámetros y los `commit`. El proveedor de embeddings también es un doble con la
dimensión del esquema (768).
"""

from dataclasses import FrozenInstanceError
from typing import Any, Dict, List, Optional

import pytest
from pgvector import Vector

from src.adapters.outbound import pgvector_semantic_store as store_module
from src.adapters.outbound.pgvector_semantic_store import (
    EMBEDDING_DIMENSIONS,
    PgVectorIncidentSemanticStore,
)
from src.application.ports import DuplicateDetectorPort, IncidentSemanticSearchPort
from src.domain.models import DuplicateDetectionResult, SimilarIncidentMatch

DSN = "postgresql://usuario:secreto@localhost:5432/incidentops"


class _FakeCursor:
    """Cursor mínimo que anota cada sentencia en el registro compartido."""

    def __init__(self, log: List[tuple]) -> None:
        self._log = log

    def __enter__(self) -> "_FakeCursor":
        return self

    def __exit__(self, *exc_info: Any) -> bool:
        return False

    def execute(self, query: str, params: Any = None) -> None:
        self._log.append(("cursor.execute", query, params))


class _FakeResult:
    """Resultado de `execute` sobre la conexión, con filas prefijadas."""

    def __init__(self, rows: List[Dict[str, Any]]) -> None:
        self._rows = rows

    def fetchall(self) -> List[Dict[str, Any]]:
        return self._rows

    def fetchone(self) -> Optional[Dict[str, Any]]:
        return self._rows[0] if self._rows else None


class _FakeConnection:
    """Conexión doble: registra sentencias y devuelve filas prefijadas."""

    def __init__(self, log: List[tuple], rows: Optional[List[Dict[str, Any]]] = None) -> None:
        self.log = log
        self.rows = rows or []
        self.closed = False

    def cursor(self) -> _FakeCursor:
        return _FakeCursor(self.log)

    def execute(self, query: str, params: Any = None) -> _FakeResult:
        self.log.append(("execute", query, params))
        return _FakeResult(self.rows)

    def commit(self) -> None:
        self.log.append(("commit",))


class _FakeEmbeddings:
    """Proveedor de embeddings determinista de la dimensión exigida."""

    def __init__(self) -> None:
        self.texts: List[str] = []

    def embed_query(self, text: str) -> List[float]:
        self.texts.append(text)
        return [0.01] * EMBEDDING_DIMENSIONS


def _install(monkeypatch: pytest.MonkeyPatch, rows=None):
    """Sustituye `psycopg.connect` y `register_vector` por dobles instrumentados."""
    log: List[tuple] = []
    connection = _FakeConnection(log, rows)

    def _connect(*args: Any, **kwargs: Any) -> _FakeConnection:
        log.append(("connect", args[0], kwargs.get("row_factory")))
        return connection

    monkeypatch.setattr(store_module.psycopg, "connect", _connect)
    monkeypatch.setattr(
        store_module, "register_vector", lambda conn: log.append(("register_vector",))
    )
    return connection, log


def _statements(log: List[tuple]) -> List[str]:
    """Extrae las sentencias SQL del registro, en orden de ejecución."""
    return [entry[1] for entry in log if entry[0].endswith("execute")]


def test_adaptador_cumple_el_puerto_sin_servidor() -> None:
    """Dado un adaptador recién construido y sin servidor, cuando se inspecciona,
    entonces satisface el puerto de búsqueda semántica y no abre conexión."""
    store = PgVectorIncidentSemanticStore(dsn=DSN, embeddings=_FakeEmbeddings())

    assert isinstance(store, IncidentSemanticSearchPort)
    assert store._conn is None


def test_inicializacion_del_esquema_confirma_la_extension_antes_de_registrarla(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Dado un adaptador sin conexión, cuando se usa por primera vez, entonces
    crea la extensión, hace commit, registra el tipo vector y crea tabla e
    índice HNSW en ese orden."""
    _, log = _install(monkeypatch)
    store = PgVectorIncidentSemanticStore(dsn=DSN, embeddings=_FakeEmbeddings())

    store.index_incident(
        incident_id="INC-1001",
        title="Caída del gateway de pagos",
        raw_text="Errores HTTP 502 en todos los cobros.",
        component="payments-gateway",
        status="OPEN",
    )

    assert log[0] == ("connect", DSN, store_module.dict_row)
    assert log[1][:2] == ("cursor.execute", "CREATE EXTENSION IF NOT EXISTS vector")
    assert log[2] == ("commit",)
    assert log[3] == ("register_vector",)

    statements = _statements(log)
    assert "CREATE TABLE IF NOT EXISTS incident_embeddings" in statements[1]
    assert "embedding vector(768) NOT NULL" in statements[1]
    assert "USING hnsw (embedding vector_cosine_ops)" in statements[2]
    assert log[-1] == ("commit",)


def test_index_incident_hace_upsert_con_vector_de_768(monkeypatch: pytest.MonkeyPatch) -> None:
    """Dado un incidente, cuando se indexa, entonces hace upsert por identificador
    y envía un `Vector` de 768 dimensiones con el texto título+cuerpo."""
    connection, log = _install(monkeypatch)
    embeddings = _FakeEmbeddings()
    store = PgVectorIncidentSemanticStore(dsn=DSN, embeddings=embeddings)

    store.index_incident(
        incident_id="INC-1001",
        title="Caída del gateway de pagos",
        raw_text="Errores HTTP 502 en todos los cobros.",
        component="payments-gateway",
        status="OPEN",
    )

    upserts = [entry for entry in log if entry[0] == "execute"]
    assert len(upserts) == 1
    _, sql, params = upserts[0]
    assert "ON CONFLICT (incident_id) DO UPDATE" in sql
    assert "%s::vector" in sql
    assert params[:5] == (
        "INC-1001",
        "Caída del gateway de pagos",
        "Errores HTTP 502 en todos los cobros.",
        "payments-gateway",
        "OPEN",
    )
    assert isinstance(params[5], Vector)
    assert params[5].dimensions() == EMBEDDING_DIMENSIONS
    assert embeddings.texts == ["Caída del gateway de pagos\nErrores HTTP 502 en todos los cobros."]
    assert connection.log[-1] == ("commit",)


def test_search_similar_filtra_activos_excluye_y_ordena_por_similitud(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Dada una consulta con `only_open` y exclusión, cuando se buscan parecidos,
    entonces filtra estados activos, omite el propio incidente y mapea las filas
    a coincidencias tipadas con fragmento truncado."""
    rows = [
        {
            "incident_id": "INC-1006",
            "title": "Caída de la pasarela de cobros",
            "component": "payments-gateway",
            "status": "OPEN",
            "raw_text": "x" * 300,
            "similarity_score": 0.91,
        }
    ]
    _, log = _install(monkeypatch, rows)
    embeddings = _FakeEmbeddings()
    store = PgVectorIncidentSemanticStore(dsn=DSN, embeddings=embeddings)

    matches = store.search_similar(
        "el gateway de pagos devuelve 502",
        limit=3,
        only_open=True,
        exclude_incident_id="INC-1001",
        min_similarity=0.6,
    )

    searches = [entry for entry in log if entry[0] == "execute"]
    assert len(searches) == 1
    _, sql, params = searches[0]
    assert "1 - (embedding <=> %s::vector) AS similarity_score" in sql
    assert "status IN ('OPEN', 'IN_PROGRESS', 'ESCALATION_REQUIRED')" in sql
    assert "incident_id <> %s" in sql
    assert "ORDER BY embedding <=> %s::vector LIMIT %s" in sql
    assert isinstance(params[0], Vector) and isinstance(params[1], Vector)
    assert params[0].dimensions() == EMBEDDING_DIMENSIONS
    assert params[2] == 0.6
    assert params[3] == "INC-1001"
    assert isinstance(params[4], Vector) and params[4].dimensions() == EMBEDDING_DIMENSIONS
    assert params[5] == 3
    assert len(params) == 6
    assert embeddings.texts == ["el gateway de pagos devuelve 502"]

    assert len(matches) == 1
    match = matches[0]
    assert isinstance(match, SimilarIncidentMatch)
    assert match.incident_id == "INC-1006"
    assert match.status == "OPEN"
    assert match.similarity_score == 0.91
    assert len(match.snippet) == 120


def test_search_similar_sin_filtro_de_activos_no_impone_estados(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Dada una búsqueda con `only_open=False`, cuando se ejecuta, entonces el SQL
    no restringe estados y el límite se respeta."""
    _, log = _install(monkeypatch, [])
    store = PgVectorIncidentSemanticStore(dsn=DSN, embeddings=_FakeEmbeddings())

    matches = store.search_similar("consulta", limit=5, only_open=False)

    _, sql, params = log[-1]
    assert "status IN" not in sql
    assert "ORDER BY embedding <=> %s::vector LIMIT %s" in sql
    assert params[2] == 0.45
    assert isinstance(params[3], Vector)
    assert params[4] == 5
    assert len(params) == 5
    assert matches == []


def test_adaptador_valida_la_dimension_del_embedding(monkeypatch: pytest.MonkeyPatch) -> None:
    """Dado un proveedor que devuelve otra dimensión, cuando se indexa, entonces
    falla con un mensaje explícito y no escribe nada."""

    class _WrongEmbeddings:
        def embed_query(self, text: str) -> List[float]:
            return [0.5] * 3

    _, log = _install(monkeypatch)
    store = PgVectorIncidentSemanticStore(dsn=DSN, embeddings=_WrongEmbeddings())

    with pytest.raises(ValueError) as excinfo:
        store.index_incident("INC-1", "t", "texto", "componente", "OPEN")

    assert "dimensión inesperada: 3" in str(excinfo.value)
    assert log == []


def test_sin_gemini_api_key_falla_sin_construir_el_proveedor(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Dado un adaptador sin proveedor inyectado y sin `GEMINI_API_KEY`, cuando se
    usa, entonces falla con un `ValueError` explícito antes de conectar."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    _, log = _install(monkeypatch)
    store = PgVectorIncidentSemanticStore(dsn=DSN)

    with pytest.raises(ValueError) as excinfo:
        store.index_incident("INC-1", "t", "texto", "componente", "OPEN")

    assert "GEMINI_API_KEY" in str(excinfo.value)
    assert log == []


def test_modelos_de_dominio_son_inmutables() -> None:
    """Dados los dos modelos nuevos, cuando se intenta mutarlos, entonces fallan:
    son registros de datos congelados."""
    match = SimilarIncidentMatch(
        incident_id="INC-1",
        title="t",
        component="c",
        status="OPEN",
        similarity_score=0.9,
        snippet="s",
    )
    result = DuplicateDetectionResult(
        is_duplicate=True,
        duplicate_of=["INC-0"],
        strategy="semantic",
        rationale="r",
        candidate_ids=["INC-0"],
    )

    with pytest.raises(FrozenInstanceError):
        match.similarity_score = 0.1  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        result.is_duplicate = False  # type: ignore[misc]


def test_puertos_son_runtime_checkable() -> None:
    """Dados los dos puertos nuevos, cuando se comprueba su conformidad en
    ejecución, entonces aceptan un doble que implementa el contrato."""

    class _Detector:
        def detect_open_duplicates(
            self, incident_id: str, title: str, raw_text: str, duplicate_group_key: str
        ) -> DuplicateDetectionResult:
            return DuplicateDetectionResult(False, [], "semantic", "", [])

    store = PgVectorIncidentSemanticStore(dsn=DSN, embeddings=_FakeEmbeddings())

    assert isinstance(store, IncidentSemanticSearchPort)
    assert isinstance(_Detector(), DuplicateDetectorPort)
    assert not isinstance(store, DuplicateDetectorPort)
