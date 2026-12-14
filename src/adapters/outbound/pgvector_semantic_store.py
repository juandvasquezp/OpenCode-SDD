"""Adaptador secundario de búsqueda semántica sobre PostgreSQL + pgvector.

Implementa `IncidentSemanticSearchPort` (ADR-006): indexa el texto de cada
incidente como un vector de 768 dimensiones y recupera los más parecidos por
similitud coseno. La conexión es diferida, igual que en
`PostgresIncidentRepository`, para poder instanciar el adaptador sin servidor.

Detalle crítico de psycopg + pgvector: `register_vector(conn)` ejecuta
`TypeInfo.fetch` contra `pg_catalog`, así que la extensión `vector` debe existir
y estar **confirmada** (`commit`) antes de registrarla en la conexión.
"""

import os
from typing import Any, Dict, List, Optional, Protocol

import psycopg
from pgvector import Vector
from pgvector.psycopg import register_vector
from psycopg.rows import dict_row

from src.application.ports import IncidentSemanticSearchPort
from src.domain.models import IncidentStatus, SimilarIncidentMatch

DEFAULT_EMBEDDING_MODEL = "gemini-embedding-001"
EMBEDDING_DIMENSIONS = 768

_EXTENSION = "CREATE EXTENSION IF NOT EXISTS vector"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS incident_embeddings (
    incident_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    raw_text TEXT NOT NULL,
    component TEXT NOT NULL,
    status TEXT NOT NULL,
    embedding vector(768) NOT NULL
)
"""

_INDEX = (
    "CREATE INDEX IF NOT EXISTS idx_incident_embeddings_cosine "
    "ON incident_embeddings USING hnsw (embedding vector_cosine_ops)"
)

_UPSERT = """
INSERT INTO incident_embeddings
    (incident_id, title, raw_text, component, status, embedding)
VALUES (%s, %s, %s, %s, %s, %s::vector)
ON CONFLICT (incident_id) DO UPDATE SET
    title = EXCLUDED.title,
    raw_text = EXCLUDED.raw_text,
    component = EXCLUDED.component,
    status = EXCLUDED.status,
    embedding = EXCLUDED.embedding
"""

_SEARCH = """
SELECT incident_id, title, component, status, raw_text,
       1 - (embedding <=> %s::vector) AS similarity_score
