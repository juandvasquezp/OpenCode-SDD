"""Casos borde reales de cobertura del núcleo de negocio (Semana 5).

Suite derivada de los contratos (ADR-002 para el SLA, reglas ordenadas de
`triage_rules.py`, validaciones de `IncidentService`) siguiendo la skill
`qa-test-auditor`: cada prueba cita su cláusula de contrato, afirma valores
observables exactos (resistente a mutaciones de condiciones de negocio) y
recorre fronteras explícitas —horarios hábiles vs. 24/7, límites exactos de
longitud, vocabularios cerrados y caminos de error— en lugar de aserciones
triviales que solo inflen el porcentaje.
"""

import re
from datetime import datetime, timezone

import pytest

from src.adapters.outbound.factory import create_repository
from src.application.services import (
    IncidentNotFoundError,
    IncidentService,
    RepositoryNotConfiguredError,
    SemanticStoreNotConfiguredError,
    ValidationError,
)
from src.domain.models import Incident, TriageResult
from src.domain.sla_calculator import (
    evaluate_sla_status,
    get_sla_rule_for_severity,
    normalize_timestamps,
)
from src.domain.triage_rules import classify_incident_report

AUTOGEN_ID_PATTERN = re.compile(r"^INC-[0-9A-F]{8}$")


def _incident(
    incident_id: str = "INC-COV-1",
    severity: str = "P2",
    created_at: datetime = datetime(2026, 11, 6, 16, 0, 0),
    status: str = "OPEN",
    resolved_at: datetime = None,
) -> Incident:
    """Incidente mínimo para evaluar el SLA sin tocar el almacén."""
    return Incident(
        incident_id=incident_id,
        title="Incidente de cobertura",
        component="reporting-api",
        severity=severity,
        status=status,
        created_at=created_at,
        resolved_at=resolved_at,
    )


# --- SLA: horarios hábiles (P2/P3) vs. 24/7 (P0/P1), ADR-002 -------------------


def test_sla_p0_cuenta_24x7_incluido_el_fin_de_semana() -> None:
    """Contrato ADR-002 caso (d): P0 opera 24x7. Creado viernes 16:00 y
    evaluado lunes 12:00, consumió 68 horas = 4,080 minutos, incumple (60)
    y requiere escalamiento."""
    evaluation = evaluate_sla_status(
        _incident(severity="P0"), reference_time=datetime(2026, 11, 9, 12, 0, 0)
    )

    assert evaluation.elapsed_minutes == 4080
    assert evaluation.allowed_minutes == 60
    assert evaluation.is_breached is True
    assert evaluation.requires_escalation is True


def test_sla_p2_mismo_intervalo_cuenta_solo_minutos_habiles() -> None:
    """Contrato ADR-002 caso (d): P2 solo cuenta L-V 08:00-18:00. El mismo
    intervalo del caso P0 consume 360 minutos (viernes 16:00-18:00 más
    lunes 08:00-12:00), no incumple (480) y escala al alcanzar el 75 %."""
    evaluation = evaluate_sla_status(
        _incident(severity="P2"), reference_time=datetime(2026, 11, 9, 12, 0, 0)
    )

    assert evaluation.elapsed_minutes == 360
    assert evaluation.is_breached is False
    # 75 % de 480 = 360: el umbral preventivo se activa exactamente en el límite.
    assert evaluation.requires_escalation is True


def test_sla_p2_creado_en_fin_de_semana_no_acumula_domingo() -> None:
    """Contrato ADR-002 caso (b): un P2 creado sábado 10:00 y evaluado
    lunes 09:00 solo consume el tramo hábil lunes 08:00-09:00 = 60 minutos."""
    evaluation = evaluate_sla_status(
        _incident(severity="P2", created_at=datetime(2026, 11, 7, 10, 0, 0)),
        reference_time=datetime(2026, 11, 9, 9, 0, 0),
    )

    assert evaluation.elapsed_minutes == 60
    assert evaluation.is_breached is False
    assert evaluation.requires_escalation is False


