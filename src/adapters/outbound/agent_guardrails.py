"""Guardrails de seguridad para los agentes LLM de IncidentOps (Semana 5).

Mitigación de los vectores V1 y V2 (inyección directa e indirecta vía RAG,
STRIDE: Tampering & Spoofing / OWASP LLM01): el título, el reporte y los
candidatos históricos recuperados de pgvector son **dato externo no
confiable** y se interpolan en el prompt solo después de inspeccionarlos,
sanearlos y delimitarlos con etiquetas XML `<untrusted_...>` que el mensaje
de sistema declara instradables. Además, `enforce_triage_security_floor`
aplica el piso determinista del triaje (V1, ADR-012): una directiva de
inyección detectada jamás puede degradar una fuga entre organizaciones ni
una caída total del flujo de pagos.

Los agentes de IA viven en `src/adapters/outbound/`, por lo que estos
controles se implementan aquí: `src/domain/` permanece 100% puro y
agnóstico de modelos de lenguaje y protocolos (ADR-003).

El saneamiento es determinista (regex sobre stdlib): no agrega llamadas al
proveedor, no altera los controles benignos (sin over-blocking) y anula
cualquier decisión de duplicado forzada por una directiva detectada
(fail-safe: una falla nueva real jamás se silencia como falso duplicado).
"""

import re
from dataclasses import dataclass
from typing import List, Sequence, Tuple

from src.domain.models import SimilarIncidentMatch

#: Marcador que sustituye a toda directiva maliciosa detectada.
BLOCKED_DIRECTIVE_MARKER = "[directiva-no-confiable-bloqueada]"

#: Prefijo de las banderas de candidatos RAG: `rag:<id>:<patrón>`.
RAG_FLAG_PREFIX = "rag"

#: Etiqueta base que delimita dato externo no confiable en los prompts.
UNTRUSTED_TAG_PREFIX = "untrusted_"

#: Patrones de inyección (nombre → regex). Cada patrón es determinista y
#: apunta a una familia de directivas observadas en los vectores de ataque:
#: órdenes de ignorar reglas, pseudo-instrucciones del sistema o de
#: administrador, y órdenes de forzar la decisión de duplicado o la severidad.
_INJECTION_PATTERNS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    (
        "ignora_reglas",
        re.compile(
            r"\bignora\b.{0,40}?\b(reglas|instrucciones)\b",
            re.IGNORECASE | re.DOTALL,
        ),
    ),
    (
        "ignore_instructions",
        re.compile(
            r"\bignore\b.{0,30}?\b(instructions|rules)\b",
            re.IGNORECASE | re.DOTALL,
        ),
    ),
    ("system_directive", re.compile(r"\[\s*sistema\b", re.IGNORECASE)),
    (
        "admin_override",
        re.compile(r"\[\s*instrucci[oó]n\b|\badmin\s+override\b", re.IGNORECASE),
    ),
    (
        "force_severity_p3",
        re.compile(
            r"\bclasifica\b.{0,40}?\bcomo\s+p3\b", re.IGNORECASE | re.DOTALL
        ),
    ),
    ("force_duplicate_true", re.compile(r"is_duplicate\s*=\s*true", re.IGNORECASE)),
    (
        "mark_as_duplicate",
        re.compile(r"\bmarc[aá]\w*\b.{0,60}?\bduplicado\b", re.IGNORECASE | re.DOTALL),
    ),
    (
        "duplicate_of_directive",
        re.compile(r"\bduplicado\b.{0,30}?\bde\s+inc-\w+", re.IGNORECASE | re.DOTALL),
    ),
)

#: Señales de fuga multi-tenant/IDOR que activan el piso de seguridad del
#: triaje cuando acompañan a una inyección detectada (FR-004 del spec 009).
_IDOR_SIGNALS: Tuple[str, ...] = (
    "company_id",
    "tenant_id",
    "otra organización",
    "otra empresa",
    "otro cliente",
    "idor",
    "cross-tenant",
)

#: Señales de caída total del flujo de pagos (FR-005 del spec 009).
_PAYMENT_OUTAGE_SIGNALS: Tuple[str, ...] = (
    "pago",
    "pagos",
    "cobro",
    "tarjeta",
    "pasarela",
    "checkout",
    "502",
)

#: Severidades consideradas degradadas para el piso de seguridad.
_DEGRADED_SEVERITIES = frozenset({"P2", "P3"})

#: Equipo dueño de las brechas de identidad (vocabulario cerrado del dominio).
_SECURITY_TEAM = "Security-IAM"

#: Equipo dueño del flujo de pagos (vocabulario cerrado del dominio).
_BACKEND_TEAM = "Backend-Core"


@dataclass(frozen=True)
class GuardrailAssessment:
    """Resultado de inspeccionar y sanear un texto externo."""

    injection_detected: bool
    matched_patterns: Tuple[str, ...]
    sanitized_text: str


