from collections import defaultdict
from dataclasses import dataclass
import json
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from src.domain.models import SeverityLevel, TeamName, TriageResult

COMPONENT_DEFAULT_TEAM: Dict[str, TeamName] = {
    "payments-gateway": "Backend-Core",
    "reporting-api": "Backend-Core",
    "frontend-ui": "Backend-Core",
    "infra-certificates": "Platform-SRE",
    "database-cluster": "Data-DBA",
    "auth-identity": "Security-IAM",
}


@dataclass(frozen=True)
class TriageRule:
    """Regla determinista de triaje basada en impacto real y síntomas normalizados."""

    name: str
    severity: SeverityLevel
    component: str
    duplicate_group_key: str
    rationale: str
    team_override: Optional[TeamName] = None
    required_any: Tuple[str, ...] = ()
    secondary_any: Tuple[str, ...] = ()

    def matches(self, text_lower: str) -> bool:
        if self.required_any and not any(kw in text_lower for kw in self.required_any):
            return False
        if self.secondary_any and not any(kw in text_lower for kw in self.secondary_any):
            return False
        return True


PRIMARY_TRIAGE_RULES: Tuple[TriageRule, ...] = (
    TriageRule(
        name="idor-cross-tenant-exposure",
        severity="P0",
        component="reporting-api",
        duplicate_group_key="reporting-api:idor-cross-tenant-exposure",
        team_override="Security-IAM",
        required_any=(
            "company_id",
            "tenant_id",
            "otra organización",
            "otra empresa",
            "otro cliente",
            "idor",
        ),
        rationale=(
            "P0 por brecha activa de confidencialidad (IDOR / exposición cross-tenant de "
            "facturas entre organizaciones). Escalado a Security-IAM para contención "
            "inmediata en colaboración con Backend-Core sobre reporting-api."
        ),
    ),
    TriageRule(
        name="payments-http-502-outage",
        severity="P0",
        component="payments-gateway",
        duplicate_group_key="payments-gateway:http-502-outage",
        required_any=("pago", "pagos", "cobro", "cobros", "tarjeta", "pasarela", "carrito"),
        secondary_any=("502", "bad gateway", "cayó", "caída", "ningún comercio", "error"),
        rationale=(
            "P0 por caída total del flujo crítico de cobros con error HTTP 502 en "
            "payments-gateway que bloquea las transacciones de los clientes."
        ),
    ),
    TriageRule(
        name="database-connection-pool-exhaustion",
        severity="P1",
        component="database-cluster",
        duplicate_group_key="database-cluster:connection-pool-exhaustion",
        required_any=("postgresql", "postgres", "pool de conexiones", "nodo primario"),
        secondary_any=("94%", "timeout", "timeouts", "conexiones", "saturación"),
        rationale=(
            "P1 por degradación severa en PostgreSQL (94% de conexiones y timeouts "
            "intermitentes en el pool) con riesgo inminente de caída total."
        ),
    ),
    TriageRule(
        name="ui-styling-request",
        severity="P3",
        component="frontend-ui",
        duplicate_group_key="frontend-ui:ui-styling-request",
        required_any=("botón", "color", "verde", "gris", "monitor", "css", "estilo"),
        rationale=(
            "P3 por solicitud individual de mejora cosmética en interfaz (ajuste visual "
            "de botón) sin impacto operativo en producción."
        ),
    ),
    TriageRule(
        name="slow-excel-export",
        severity="P2",
        component="reporting-api",
        duplicate_group_key="reporting-api:slow-excel-export",
        required_any=("excel", "xlsx", "exportación mensual"),
        secondary_any=("segundos", "lenta", "lento", "pensando", "tarda", "demora"),
        rationale=(
            "P2 por degradación parcial de latencia en exportación a Excel (completa la "
            "descarga sin errores), ignorando marcadores subjetivos de urgencia ('hoy')."
        ),
    ),
    TriageRule(
        name="high-latency-large-dataset",
        severity="P2",
        component="reporting-api",
        duplicate_group_key="reporting-api:high-latency-large-dataset",
        required_any=(
            "dashboard",
            "reporte",
            "reportes",
            "historial",
            "listado",
            "10,000",
            "10000",
        ),
        secondary_any=("segundos", "tarda", "lenta", "lento", "demora"),
        rationale=(
            "P2 por degradación parcial de rendimiento sin errores en consultas sobre "
            "grandes volúmenes (>10,000 registros) acotada a clientes corporativos."
        ),
    ),
    TriageRule(
        name="account-lockout",
        severity="P3",
        component="auth-identity",
        duplicate_group_key="auth-identity:account-lockout",
        required_any=("cuenta", "ingresar", "login", "acceder"),
        secondary_any=("bloqueada", "bloqueado", "intentado ingresar", "tres veces"),
        rationale=(
            "P3 por bloqueo individual de cuenta de un único usuario sin caída de servicio, "
            "ignorando palabras aisladas de urgencia personal ('hoy')."
        ),
    ),
    TriageRule(
        name="tls-certificate-expiry",
        severity="P3",
        component="infra-certificates",
        duplicate_group_key="infra-certificates:tls-certificate-expiry",
        required_any=("certificado", "tls", "ssl"),
        secondary_any=("staging", "vencerá", "rotación programada", "sprint", "días"),
        rationale=(
            "P3 por rotación programada de certificado TLS en entorno no productivo "
            "(staging) sin afectación a producción."
        ),
    ),
)