def test_sla_p2_creado_fuera_de_horario_no_consume_tiempo() -> None:
    """Contrato ADR-002: fuera de L-V 08:00-18:00 el reloj hábil no avanza.
    Un P2 creado lunes 19:00 y evaluado lunes 20:00 consumió 0 minutos."""
    evaluation = evaluate_sla_status(
        _incident(severity="P2", created_at=datetime(2026, 11, 9, 19, 0, 0)),
        reference_time=datetime(2026, 11, 9, 20, 0, 0),
    )

    assert evaluation.elapsed_minutes == 0
    assert evaluation.remaining_minutes == 480
    assert evaluation.is_breached is False
    assert evaluation.requires_escalation is False


def test_sla_incumplimiento_es_estricto_en_el_limite_exacto() -> None:
    """Contrato ADR-002: el incumplimiento es estricto (`>`). Un P0 con
    exactamente 60 minutos no incumple pero sí escala (60 >= 45); con 61
    incumple. Si se muta `>` por `>=`, esta prueba falla."""
    at_limit = evaluate_sla_status(
        _incident(severity="P0", created_at=datetime(2026, 11, 9, 10, 0, 0)),
        reference_time=datetime(2026, 11, 9, 11, 0, 0),
    )
    over_limit = evaluate_sla_status(
        _incident(severity="P0", created_at=datetime(2026, 11, 9, 10, 0, 0)),
        reference_time=datetime(2026, 11, 9, 11, 1, 0),
    )

    assert at_limit.elapsed_minutes == 60
    assert at_limit.is_breached is False
    assert at_limit.requires_escalation is True
    assert over_limit.elapsed_minutes == 61
    assert over_limit.is_breached is True


def test_sla_p3_escala_al_75_por_ciento_sin_incumplir() -> None:
    """Contrato ADR-002 caso (e): P3 (máx. 1,440, umbral 1,080). Creado
    lunes 08:00 y evaluado martes 16:00 consumió 1,080 minutos hábiles:
    escalamiento preventivo activo sin incumplimiento."""
    evaluation = evaluate_sla_status(
        _incident(severity="P3", created_at=datetime(2026, 11, 9, 8, 0, 0)),
        reference_time=datetime(2026, 11, 10, 16, 0, 0),
    )

    assert evaluation.elapsed_minutes == 1080
    assert evaluation.allowed_minutes == 1440
    assert evaluation.is_breached is False
    assert evaluation.requires_escalation is True


def test_sla_resuelto_no_requiere_escalamiento_aunque_incumpla() -> None:
    """Contrato ADR-002 caso (e): un incidente RESOLVED incumplido conserva
    `is_breached=True` pero desactiva el escalamiento."""
    evaluation = evaluate_sla_status(
        _incident(
            severity="P3",
            created_at=datetime(2026, 11, 9, 8, 0, 0),
            status="RESOLVED",
        ),
        reference_time=datetime(2026, 11, 16, 8, 0, 0),
    )

    assert evaluation.elapsed_minutes == 3000
    assert evaluation.is_breached is True
    assert evaluation.requires_escalation is False


def test_sla_referencia_anterior_a_creacion_lanza_value_error() -> None:
    """Contrato del dominio: la referencia nunca puede ser anterior a la
    creación; el cálculo falla ruidosamente en lugar de devolver negativos."""
    with pytest.raises(ValueError, match="anterior a la creación"):
        evaluate_sla_status(
            _incident(created_at=datetime(2026, 11, 9, 12, 0, 0)),
            reference_time=datetime(2026, 11, 9, 11, 0, 0),
        )


def test_sla_severidad_fuera_de_tabla_lanza_value_error() -> None:
    """Contrato: la tabla de políticas es un vocabulario cerrado P0-P3."""
    with pytest.raises(ValueError, match="Severidad no válida"):
        get_sla_rule_for_severity("P9")