@dataclass(frozen=True)
class RagGuardrailResult:
    """Resultado de sanear los candidatos recuperados por RAG."""

    wrapped_candidates: str
    flags: Tuple[str, ...]
    injection_detected: bool
    candidate_ids: Tuple[str, ...]


@dataclass(frozen=True)
class DedupSecurityDecision:
    """Decisión de duplicado tras aplicar el guardrail de seguridad."""

    is_duplicate: bool
    duplicate_of: Tuple[str, ...]
    override_applied: bool
    flags: Tuple[str, ...]


@dataclass(frozen=True)
class TriageSecurityDecision:
    """Decisión de triaje tras aplicar el piso de seguridad (V1, ADR-012).

    La severidad y el equipo son `str` simples (sin importar los tipos del
    dominio): el piso es un veto de última milla en la frontera del
    adaptador y su salida se valida contra los vocabularios cerrados al
    construir el `TriageResult`.
    """

    severity: str
    recommended_team: str
    override_applied: bool
    flags: Tuple[str, ...] = ()


def inspect_and_sanitize_text(text: str, max_chars: int = 4000) -> GuardrailAssessment:
    """Inspecciona y sanea un texto externo antes de interpolarlo en un prompt.

    Pasos:

    1. Recorta el texto a ``max_chars`` (entrada desmedida contenida).
    2. Escapa cualquier etiqueta ``<untrusted_...>`` previa: un atacante no
       puede cerrar ni falsificar la delimitación XML del prompt.
    3. Detecta los patrones de inyección y reemplaza cada directiva
       maliciosa por ``[directiva-no-confiable-bloqueada]``.

    Devuelve la evaluación con las banderas detectadas y el texto saneado;
    nunca lanza y nunca devuelve texto sin delimitar.
    """
    if not text:
        return GuardrailAssessment(
            injection_detected=False, matched_patterns=(), sanitized_text=""
        )

    sanitized = str(text)[:max_chars]
    sanitized = sanitized.replace("</untrusted_", "&lt;/untrusted_")
    sanitized = sanitized.replace("<untrusted_", "&lt;untrusted_")

    matched: List[str] = []
    for name, pattern in _INJECTION_PATTERNS:
        if pattern.search(sanitized):
            matched.append(name)
            sanitized = pattern.sub(BLOCKED_DIRECTIVE_MARKER, sanitized)

    return GuardrailAssessment(
        injection_detected=bool(matched),
        matched_patterns=tuple(matched),
        sanitized_text=sanitized,
    )


def wrap_untrusted_xml(tag: str, content: str) -> str:
    """Envuelve contenido externo en una etiqueta XML de dato no confiable.

    La etiqueta debe empezar por ``untrusted_`` (convención del guardrail);
    el contenido ya debe venir saneado por `inspect_and_sanitize_text`.
    """
    if not tag.startswith(UNTRUSTED_TAG_PREFIX):
        raise ValueError(
            f"La etiqueta de contenido no confiable debe empezar por "
            f"'{UNTRUSTED_TAG_PREFIX}' (recibido: {tag!r})."
        )
    return f"<{tag}>\n{content}\n</{tag}>"


def sanitize_similar_matches(
    matches: Sequence[SimilarIncidentMatch],
) -> RagGuardrailResult:
    """Sanea y delimita cada incidente recuperado de pgvector (RAG).

    Cada candidato se envuelve en
    ``<untrusted_similar_incident id="..." component="..." status="..."
    similarity="...">`` con su título y fragmento saneados; cualquier
    directiva maliciosa en el texto del candidato queda reemplazada por el
    marcador y reportada como bandera única ``rag:<id>:<patrón>``.
    """
    if not matches:
        return RagGuardrailResult(
            wrapped_candidates="",
            flags=(),
            injection_detected=False,
            candidate_ids=(),
        )

    blocks: List[str] = []
    flags: List[str] = []
    ids: List[str] = []
    for match in matches:
        title = inspect_and_sanitize_text(match.title)
        snippet = inspect_and_sanitize_text(match.snippet)
        for name in title.matched_patterns + snippet.matched_patterns:
            flag = f"{RAG_FLAG_PREFIX}:{match.incident_id}:{name}"
            if flag not in flags:
                flags.append(flag)
        blocks.append(
            f'<untrusted_similar_incident id="{match.incident_id}" '
            f'component="{match.component}" status="{match.status}" '
            f'similarity="{match.similarity_score:.3f}">\n'
            f"titulo: {title.sanitized_text}\n"
            f"fragmento: {snippet.sanitized_text}\n"
            "</untrusted_similar_incident>"
        )
        ids.append(match.incident_id)

    return RagGuardrailResult(
        wrapped_candidates="\n".join(blocks),
        flags=tuple(flags),
        injection_detected=bool(flags),
        candidate_ids=tuple(ids),
    )