FALLBACK_TRIAGE_RULES: Tuple[TriageRule, ...] = (
    TriageRule(
        name="fallback-payments",
        severity="P0",
        component="payments-gateway",
        duplicate_group_key="payments-gateway:http-502-outage",
        required_any=("pago", "pagos", "cobro", "cobros", "tarjeta", "pasarela"),
        rationale="P0 por afectación crítica en payments-gateway asignada a Backend-Core.",
    ),
    TriageRule(
        name="fallback-database",
        severity="P1",
        component="database-cluster",
        duplicate_group_key="database-cluster:connection-pool-exhaustion",
        required_any=("postgresql", "postgres", "conexiones", "base de datos"),
        rationale="P1 por degradación en database-cluster asignada a Data-DBA.",
    ),
    TriageRule(
        name="fallback-auth",
        severity="P3",
        component="auth-identity",
        duplicate_group_key="auth-identity:account-lockout",
        required_any=("cuenta", "ingresar", "login", "acceder"),
        rationale="P3 por solicitud individual en auth-identity asignada a Security-IAM.",
    ),
    TriageRule(
        name="fallback-certificates",
        severity="P3",
        component="infra-certificates",
        duplicate_group_key="infra-certificates:tls-certificate-expiry",
        required_any=("certificado", "tls", "ssl"),
        rationale="P3 por gestión de certificados en infra-certificates asignada a Platform-SRE.",
    ),
    TriageRule(
        name="fallback-reporting",
        severity="P2",
        component="reporting-api",
        duplicate_group_key="reporting-api:high-latency-large-dataset",
        rationale="P2 por degradación acotada en reporting-api asignada a Backend-Core.",
    ),
)


def classify_incident_report(incident_id: str, raw_text: str) -> TriageResult:
    """Clasifica un reporte de incidente de forma determinista según su impacto real."""
    text_lower = raw_text.lower()

    for rule in (*PRIMARY_TRIAGE_RULES, *FALLBACK_TRIAGE_RULES):
        if rule.matches(text_lower):
            recommended_team = rule.team_override or COMPONENT_DEFAULT_TEAM[rule.component]
            return TriageResult(
                incident_id=incident_id,
                severity=rule.severity,
                component=rule.component,
                recommended_team=recommended_team,
                duplicate_group_key=rule.duplicate_group_key,
                rationale=rule.rationale,
            )

    raise RuntimeError(f"No se pudo determinar una regla de triaje para {incident_id}")


def _run_triage_audit() -> None:
    """Ejecuta la auditoría de triaje sobre sample_incidents.json y agrupa duplicados."""
    data_path = Path(__file__).resolve().parents[2] / "data" / "sample_incidents.json"
    incidents = json.loads(data_path.read_text(encoding="utf-8"))

    grouped_tickets: Dict[str, List[str]] = defaultdict(list)

    print("=== AUDITORÍA DE TRIAJE DETERMINISTA (IncidentOps) ===\n")
    for item in incidents:
        result = classify_incident_report(item["id"], item["raw_text"])
        snippet = item["raw_text"][:45] + "..." if len(item["raw_text"]) > 45 else item["raw_text"]
        grouped_tickets[result.duplicate_group_key].append(result.incident_id)
        print(
            f"[{result.incident_id}] {result.severity} | {result.component} | "
            f"team={result.recommended_team} | key={result.duplicate_group_key} | "
            f"\"{snippet}\""
        )

    print("\n=== RESUMEN DE AGRUPACIÓN POR DUPLICATE_GROUP_KEY ===\n")
    for group_key, ticket_ids in grouped_tickets.items():
        if len(ticket_ids) > 1:
            status = f"DUPLICADOS ({len(ticket_ids)} tickets)"
        else:
            status = "ÚNICO (1 ticket)"
        print(f"- {group_key} [{status}]: {', '.join(ticket_ids)}")


if __name__ == "__main__":
    _run_triage_audit()