from dataclasses import asdict, dataclass, replace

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
    sync_hours: tuple[int, int, int] | None = None  # opening, closing, overnight (Caracas)
    badge: str | None = None
    setup_usd: int = 0
    seat_price_usd: int | None = None


PULSO_MODULES = frozenset({"pulso", "ventas", "finanzas", "facturacion", "almacen"})
BRUJULA_MODULES = PULSO_MODULES | {"inventario", "clientes", "agente"}

PLANS = {
    PlanTier.PULSO: Plan(
        id=PlanTier.PULSO, name="Pulso", setup_usd=350, monthly_usd=105, annual_usd=1050,
        sync_minutes=1440, user_limit=3, warehouse_limit=1, legal_entity_limit=1,
        features=("Pulso Ejecutivo", "Ventas Top 10", "Cartera vencida (+30 días)",
                  "Días promedio hasta liquidar una factura"), modules=PULSO_MODULES,
    ),
    PlanTier.BRUJULA: Plan(
        id=PlanTier.BRUJULA, name="Brújula", setup_usd=650, monthly_usd=210, annual_usd=2100,
        sync_minutes=240, user_limit=10, warehouse_limit=None, legal_entity_limit=2,
        features=(
            "Todo lo incluido en Pulso",
            "Agente IA · 100 consultas al mes por empresa",
            "Inventario y Rotación (capital inmovilizado >60d y sugerencias de reposición)",
            "Proyección de caja a 30 días",
            "Capital de trabajo: días entre abonos, cobro ponderado por monto y días de pago a proveedores",
            "Inteligencia comercial de clientes",
            "Resumen semanal por correo y alertas operativas",
            "Roles granulares (owner_admin, area_manager y sales_rep)",
        ), modules=BRUJULA_MODULES, badge="Más Popular",
    ),
    PlanTier.ESTRATEGA: Plan(
        id=PlanTier.ESTRATEGA, name="Estratega", setup_usd=1250, seat_price_usd=55, monthly_usd=440, annual_usd=4400,
        sync_minutes=30, user_limit=8, warehouse_limit=None, legal_entity_limit=5,
        features=("Todo lo incluido en Brújula",
                  "Planificador de Caja a 30, 60 y 90 días por razón social, con escenarios de atraso",
                  "Agente IA · 200 consultas mensuales por usuario habilitado, compartidas por la empresa",
                  "Resumen diario con IA y alertas por anomalías", "Soporte VIP"),
        modules=BRUJULA_MODULES,
    ),
}


CONNECTED_PRICES = {
    PlanTier.PULSO: (69, 150),
    PlanTier.BRUJULA: (139, 250),
    PlanTier.ESTRATEGA: (249, 350),
}
CONNECTED_PLANS = {
    tier: replace(PLANS[tier], monthly_usd=monthly, annual_usd=monthly * 10, setup_usd=setup,
                  sync_hours=(7, 19, 3) if tier == PlanTier.ESTRATEGA else None,
                  seat_price_usd=None, modules=PLANS[tier].modules - {"almacen", "facturacion"})
    for tier, (monthly, setup) in CONNECTED_PRICES.items()
}


def commercial_plan(tier: PlanTier, product_type: str, paid_seats: int = 8) -> Plan:
    plan = (CONNECTED_PLANS if product_type == "connected" else PLANS)[tier]
    if tier != PlanTier.ESTRATEGA:
        return plan
    seats = max(8, paid_seats)
    if plan.seat_price_usd is None:
        return replace(plan, user_limit=seats)
    monthly = seats * plan.seat_price_usd
    return replace(plan, user_limit=seats, monthly_usd=monthly, annual_usd=monthly * 10,
                   setup_usd=plan.setup_usd + max(0, seats - 10) * 50)


ADDON_PRICES = {"extra_users": 8, "extra_entities": 25, "financing": 45, "dual_channels": 30, "ai_packages": 20}


def tenant_plan(tenant) -> Plan:
    plan = commercial_plan(tenant.plan_tier, tenant.product_type, tenant.paid_seats)
    return replace(plan, user_limit=plan.user_limit + tenant.extra_users,
                   legal_entity_limit=plan.legal_entity_limit + tenant.extra_entities,
                   warehouse_limit=2 if plan.id == PlanTier.PULSO and tenant.has_dual_sales_channels else plan.warehouse_limit)


def subscription_options(tenant):
    quantities = {"extra_users": tenant.extra_users, "extra_entities": tenant.extra_entities}
    if tenant.plan_tier == PlanTier.ESTRATEGA:
        quantities["ai_packages"] = tenant.ai_packages
    if tenant.plan_tier == PlanTier.PULSO and tenant.permits_financing:
        quantities["financing"] = 1
    if tenant.has_dual_sales_channels and tenant.plan_tier != PlanTier.ESTRATEGA:
        quantities["dual_channels"] = 1
    return [{"id": key, "quantity": count,
             "monthly_usd": 0 if key == "dual_channels" and tenant.legacy_channels else count * ADDON_PRICES[key]}
            for key, count in quantities.items() if count]


def plan_catalog(product_type: str = "erp", paid_seats: int = 8):
    plans = []
    for tier in PLANS:
        data = asdict(commercial_plan(tier, product_type, paid_seats))
        data["product_type"] = product_type
        del data["modules"]
        plans.append(data)
    return {"currency": "USD", "product_type": product_type, "plans": plans}


ERP_SETUP_TIERS = tuple(
    {"id": product, "label": label, "examples": example, "range_usd": None,
     "prices_usd": {tier: plan.setup_usd for tier, plan in catalog.items()}}
    for product, label, example, catalog in (
        ("erp", "KÓRTEX ERP", "Sistema propio", PLANS),
        ("connected", "KÓRTEX Conectado", "Odoo 17", CONNECTED_PLANS),
    )
)
