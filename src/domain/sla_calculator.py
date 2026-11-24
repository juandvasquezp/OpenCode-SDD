"""Motor determinista de cálculo y evaluación de SLA para IncidentOps."""

from datetime import datetime, time, timedelta, timezone
from typing import Dict, List, Tuple

from src.domain.models import Incident, SLAEvaluation, SLARule, SeverityLevel

BUSINESS_DAY_START = time(8, 0)
BUSINESS_DAY_END = time(18, 0)

SLA_POLICY_TABLE: Dict[SeverityLevel, SLARule] = {
    "P0": SLARule(severity="P0", max_resolution_minutes=60, operates_24x7=True),
    "P1": SLARule(severity="P1", max_resolution_minutes=240, operates_24x7=True),
    "P2": SLARule(severity="P2", max_resolution_minutes=480, operates_24x7=False),
    "P3": SLARule(severity="P3", max_resolution_minutes=1440, operates_24x7=False),
}


def get_sla_rule_for_severity(severity: SeverityLevel) -> SLARule:
    """Obtiene la regla de SLA aplicable a una severidad validada contra la tabla."""
    if severity not in SLA_POLICY_TABLE:
        raise ValueError(f"Severidad no válida: {severity}")
    return SLA_POLICY_TABLE[severity]


def normalize_timestamps(
    created_at: datetime, reference_time: datetime
) -> Tuple[datetime, datetime]:
    """Normaliza un par de marcas temporales naive/aware de forma consistente.

    Si exactamente una de las dos marcas lleva zona horaria (aware), la marca
    ingenua (naive) se interpreta como UTC. Si ambas comparten el mismo tipo,
    se devuelven sin cambios. Es la convención única de comparación temporal
    del dominio: nunca se comparan marcas de tipos distintos.
    """
    created_is_aware = created_at.tzinfo is not None
    reference_is_aware = reference_time.tzinfo is not None
    if created_is_aware and not reference_is_aware:
        return created_at, reference_time.replace(tzinfo=timezone.utc)
    if reference_is_aware and not created_is_aware:
        return created_at.replace(tzinfo=timezone.utc), reference_time
    return created_at, reference_time