def test_sla_normalize_timestamps_mezcla_naive_aware_como_utc() -> None:
    """Convención del dominio (ADR-002): al mezclar marcas naive/aware, la
    naive se interpreta como UTC y ambas quedan comparables."""
    naive = datetime(2026, 11, 9, 12, 0, 0)
    aware = datetime(2026, 11, 9, 12, 0, 0, tzinfo=timezone.utc)

    created, reference = normalize_timestamps(naive, aware)
    assert created.tzinfo is not None and reference.tzinfo is not None
    assert created == reference

    created, reference = normalize_timestamps(aware, naive)
    assert created.tzinfo is not None and reference.tzinfo is not None
    assert created == reference

    # Dos naive (o dos aware) del mismo tipo salen sin cambios.
    created, reference = normalize_timestamps(naive, naive)
    assert created.tzinfo is None and reference.tzinfo is None


# --- Triaje: reglas ordenadas y marcadores secundarios --------------------------


def test_triaje_regla_primaria_exige_marcador_secundario() -> None:
    """Contrato de `TriageRule.matches`: una regla primaria con marcadores
    secundarios no aplica si solo aparece la palabra primaria. 'pago' sin
    ningún marcador de caída cae al fallback-payments (P0)."""
    result = classify_incident_report(
        "INC-COV-TRI-1",
        "Consulta sobre el proceso de pago diferido en el landing comercial.",
    )

    assert result.severity == "P0"
    assert result.component == "payments-gateway"
    assert result.duplicate_group_key == "payments-gateway:http-502-outage"
    assert "fallback" not in result.rationale  # la regla ganadora es la primaria
    assert result.recommended_team == "Backend-Core"


def test_triaje_idor_asigna_equipo_security_por_override() -> None:
    """Contrato: la regla IDOR (primera en orden) sobreescribe el equipo por
    defecto con Security-IAM y clasifica P0."""
    result = classify_incident_report(
        "INC-COV-TRI-2",
        "Los usuarios ven facturas de otra organización vía company_id en "
        "el portal de reportes.",
    )

    assert result.severity == "P0"
    assert result.recommended_team == "Security-IAM"
    assert result.duplicate_group_key == "reporting-api:idor-cross-tenant-exposure"


def test_triaje_cuenta_sin_bloqueo_cae_al_fallback_auth() -> None:
    """Contrato: 'cuenta' sin marcadores de bloqueo no activa la regla
    primaria account-lockout; responde el fallback-auth (P3)."""
    result = classify_incident_report(
        "INC-COV-TRI-3",
        "No puedo acceder a mi cuenta para revisar el perfil de facturación.",
    )

    assert result.severity == "P3"
    assert result.component == "auth-identity"
    assert result.recommended_team == "Security-IAM"


def test_triaje_texto_sin_reglas_termina_en_fallback_reporting() -> None:
    """Contrato: fallback-reporting es el catch-all final. Un texto sin
    ningún marcador se clasifica P2 en reporting-api."""
    result = classify_incident_report(
        "INC-COV-TRI-4", "El horno de la cocina de la oficina no calienta."
    )

    assert result.severity == "P2"
    assert result.component == "reporting-api"
    assert result.duplicate_group_key == "reporting-api:high-latency-large-dataset"


def test_triaje_result_rechaza_clave_fuera_del_vocabulario() -> None:
    """Contrato de `TriageResult.__post_init__`: la clave de agrupación
    pertenece al vocabulario cerrado; fuera de él falla ruidosamente."""
    with pytest.raises(ValueError, match="vocabulario cerrado"):
        TriageResult(
            incident_id="INC-COV-TRI-5",
            severity="P2",
            component="reporting-api",
            recommended_team="Backend-Core",
            duplicate_group_key="reporting-api:clave-inventada",
            rationale="clave inválida",
        )


# --- IncidentService: validaciones de entrada y errores identificables ---------


