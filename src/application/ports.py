"""Puertos de la aplicación: contratos que los adaptadores outbound implementan."""

from typing import List, Optional, Protocol, runtime_checkable

from src.domain.models import (
    DuplicateDetectionResult,
    Incident,
    IncidentStatus,
    SimilarIncidentMatch,
    TriageResult,
)


@runtime_checkable
class IncidentRepositoryPort(Protocol):
    """Contrato de persistencia de incidentes para los adaptadores secundarios.

    Cubre la lectura del hito actual (H002) y sienta la base de la escritura
    (H003) y del chequeo operativo (H004).
    """

    def save_incident(self, incident: Incident) -> None:
        """Persiste o reemplaza un incidente por su identificador.

        La clasificación (equipo recomendado y clave de agrupación) viaja en la
        entidad: es la única fuente de verdad (constitución, Principio I).
        """
        ...

    def get_incident(self, incident_id: str) -> Optional[Incident]:
        """Devuelve el incidente con el identificador dado, o None si no existe."""
        ...

    def find_open_duplicates(self, duplicate_group_key: str) -> List[Incident]:
        """Devuelve los incidentes activos con la clave de duplicado dada (base de H003)."""
        ...

    def list_active_incidents(self, component_filter: Optional[str] = None) -> List[Incident]:
        """Devuelve los incidentes activos (OPEN, IN_PROGRESS, ESCALATION_REQUIRED)."""
        ...

    def check_health(self) -> bool:
        """Verifica la conectividad operativa del almacén (base de H004)."""
        ...


@runtime_checkable
class IncidentSemanticSearchPort(Protocol):
    """Contrato de búsqueda semántica de incidentes por similitud.

    El dominio solo ve coincidencias tipadas: el motor vectorial, el proveedor
    de embeddings y la dimensión del vector quedan del lado del adaptador.
    """

    def index_incident(
        self,
        incident_id: str,
        title: str,
        raw_text: str,
        component: str,
        status: IncidentStatus,
    ) -> None:
        """Indexa o reindexa un incidente para que sea recuperable por similitud."""
        ...

    def search_similar(
        self,
        query_text: str,
        limit: int = 5,
        only_open: bool = True,
        exclude_incident_id: Optional[str] = None,
        min_similarity: float = 0.45,
    ) -> List[SimilarIncidentMatch]:
        """Devuelve las coincidencias más parecidas al texto de consulta.

        Con `only_open=True` restringe a incidentes activos y con
        `exclude_incident_id` omite el propio incidente que se está evaluando.
        """
        ...


@runtime_checkable
class DuplicateDetectorPort(Protocol):
    """Contrato de detección de duplicados abiertos de un reporte entrante."""

    def detect_open_duplicates(
        self,
        incident_id: str,
        title: str,
        raw_text: str,
        duplicate_group_key: str,
    ) -> DuplicateDetectionResult:
        """Decide si el reporte duplica un incidente abierto y justifica la decisión."""
        ...


@runtime_checkable
class TriageClassifierPort(Protocol):
    """Contrato de clasificación de triaje de un reporte entrante (ADR-008).

    El motor de reglas del dominio es el *baseline* y el mecanismo de respaldo
    obligatorio; un clasificador con IA que implemente este puerto puede producir
    la clasificación enriquecida, con respaldo determinista garantizado ante
    cualquier fallo (constitución, Principio I, enmienda ADR-008).
    """

    def classify(self, incident_id: str, raw_text: str) -> TriageResult:
        """Clasifica un reporte y devuelve la clasificación enriquecida.

        La estrategia (`heuristic`, `langgraph_agent`, `heuristic_fallback`) y
        los incidentes similares consultados como referencia viajan en el
        resultado, siempre dentro de los vocabularios cerrados del dominio.
        """
        ...