FROM incident_embeddings
WHERE 1 - (embedding <=> %s::vector) >= %s
"""

_SNIPPET_LENGTH = 120


class EmbeddingProvider(Protocol):
    """Proveedor de embeddings mínimo que el adaptador necesita.

    Se declara localmente (duck typing) para no acoplar el adaptador de salida
    a `langchain_core`: cualquier objeto con `embed_query` sirve, incluidos los
    dobles de prueba.
    """

    def embed_query(self, text: str) -> List[float]:
        """Devuelve el vector que representa el texto dado."""
        ...


def _default_embeddings() -> EmbeddingProvider:
    """Construye el proveedor por defecto (Gemini) solo cuando se necesita.

    La construcción es perezosa a propósito: importar o instanciar el adaptador
    no debe exigir credenciales ni red, y la suite de pruebas nunca las usa.
    """
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise ValueError(
            "Falta GEMINI_API_KEY: configura la variable o inyecta un proveedor "
            "de embeddings en PgVectorIncidentSemanticStore"
        )
    # Import local: `langchain_google_genai` es opcional si se inyecta proveedor.
    from langchain_google_genai import GoogleGenerativeAIEmbeddings

    return GoogleGenerativeAIEmbeddings(
        model=os.environ.get("GEMINI_EMBEDDING_MODEL", DEFAULT_EMBEDDING_MODEL),
        output_dimensionality=EMBEDDING_DIMENSIONS,
        api_key=api_key,
    )


class PgVectorIncidentSemanticStore(IncidentSemanticSearchPort):
    """Almacén vectorial de incidentes con pgvector y conexión diferida."""

    def __init__(self, dsn: str, embeddings: Optional[EmbeddingProvider] = None) -> None:
        self.dsn = dsn
        self._embeddings = embeddings
        self._conn: Optional[psycopg.Connection] = None

    def _provider(self) -> EmbeddingProvider:
        """Resuelve el proveedor de embeddings, construyendo el default si falta."""
        if self._embeddings is None:
            self._embeddings = _default_embeddings()
        return self._embeddings

    def _embed(self, text: str) -> List[float]:
        """Calcula el embedding y verifica que tenga la dimensión del esquema."""
        embedding = [float(value) for value in self._provider().embed_query(text)]
        if len(embedding) != EMBEDDING_DIMENSIONS:
            raise ValueError(
                "Embedding de dimensión inesperada: "
                f"{len(embedding)} (se esperaban {EMBEDDING_DIMENSIONS})"
            )
        return embedding

    def _connect(self) -> psycopg.Connection:
        """Abre la conexión en el primer uso y asegura extensión, tabla e índice."""
        if self._conn is None or self._conn.closed:
            conn = psycopg.connect(self.dsn, row_factory=dict_row)
            with conn.cursor() as cursor:
                cursor.execute(_EXTENSION)
            # La extensión debe estar confirmada antes de `register_vector`:
            # el registro consulta `pg_catalog` en busca del tipo `vector`.
            conn.commit()
            register_vector(conn)
            with conn.cursor() as cursor:
                cursor.execute(_SCHEMA)
                cursor.execute(_INDEX)
            conn.commit()
            self._conn = conn
        return self._conn

    def index_incident(
        self,
        incident_id: str,
        title: str,
        raw_text: str,
        component: str,
        status: IncidentStatus,
    ) -> None:
        """Inserta o actualiza el embedding del incidente (upsert por identificador)."""
        embedding = self._embed(f"{title}\n{raw_text}")
        conn = self._connect()
        conn.execute(
            _UPSERT,
            (
                incident_id,
                title,
                raw_text,
                component,
                status,
                Vector(embedding),
            ),
        )
        conn.commit()

    def search_similar(
        self,
        query_text: str,
        limit: int = 5,
        only_open: bool = True,
        exclude_incident_id: Optional[str] = None,
        min_similarity: float = 0.45,
    ) -> List[SimilarIncidentMatch]:
        """Devuelve las coincidencias más parecidas al texto, de mayor a menor.

        La similitud es coseno (`1 - distancia <=>`). Con `only_open=True` solo
        considera estados activos y `exclude_incident_id` omite el incidente que
        se está evaluando para que no se encuentre a sí mismo.
        """
        vector = Vector(self._embed(query_text))
        conn = self._connect()
        query = _SEARCH
        params: List[Any] = [vector, vector, float(min_similarity)]
        if only_open:
            # Apéndice estático (remediación S608 preventiva, H009): literal fijo,
            # sin f-strings ni interpolación de constantes en el SQL.
            query += " AND status IN ('OPEN', 'IN_PROGRESS', 'ESCALATION_REQUIRED')"
        if exclude_incident_id is not None:
            query += " AND incident_id <> %s"
            params.append(exclude_incident_id)
        # Ordenar por el operador de distancia (no por el alias) es lo que permite
        # que el planificador use el índice HNSW declarado en el esquema.
        query += " ORDER BY embedding <=> %s::vector LIMIT %s"
        params.extend([vector, limit])

        rows = conn.execute(query, params).fetchall()
        return [_row_to_match(row) for row in rows]


def _row_to_match(row: Dict[str, Any]) -> SimilarIncidentMatch:
    """Traduce una fila del motor a la coincidencia tipada del dominio."""
    return SimilarIncidentMatch(
        incident_id=row["incident_id"],
        title=row["title"],
        component=row["component"],
        status=row["status"],
        similarity_score=float(row["similarity_score"]),
        snippet=row["raw_text"][:_SNIPPET_LENGTH],
    )