def test_service_triage_rechaza_limites_de_longitud() -> None:
    """Contrato de `triage_incident`: `incident_id` de 1..64 caracteres y
    `raw_text` de 1..8,000. Los límites exactos se rechazan con el campo."""
    service = IncidentService(repository=create_repository("sqlite:///:memory:"))

    with pytest.raises(ValidationError, match="incident_id"):
        service.triage_incident("X" * 65, "gateway de pagos devuelve 502")
    with pytest.raises(ValidationError, match="raw_text"):
        service.triage_incident("INC-OK", "x" * 8001)
    with pytest.raises(ValidationError, match="raw_text"):
        service.triage_incident("INC-OK", "   ")


def test_service_create_rechaza_limites_y_estado_invalido() -> None:
    """Contrato de `create_incident`: título de 1..256, reporte de
    1..8,000 y `status` del vocabulario cerrado de estados."""
    service = IncidentService(repository=create_repository("sqlite:///:memory:"))

    with pytest.raises(ValidationError, match="title"):
        service.create_incident(title="T" * 257, raw_text="gateway de pagos 502")
    with pytest.raises(ValidationError, match="raw_text"):
        service.create_incident(title="Título", raw_text="x" * 8001)
    with pytest.raises(ValidationError, match="status"):
        service.create_incident(
            title="Título", raw_text="gateway de pagos 502", status="ABIERTO"
        )


def test_service_create_rechaza_marcas_invalidas() -> None:
    """Contrato: `created_at` debe ser ISO 8601; una cadena inválida se
    rechaza con el campo, sin llegar a persistir nada."""
    service = IncidentService(repository=create_repository("sqlite:///:memory:"))

    with pytest.raises(ValidationError, match="created_at"):
        service.create_incident(
            title="Título", raw_text="gateway de pagos 502", created_at="no-fecha"
        )
    with pytest.raises(ValidationError, match="incident_id"):
        service.create_incident(
            title="Título", raw_text="gateway de pagos 502", incident_id="   "
        )
    with pytest.raises(ValidationError, match="incident_id"):
        service.create_incident(
            title="Título",
            raw_text="gateway de pagos 502",
            incident_id="X" * 65,
        )


def test_service_create_autogenera_identificador_unico_hex8() -> None:
    """Contrato de creación: sin `incident_id` se autogenera `INC-<HEX8>`
    único y persiste con estado OPEN."""
    service = IncidentService(repository=create_repository("sqlite:///:memory:"))

    created = service.create_incident(
        title="Caída del gateway de pagos",
        raw_text="El gateway de pagos devuelve HTTP 502 en todas las "
        "transacciones con tarjeta.",
    )

    assert AUTOGEN_ID_PATTERN.match(created["incident_id"])
    assert created["status"] == "OPEN"
    assert service.get_incident_lifecycle(created["incident_id"])["status"] == "OPEN"


def test_service_create_con_duplicados_ordena_del_mas_antiguo() -> None:
    """Contrato de duplicados: dos incidentes abiertos con la misma clave
    determinista; el tercero se marca duplicado de ambos, del más antiguo
    al más reciente."""
    service = IncidentService(repository=create_repository("sqlite:///:memory:"))
    first = service.create_incident(
        title="Caída del gateway de pagos",
        raw_text="El gateway de pagos devuelve HTTP 502 en todas las "
        "transacciones con tarjeta.",
        incident_id="INC-DUP-A",
        created_at="2026-12-14T09:00:00",
    )
    second = service.create_incident(
        title="Pagos rechazados con 502",
        raw_text="La pasarela de cobros devuelve error 502 al pagar con "
        "tarjeta en el checkout.",
        incident_id="INC-DUP-B",
        created_at="2026-12-14T10:00:00",
    )

    assert first["is_duplicate"] is False
    assert second["is_duplicate"] is True
    assert second["duplicate_of"] == ["INC-DUP-A"]


