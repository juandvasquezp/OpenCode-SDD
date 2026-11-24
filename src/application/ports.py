"""Puertos de la aplicación: contratos que los adaptadores outbound implementan."""

from typing import List, Optional, Protocol, runtime_checkable

from src.domain.models import Incident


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
