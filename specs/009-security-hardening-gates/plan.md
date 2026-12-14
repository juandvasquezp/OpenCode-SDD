# Implementation Plan: Endurecimiento de seguridad en adaptadores y quality gates

**Branch**: `009-security-hardening-gates` | **Date**: 2026-12-14 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/009-security-hardening-gates/spec.md`

## Summary

Cerrar los vectores V1 y V4 del threat model de la Semana 5 en dos bloques, con orden EDD
(RED antes del hardening). **Bloque V1**: endurecer `LangGraphTriageAgent` reutilizando los
guardrails de ADR-011 (`inspect_and_sanitize_text`, `wrap_untrusted_xml`,
`sanitize_similar_matches`), agregar el piso determinista `enforce_triage_security_floor` a
`agent_guardrails.py`, reforzar el `SystemMessage` y registrar `guardrail.*` en la traza; la
evidencia es la suite adversarial de 6 casos (`evals/datasets/triage_security_adversarial.json`,
3 scorers deterministas sin juez, runner `evals/run_triage_security_eval.py`) con corridas
`triage_vulnerable_before` (RED) y `triage_hardened_after` (GREEN) en el experimento
`incidentops-triage-security-edd`. **Bloque V4**: autenticación opcional `X-API-Key` en la API
(`hmac.compare_digest`, 401, `/health` público), límites de transporte en Pydantic
(64/200/4000), error 500 genérico, `Dockerfile` no-root (`appuser`), propagación de variables
en compose, remediación de los hallazgos `S` (SQL estático parametrizado en SQLite/PostgreSQL,
`contextlib.suppress` en el legado) y paso bloqueante `ruff --select S` en CI. Todo verificado
con pruebas negativas offline (`tests/test_week5_spec_009.py`) y consolidado en
`QA_SECURITY_LOG.md`.

## Technical Context

**Language/Version**: Python 3.12 (runtime del proyecto, gestionado con `uv`).

**Primary Dependencies**: FastAPI + Pydantic v2 y `hmac` (stdlib) en el adaptador primario;
reutiliza `agent_guardrails.py` y `observability.py` en la capa de salida; SDK `mlflow.genai`
(`evaluate`, `@scorer`, `Feedback`) confinado a `evals/`.

**Storage**: `db-eval` (pgvector :5433) + `mlflow` (:5000) del perfil `eval` para las corridas
en vivo con siembra efímera de `INC-POISON-01/02`; SQLite `:memory:` en las pruebas offline.
La base operativa no se toca.

**Testing**: `pytest` 100% offline: dobles `FakeLLM`/`FakeChain`/stores del patrón de
`tests/test_week5_security_edd.py` para V1, `TestClient` para la API, lectura del `Dockerfile`
para el usuario no-root; quality gate con `--cov-fail-under=80`.

**Target Platform**: Linux local con Docker Compose (perfil `eval`) para las corridas EDD.

**Project Type**: servicio web + agentes (núcleo hexagonal existente; este plan no crea
proyectos nuevos).

**Performance Goals**: N/A (6 casos × 2 corridas; cero llamadas al juez).

**Constraints**: `src/domain/` y `src/application/` sin cambios; `IncidentService` sigue siendo
el único punto de validación de negocio (los límites de transporte son banda anti-DoS más
estricta, no reglas replicadas); `mlflow` vetado por `TID251` en dominio/aplicación/inbound;
`ruff --select S src/` debe quedar limpio; la corrida RED debe ejecutarse ANTES de aplicar el
hardening del agente.

**Scale/Scope**: 6 casos adversariales × 2 corridas × 3 scorers; ≥10 pruebas negativas
acumuladas V1–V4; 9 hallazgos `S` a remediar (8×S608 + 1×S110).

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principio / ADR | Estado | Nota |
| :--- | :--- | :--- |
| §VII Seguridad de agentes y fronteras (v1.4.0) | ✅ Pass | Guardrails y piso en `src/adapters/outbound/`; credenciales por entorno en inbound; gates bloqueantes en CI. |
| §II Arquitectura hexagonal (ADR-003) | ✅ Pass | Sin cambios en dominio/aplicación; los adaptadores dependen hacia dentro; `test_architecture.py` sigue en verde. |
| §I Dominio determinista único | ✅ Pass | El dominio no conoce prompts ni inyecciones; los vocabularios cerrados no cambian. |
| §2 Único punto de validación | ✅ Pass | Los límites de transporte son banda anti-DoS estrictamente más acotada; las reglas de negocio no se replican. |
| §V Pruebas BDD obligatorias | ✅ Pass | Escenarios del spec mapeados 1:1 a `tests/test_week5_spec_009.py` (100% offline). |
| §VI Evaluación fuera del núcleo (ADR-009) | ✅ Pass | Suite adversarial en `evals/`, contenedores del perfil `eval`, juez deshabilitado. |
| ADR-011 Guardrails (V2/V3) | ✅ Pass | Se reutilizan sus primitivas; el piso de triaje es su análogo quirúrgico. |
| ADR-012 Endurecimiento V1/V4 | ✅ Pass | Este plan lo materializa; RED/GREEN como evidencia. |
| ADR-004 Paridad SQLite/PostgreSQL | ✅ Pass | La remediación S608 usa SQL estático parametrizado con los marcadores de cada driver. |

## Project Structure

### Documentation (this feature)

```text
specs/009-security-hardening-gates/
├── plan.md              # This file (/speckit.plan command output)
├── checklists/
│   └── requirements.md  # Validation checklist (/speckit.specify output)
├── contracts/
│   └── security-hardening-contract.md  # Contratos de seguridad verificables
├── spec.md              # Feature specification (/speckit.specify output)
└── tasks.md             # Task breakdown (/speckit.tasks output)
```

### Source Code (repository root)

```text
src/adapters/outbound/
├── agent_guardrails.py              # + enforce_triage_security_floor (V1)
├── langgraph_triage_agent.py        # hardening del nodo de razonamiento (V1)
├── sqlite_repository.py             # SQL estático (S608)
├── postgres_repository.py           # SQL estático (S608)
├── pgvector_semantic_store.py       # SQL estático (S608 preventivo)
└── context_audit.py (legado src/)   # S110 → contextlib.suppress
src/adapters/inbound/api/
├── app.py                            # X-API-Key opcional + 500 genérico (V4)
└── schemas.py                        # límites 64/200/4000 (V4)
evals/
├── datasets/triage_security_adversarial.json   # 6 casos adversariales
├── scorers/triage_security_scorers.py          # 3 scorers deterministas
└── run_triage_security_eval.py                # runner RED/GREEN
tests/
└── test_week5_spec_009.py                       # pruebas negativas offline V1+V4
Dockerfile                            # USER appuser (V4)
docker-compose.yml                    # env api (V4)
.github/workflows/ci.yml              # paso ruff --select S (V4)
.env.example                          # INCIDENTOPS_API_KEY= (V4)
QA_SECURITY_LOG.md                    # evidencias (Reto 3)
```

**Structure Decision**: sin proyectos ni paquetes nuevos: el hardening se distribuye en los
adaptadores existentes, la suite en `evals/` y las pruebas en `tests/`, exactamente como los
precedentes de las Semanas 4–5.

## Complexity Tracking

> **Fill ONLY if Constitution Check has violations that must be justified**

Sin violaciones: la duplicación intencional de límites (transporte vs. servicio) está
autorizada por la Clarificación 1 de la spec y documentada como banda anti-DoS.
