"""Trazabilidad opt-in con MLflow 3 para los adaptadores de salida (Semana 5).

Mitiga el riesgo de Repudiation (no poder auditar qué recuperó ni por qué
decidió un agente) sin contaminar las pruebas offline ni violar las fronteras
hexagonales: la instrumentación vive exclusivamente en `src/adapters/outbound/`
—única capa que puede importar `mlflow` sin romper `TID251`— y queda apagada
por defecto con `MLFLOW_TRACING_ENABLED=false`.

Con la bandera apagada todas las funciones son `no-op` baratos (ni siquiera
importan `mlflow`), por lo que `pytest`, la CI y el runtime por defecto no
registran trazas. Con la bandera activa, `configure_mlflow_tracing()` conecta
el tracking server y habilita `mlflow.langchain.autolog()` una sola vez, lo que
convierte las trazas de caja negra de los evals (un solo span `predict_fn`) en
trazas de caja blanca (árbol de spans de LangGraph con las llamadas exactas al
LLM), mientras `record_trace_attributes()` adjunta metadatos propios de
seguridad (`guardrail.*`) al span activo.
"""

import os
import sys
from typing import Dict, Optional

_TRACING_ENV_VAR = "MLFLOW_TRACING_ENABLED"
_TRUTHY_VALUES = frozenset({"1", "true", "yes", "on"})

#: Autolog solo se configura una vez por proceso, incluso si varios
#: adaptadores llaman a `configure_mlflow_tracing()` durante su composición.
_AUTOLOG_CONFIGURED = False


def is_mlflow_tracing_enabled() -> bool:
    """Devuelve `True` solo si `MLFLOW_TRACING_ENABLED` está activa.

    Cualquier valor distinto de los afirmativos (`1`, `true`, `yes`, `on`,
    insensible a mayúsculas) cuenta como apagado: el default seguro es no
    emitir trazas.
    """
    raw = os.environ.get(_TRACING_ENV_VAR, "false").strip().lower()
    return raw in _TRUTHY_VALUES


def configure_mlflow_tracing(
    tracking_uri: Optional[str] = None,
    experiment_name: Optional[str] = None,
) -> bool:
    """Conecta el tracing de MLflow si la bandera opt-in está activa.

    Es idempotente y segura para llamar en cada composición de adaptador:

    - Con `MLFLOW_TRACING_ENABLED=false` (default) es un `no-op` que ni
      siquiera importa `mlflow`; devuelve `False`.
    - Con la bandera activa importa `mlflow`, fija el tracking URI (argumento
      o `MLFLOW_TRACKING_URI`), fija el experimento si se pide y llama a
      `mlflow.langchain.autolog(log_traces=True, silent=True)` una sola vez
      por proceso; devuelve `True`.

    Nunca lanza: un fallo de configuración se reporta por `stderr` y la
    ejecución del incidente continúa sin trazas.
    """
    global _AUTOLOG_CONFIGURED

    if not is_mlflow_tracing_enabled():
        return False

    try:
        import mlflow

        resolved_uri = tracking_uri or os.environ.get("MLFLOW_TRACKING_URI")
        if resolved_uri:
            mlflow.set_tracking_uri(resolved_uri)
        if experiment_name:
            mlflow.set_experiment(experiment_name)
        if not _AUTOLOG_CONFIGURED:
            mlflow.langchain.autolog(log_traces=True, silent=True)
            _AUTOLOG_CONFIGURED = True
        return True
    except Exception as exc:  # la observabilidad jamás rompe el registro
        print(
            f"incidentops.observability: tracing no disponible: {exc!r}",
            file=sys.stderr,
            flush=True,
        )
        return False


def record_trace_attributes(attributes: Dict[str, object]) -> bool:
    """Adjunta atributos serializables al span activo, si existe.

    Pensado para los metadatos de seguridad (`guardrail.injection_detected`,
    `guardrail.flags`, `guardrail.candidate_ids`): si no hay span activo o el
    tracing está apagado, es un `no-op` silencioso que devuelve `False`; ante
    cualquier error del SDK tampoco lanza. Devuelve `True` solo si los
    atributos quedaron adjuntos.
    """
    if not is_mlflow_tracing_enabled() or not attributes:
        return False

    try:
        import mlflow

        span = mlflow.get_current_active_span()
        if span is None:
            return False
        for key, value in attributes.items():
            span.set_attribute(key, value)
        return True
    except Exception:  # la auditoría de la traza nunca rompe la decisión
        return False