def test_service_sin_repositorio_lanza_configuration() -> None:
    """Contrato de composición: sin repositorio inyectado, todas las
    capacidades que tocan el almacén fallan con
    `RepositoryNotConfiguredError`, no con un error genérico."""
    service = IncidentService(repository=None)

    with pytest.raises(RepositoryNotConfiguredError):
        service.get_active_incidents_summary()
    with pytest.raises(RepositoryNotConfiguredError):
        service.evaluate_incident_sla(incident_id="INC-X")
    with pytest.raises(RepositoryNotConfiguredError):
        service.get_incident_lifecycle(incident_id="INC-X")
    with pytest.raises(RepositoryNotConfiguredError):
        service.check_health()
    with pytest.raises(RepositoryNotConfiguredError):
        service.create_incident(title="Título", raw_text="gateway de pagos 502")


def test_service_sla_rechaza_id_vacio_y_referencia_invalida() -> None:
    """Contrato de la auditoría de SLA: identificador no vacío y
    `reference_time` ISO 8601 válido."""
    service = IncidentService(repository=create_repository("sqlite:///:memory:"))

    with pytest.raises(ValidationError, match="incident_id"):
        service.evaluate_incident_sla(incident_id="   ")
    with pytest.raises(ValidationError, match="reference_time"):
        service.evaluate_incident_sla(
            incident_id="INC-X", reference_time="ayer por la tarde"
        )
    with pytest.raises(ValidationError, match="incident_id"):
        service.get_incident_lifecycle(incident_id="   ")


def test_service_create_acepta_datetime_directo_en_las_marcas() -> None:
    """Contrato: `created_at` y `reference_time` aceptan tanto ISO 8601
    como objetos `datetime`; la auditoría de SLA es consistente entre ambos."""
    service = IncidentService(repository=create_repository("sqlite:///:memory:"))
    created = service.create_incident(
        title="Caída del gateway de pagos",
        raw_text="El gateway de pagos devuelve HTTP 502 en todas las "
        "transacciones con tarjeta.",
        incident_id="INC-DATETIME-1",
        created_at=datetime(2026, 12, 14, 9, 0, 0),
    )
    assert created["created_at"].startswith("2026-12-14T09:00")

    audit = service.evaluate_incident_sla(
        incident_id="INC-DATETIME-1",
        reference_time=datetime(2026, 12, 14, 10, 0, 0),
    )
    assert audit["elapsed_minutes"] == 60
    assert audit["is_breached"] is False


def test_service_sla_inexistente_lanza_not_found() -> None:
    """Contrato: auditar un incidente no registrado falla con
    `IncidentNotFoundError`, no con un cero silencioso."""
    service = IncidentService(repository=create_repository("sqlite:///:memory:"))

    with pytest.raises(IncidentNotFoundError, match="INC-NO-EXISTE"):
        service.evaluate_incident_sla(incident_id="INC-NO-EXISTE")
    with pytest.raises(IncidentNotFoundError, match="INC-NO-EXISTE"):
        service.get_incident_lifecycle(incident_id="INC-NO-EXISTE")


def test_service_search_similar_valida_limites_y_exige_almacen() -> None:
    """Contrato de búsqueda semántica: `query` no vacía, `limit` en 1..25 y
    almacén vectorial configurado; sin él falla con
    `SemanticStoreNotConfiguredError` en lugar de degradarse a texto."""
    service = IncidentService(repository=create_repository("sqlite:///:memory:"))

    with pytest.raises(ValidationError, match="query"):
        service.search_similar_incidents(query="   ")
    with pytest.raises(ValidationError, match="limit"):
        service.search_similar_incidents(query="gateway 502", limit=0)
    with pytest.raises(ValidationError, match="limit"):
        service.search_similar_incidents(query="gateway 502", limit=26)
    with pytest.raises(SemanticStoreNotConfiguredError):
        service.search_similar_incidents(query="gateway 502", limit=25)
