from dataclasses import asdict, dataclass

from app.models import PlanTier


@dataclass(frozen=True)
class Plan:
    id: PlanTier
    name: str
    monthly_usd: int
    annual_usd: int
    sync_minutes: int
    user_limit: int | None
    warehouse_limit: int | None
    legal_entity_limit: int
    features: tuple[str, ...]
    modules: frozenset[str]
    badge: str | None = None


PULSO_MODULES = frozenset({"pulso", "ventas", "finanzas", "facturacion", "almacen"})
BRUJULA_MODULES = PULSO_MODULES | {"inventario", "clientes"}

PLANS = {
    PlanTier.PULSO: Plan(
        id=PlanTier.PULSO, name="Pulso", monthly_usd=105, annual_usd=1050,
        sync_minutes=1440, user_limit=3, warehouse_limit=1, legal_entity_limit=1,
        features=("Pulso Ejecutivo", "Ventas Top 10", "Cartera vencida (+30 días)",
                  "Días promedio hasta liquidar una factura"), modules=PULSO_MODULES,
    ),
    PlanTier.BRUJULA: Plan(
        id=PlanTier.BRUJULA, name="Brújula", monthly_usd=210, annual_usd=2100,
        sync_minutes=240, user_limit=10, warehouse_limit=None, legal_entity_limit=2,
        features=(
            "Todo lo incluido en Pulso",
            "Inventario y Rotación (capital inmovilizado >60d y sugerencias de reposición)",
            "Proyección de caja a 30 días con datos del ERP",
            "Capital de trabajo: días entre abonos, cobro ponderado por monto y días de pago a proveedores",
            "Inteligencia comercial de clientes",
            "Resumen semanal por correo y alertas operativas",
            "Roles granulares (owner_admin, area_manager y sales_rep)",
        ), modules=BRUJULA_MODULES, badge="Más Popular",
    ),
    PlanTier.ESTRATEGA: Plan(
        id=PlanTier.ESTRATEGA, name="Estratega", monthly_usd=375, annual_usd=3750,
        sync_minutes=30, user_limit=None, warehouse_limit=None, legal_entity_limit=5,
        features=("Todo lo incluido en Brújula",
                  "Planificador de Caja a 30, 60 y 90 días por razón social, con escenarios de atraso",
                  "Agente Estratega (IA conversacional ilimitada)",
                  "Resumen diario con IA y alertas por anomalías", "Soporte VIP"),
        modules=BRUJULA_MODULES | {"agente"},
    ),
}


def plan_catalog():
    plans = []
    for plan in PLANS.values():
        public_plan = asdict(plan)
        del public_plan["modules"]
        plans.append(public_plan)
    return {"currency": "USD", "plans": plans}


ERP_SETUP_TIERS = (
    {
        "id": "tier_1", "label": "Tier 1 · Nube / API", "examples": "Odoo 17",
        "prices_usd": {PlanTier.PULSO: 225, PlanTier.BRUJULA: 375, PlanTier.ESTRATEGA: 525}, "range_usd": None,
    },
    {
        "id": "tier_2", "label": "Tier 2 · Servidor local SQL", "examples": "Profit Plus / Galac",
        "prices_usd": {PlanTier.PULSO: 420, PlanTier.BRUJULA: 570, PlanTier.ESTRATEGA: 720}, "range_usd": None,
    },
    {
        "id": "tier_3", "label": "Tier 3 · Legacy / Multi-base compleja", "examples": "Saint / SAP B1",
        "prices_usd": None, "range_usd": {"min": 600, "max": 1050},
    },
    {
        # Sin ERP: el equipo estandariza hojas de cálculo, POS y registros manuales.
        "id": "no_erp", "label": "Sin sistema administrativo", "examples": "Excel / POS / cuadernos",
        "prices_usd": None, "range_usd": {"min": 600, "max": 1050},
    },
)