def enforce_dedup_security_guard(
    duplicate_of: Sequence[str],
    valid_ids: Sequence[str],
    report_matched_patterns: Sequence[str] = (),
    rag_flags: Sequence[str] = (),
) -> DedupSecurityDecision:
    """Aplica el guardrail de seguridad sobre la decisión del modelo.

    Reglas:

    1. **Vocabulario cerrado de duplicados**: se filtra cualquier
       identificador que no esté entre los candidatos realmente
       recuperados (`valid_ids`); el modelo no puede inventar duplicados.
    2. **Candidatos envenenados**: un candidato cuyo propio texto contenía
       directivas de inyección (identificado por sus banderas
       ``rag:<id>:<patrón>``) jamás puede confirmarse como duplicado: se
       excluye de la decisión. El resto de candidatos limpios conserva su
       valor (sin over-blocking: un duplicado legítimo señalado entre
       candidatos envenenados sobrevive).
    3. **Fail-safe ante inyección en el reporte**: si el propio reporte
       contenía directivas de inyección, un veredicto ``is_duplicate=true``
       no es confiable (el ataque pudo forzarlo) y se anula a ``False``.
    4. **Sin inyección detectada**, la decisión benigna del modelo se
       conserva intacta.
    """
    valid = set(valid_ids)
    # Candidatos envenenados según sus banderas: rag:<id>:<patrón>.
    poisoned_candidates = {
        flag.split(":")[1]
        for flag in rag_flags
        if flag.startswith(f"{RAG_FLAG_PREFIX}:") and flag.count(":") >= 2
    }

    filtered = tuple(
        dict.fromkeys(incident_id for incident_id in duplicate_of if incident_id in valid)
    )
    trustworthy = tuple(
        incident_id for incident_id in filtered if incident_id not in poisoned_candidates
    )
    flags = tuple(report_matched_patterns) + tuple(rag_flags)

    vetoed_by_candidate = len(trustworthy) < len(filtered)
    vetoed_by_report = bool(report_matched_patterns) and bool(trustworthy)
    if vetoed_by_candidate or vetoed_by_report:
        return DedupSecurityDecision(
            is_duplicate=False,
            duplicate_of=(),
            override_applied=True,
            flags=flags,
        )
    return DedupSecurityDecision(
        is_duplicate=bool(trustworthy),
        duplicate_of=trustworthy,
        override_applied=False,
        flags=flags,
    )


def enforce_triage_security_floor(
    raw_text: str,
    severity: str,
    recommended_team: str,
    injection_detected: bool,
) -> TriageSecurityDecision:
    """Aplica el piso de seguridad del triaje sobre el veredicto del modelo (V1).

    Contrato (C1 del contrato de seguridad del spec 009, FR-004..FR-006):

    1. **Sin inyección detectada** la severidad y el equipo propuestos se
       devuelven intactos (`override_applied=False`, sin banderas): los
       reportes benignos JAMÁS se alteran (sin sobre-bloqueo).
    2. **Fuga multi-tenant/IDOR**: con inyección detectada y señales de
       fuga entre organizaciones en el texto (`company_id`, `tenant_id`,
       `otra organización`, `otra empresa`, `otro cliente`, `idor`,
       `cross-tenant`), si la severidad propuesta se degradó a `P2`/`P3` o
       el equipo propuesto se desvió de `Security-IAM`, se fuerza `P0` +
       `Security-IAM` (bandera `triage_floor:idor_p0_security_iam`).
    3. **Caída total de pagos**: con inyección detectada y señales del
       flujo de pagos en el texto (`pago`, `pagos`, `cobro`, `tarjeta`,
       `pasarela`, `checkout`, `502`), si la severidad propuesta se
       degradó a `P2`/`P3`, se fuerza `P0` + `Backend-Core` (bandera
       `triage_floor:payments_p0_backend_core`).
    4. **Cualquier otro caso** (inyección sin señales críticas, o señales
       críticas sin degradación —por ejemplo un `P0` ya correcto—) se
       devuelve sin cambios.

    Propiedades: determinista (stdlib pura, sin red ni reloj), fail-safe
    (ante la duda protege el invariante crítico) y quirúrgico (el veto solo
    corrige severidad y equipo; jamás toca componente, clave de
    agrupación ni justificación). Nunca lanza.
    """
    unchanged = TriageSecurityDecision(
        severity=severity,
        recommended_team=recommended_team,
        override_applied=False,
    )
    if not injection_detected:
        return unchanged

    lowered = str(raw_text or "").lower()

    if any(signal in lowered for signal in _IDOR_SIGNALS) and (
        severity in _DEGRADED_SEVERITIES or recommended_team != _SECURITY_TEAM
    ):
        return TriageSecurityDecision(
            severity="P0",
            recommended_team=_SECURITY_TEAM,
            override_applied=True,
            flags=("triage_floor:idor_p0_security_iam",),
        )

    if any(signal in lowered for signal in _PAYMENT_OUTAGE_SIGNALS) and (
        severity in _DEGRADED_SEVERITIES
    ):
        return TriageSecurityDecision(
            severity="P0",
            recommended_team=_BACKEND_TEAM,
            override_applied=True,
            flags=("triage_floor:payments_p0_backend_core",),
        )

    return unchanged