def _calculate_business_minutes(start_time: datetime, end_time: datetime) -> int:
    """Calcula los minutos hábiles (L-V 08:00-18:00) entre dos marcas de tiempo en O(D)."""
    total_business_seconds = 0.0
    tzinfo = start_time.tzinfo
    current_date = start_time.date()
    last_date = end_time.date()

    while current_date <= last_date:
        if current_date.weekday() < 5:
            work_start = datetime.combine(current_date, BUSINESS_DAY_START, tzinfo=tzinfo)
            work_end = datetime.combine(current_date, BUSINESS_DAY_END, tzinfo=tzinfo)
            overlap_start = max(start_time, work_start)
            overlap_end = min(end_time, work_end)
            if overlap_end > overlap_start:
                total_business_seconds += (overlap_end - overlap_start).total_seconds()
        current_date += timedelta(days=1)

    return int(total_business_seconds // 60)


def evaluate_sla_status(incident: Incident, reference_time: datetime) -> SLAEvaluation:
    """Evalúa si un incidente ha incumplido su SLA o requiere escalamiento preventivo.

    Args:
        incident: Entidad del incidente a evaluar.
        reference_time: Marca de tiempo actual o de cierre contra la cual medir.

    Returns:
        SLAEvaluation con los minutos transcurridos, restantes y banderas de estado.
    """
    rule = get_sla_rule_for_severity(incident.severity)
    end_time = incident.resolved_at or reference_time
    created_at, end_time = normalize_timestamps(incident.created_at, end_time)

    if end_time < created_at:
        raise ValueError("El tiempo de referencia no puede ser anterior a la creación.")

    if rule.operates_24x7:
        delta_seconds = (end_time - created_at).total_seconds()
        elapsed_minutes = int(delta_seconds // 60)
    else:
        elapsed_minutes = _calculate_business_minutes(created_at, end_time)

    remaining_minutes = rule.max_resolution_minutes - elapsed_minutes
    is_breached = elapsed_minutes > rule.max_resolution_minutes

    escalation_limit = int(rule.max_resolution_minutes * rule.escalation_threshold_ratio)
    requires_escalation = incident.status != "RESOLVED" and (
        elapsed_minutes >= escalation_limit or is_breached
    )

    return SLAEvaluation(
        incident_id=incident.incident_id,
        severity=incident.severity,
        elapsed_minutes=elapsed_minutes,
        allowed_minutes=rule.max_resolution_minutes,
        remaining_minutes=remaining_minutes,
        is_breached=is_breached,
        requires_escalation=requires_escalation,
    )


def _run_verification() -> None:
    """Ejecuta la verificación determinista de los 5 casos borde definidos en ADR-002."""
    # Caso (a): P2 creado viernes fuera de turno, evaluado lunes en turno
    case_a = [
        (
            Incident(
                incident_id="INC-CASE-A",
                title="Degradación de latencia en API",
                component="api-gateway",
                severity="P2",
                status="OPEN",
                created_at=datetime(2026, 11, 6, 18, 30, 0),
            ),
            datetime(2026, 11, 9, 8, 30, 0),
            30,
            False,
            False,
        )
    ]

    # Caso (b): P2 creado sábado, evaluado lunes
    case_b = [
        (
            Incident(
                incident_id="INC-CASE-B",
                title="Error intermitente en worker batch",
                component="batch-worker",
                severity="P2",
                status="OPEN",
                created_at=datetime(2026, 11, 7, 10, 0, 0),
            ),
            datetime(2026, 11, 9, 9, 0, 0),
            60,
            False,
            False,
        )
    ]

    # Caso (c): P2 que cruza múltiples fines de semana
    case_c = [
        (
            Incident(
                incident_id="INC-CASE-C",
                title="Desincronización de réplica de lectura",
                component="postgres-replica",
                severity="P2",
                status="OPEN",
                created_at=datetime(2026, 11, 6, 10, 0, 0),
            ),
            datetime(2026, 11, 16, 9, 0, 0),
            3540,
            True,
            True,
        )
    ]

    # Caso (d): Mismo intervalo para P0 (24/7) vs P2 (hábil)
    shared_created = datetime(2026, 11, 6, 16, 0, 0)
    shared_ref = datetime(2026, 11, 9, 12, 0, 0)
    case_d = [
        (
            Incident(
                incident_id="INC-CASE-D-P0",
                title="Caída total del servicio de autenticación",
                component="auth-service",
                severity="P0",
                status="OPEN",
                created_at=shared_created,
            ),
            shared_ref,
            4080,
            True,
            True,
        ),
        (
            Incident(
                incident_id="INC-CASE-D-P2",
                title="Retraso en generación de reportes",
                component="reporting-service",
                severity="P2",
                status="OPEN",
                created_at=shared_created,
            ),
            shared_ref,
            360,
            False,
            True,
        ),
    ]

    # Caso (e): P3 incumplido OPEN mantiene escalamiento; al pasar a RESOLVED se desactiva
    inc_e_created = datetime(2026, 11, 9, 8, 0, 0)
    inc_e_ref = datetime(2026, 11, 16, 8, 0, 0)
    case_e = [
        (
            Incident(
                incident_id="INC-CASE-E",
                title="Limpieza pendiente de métricas históricas",
                component="telemetry-store",
                severity="P3",
                status="OPEN",
                created_at=inc_e_created,
            ),
            inc_e_ref,
            3000,
            True,
            True,
        ),
        (
            Incident(
                incident_id="INC-CASE-E",
                title="Limpieza pendiente de métricas históricas",
                component="telemetry-store",
                severity="P3",
                status="RESOLVED",
                created_at=inc_e_created,
            ),
            inc_e_ref,
            3000,
            True,
            False,
        ),
    ]

    cases: List[Tuple[str, List[Tuple[Incident, datetime, int, bool, bool]]]] = [
        ("(a)", case_a),
        ("(b)", case_b),
        ("(c)", case_c),
        ("(d)", case_d),
        ("(e)", case_e),
    ]

    passed_cases = 0
    for case_label, checks in cases:
        case_passed = True
        for incident, ref_time, exp_elapsed, exp_breached, exp_escalation in checks:
            evaluation = evaluate_sla_status(incident, reference_time=ref_time)
            ok = (
                evaluation.elapsed_minutes == exp_elapsed
                and evaluation.is_breached is exp_breached
                and evaluation.requires_escalation is exp_escalation
            )
            if not ok:
                case_passed = False
            status_label = "PASS" if ok else "FAIL"
            print(
                f"{case_label} ID={evaluation.incident_id} "
                f"severidad={evaluation.severity} "
                f"elapsed_calculado={evaluation.elapsed_minutes} "
                f"elapsed_esperado={exp_elapsed} "
                f"is_breached={evaluation.is_breached} "
                f"requires_escalation={evaluation.requires_escalation} "
                f"-> {status_label}"
            )
        if case_passed:
            passed_cases += 1

    print(f"{passed_cases}/{len(cases)} PASS")
    if passed_cases != len(cases):
        raise AssertionError(f"Verificación fallida: {passed_cases}/{len(cases)} PASS")


if __name__ == "__main__":
    _run_verification()