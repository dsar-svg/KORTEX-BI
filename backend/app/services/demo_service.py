from datetime import date, timedelta
from decimal import Decimal
from random import Random
from secrets import token_urlsafe

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.adapters.base import Finance, Invoice, InvoiceLine, Product, Snapshot
from app.core.access import business_today
from app.core.plans import PLANS
from app.core.sales_channels import SalesChannel
from app.core.security import passwords
from app.models import PlanTier, Role, Tenant, User, WarehouseStock
from app.models.accounts import DEMO_TENANT_ID
from app.services.sync_service import persist_snapshots, sync_lock_key, sync_time

DEMO_COMPANIES = {
    1: ("Suministros Horizonte C.A.", ("Caracas Centro", "Guarenas")),
    2: ("Distribuciones Horizonte C.A.", ("Valencia", "Maracay")),
    3: ("Soluciones Técnicas Horizonte C.A.", ("Barquisimeto", "Acarigua")),
    4: ("Comercial Oriente C.A.", ("Puerto La Cruz", "Maturín")),
    5: ("Horizonte Occidente C.A.", ("Maracaibo", "Cabimas")),
}
CATALOG = (
    ("Herramientas", "Taladro industrial", 65), ("Herramientas", "Juego de brocas", 18),
    ("Construcción", "Cemento gris", 9), ("Construcción", "Mortero listo", 15),
    ("Electricidad", "Cable THW", 42), ("Electricidad", "Interruptor bipolar", 16),
    ("Plomería", "Tubería PVC", 7), ("Plomería", "Válvula de paso", 14),
    ("Pinturas", "Pintura exterior", 24), ("Pinturas", "Esmalte industrial", 19),
    ("Seguridad industrial", "Casco de seguridad", 12), ("Seguridad industrial", "Guantes anticorte", 8),
)


def build_snapshot(company_id: int, warehouses: list[str], today: date) -> Snapshot:
    random = Random(company_id)
    available_warehouses = DEMO_COMPANIES[company_id][1]
    products = []
    for index, (category, name, price) in enumerate(CATALOG, 1):
        for variant in range(1, 4):
            sku = f"H{company_id}-{index:02}-{variant}"
            sale_price = Decimal(price) * (1 + Decimal(variant - 1) / 5)
            cost = (sale_price * random.randrange(58, 78) / 100).quantize(Decimal(".01"))
            stock = {warehouse: Decimal(0 if index % 6 == 0 else random.randint(8, 100))
                     for warehouse in available_warehouses}
            selected_stock = {warehouse: stock[warehouse] for warehouse in warehouses}
            products.append(Product(sku, sku, f"{name} · Modelo {variant}", category, cost, sale_price, selected_stock))

    invoices = []
    settlements = {}
    receipts = {}
    for index in range(96):
        issued = today - timedelta(days=index * 119 // 95)
        due = issued + timedelta(days=(15, 30, 45)[index % 3])
        pool = products[:-6] if (today - issued).days < 65 else products
        lines = []
        for product in random.sample(pool, random.randint(2, 4)):
            quantity = Decimal(random.randint(3, 33))
            lines.append(InvoiceLine(
                product.external_id, quantity, product.sale_price, product.cost_price,
                product.sale_price * quantity, (product.sale_price - product.cost_price) * quantity,
            ))
        external_id = f"demo-{index + 1}"
        total = sum(line.subtotal for line in lines)
        balance = total * (Decimal(".6") if index % 4 == 0 else Decimal("1")) if index % 3 else Decimal(0)
        warehouse = available_warehouses[(index // 2) % len(available_warehouses)]
        if warehouse not in warehouses:
            continue
        if not balance:
            settlements[external_id] = min(today, issued + timedelta(days=12 + index % 22))
            last_payment = settlements[external_id]
            if index % 2 and last_payment > issued + timedelta(days=4):
                first_payment = issued + timedelta(days=4)
                receipts[external_id] = {first_payment: total * Decimal(".4"), last_payment: total * Decimal(".6")}
            else:
                receipts[external_id] = {last_payment: total}
        elif balance < total:
            receipts[external_id] = {issued: total - balance}
        customer = 14 + index % 3 if (today - issued).days > 65 and index % 4 == 0 else 1 + index % 13
        invoices.append(Invoice(
            external_id, f"DEM-{company_id}-{index + 1:04}", f"Cliente Demo {company_id}-{customer:02}",
            ("Sofía Ríos", "Daniel Campos")[index % 2], warehouse, issued, due,
            total, balance, lines, (SalesChannel.WHOLESALE if index % 3 else SalesChannel.RETAIL),
        ))
    finance = Finance(
        Decimal(20750 + company_id * 3200),
        {today + timedelta(days=day): Decimal(random.randint(2300, 7800)) for day in (4, 9, 16, 24)},
        settlements,
        receipts,
        {f"demo-payable-{day}": (today - timedelta(days=day), today - timedelta(days=max(0, day - 14 - day % 12)))
         for day in range(2, 121, 3)},
    )
    return Snapshot(products, invoices, "USD", finance)


async def demo_scope(db: AsyncSession) -> dict[int, list[str]]:
    rows = await db.execute(select(WarehouseStock.erp_company_id, WarehouseStock.warehouse_name).where(
        WarehouseStock.tenant_id == DEMO_TENANT_ID,
    ).distinct().order_by(WarehouseStock.erp_company_id, WarehouseStock.warehouse_name))
    scope = {}
    for company, warehouse in rows:
        scope.setdefault(company, []).append(warehouse)
    return scope


def validate_demo_scope(scope: dict[int, list[str]], plan: PlanTier):
    limits = PLANS[plan]
    if not scope or len(scope) > limits.legal_entity_limit:
        raise HTTPException(422, f"Selecciona entre 1 y {limits.legal_entity_limit} razones sociales para este plan.")
    if limits.warehouse_limit is not None and sum(map(len, scope.values())) > limits.warehouse_limit:
        raise HTTPException(422, f"Este plan admite hasta {limits.warehouse_limit} almacén.")
    for company, warehouses in scope.items():
        if (company not in DEMO_COMPANIES or not warehouses or len(set(warehouses)) != len(warehouses)
                or not set(warehouses) <= set(DEMO_COMPANIES[company][1])):
            raise HTTPException(422, "Selecciona al menos un almacén válido por razón social.")


async def publish_demo_data(db: AsyncSession, tenant: Tenant, scope: dict[int, list[str]]):
    tenant.erp_companies = [{"id": company, "name": DEMO_COMPANIES[company][0]} for company in sorted(scope)]
    today = business_today()
    snapshots = [(company, build_snapshot(company, sorted(warehouses), today)) for company, warehouses in sorted(scope.items())]
    await persist_snapshots(db, tenant, snapshots)
    tenant.demo_data_updated_at = sync_time()


async def provision_demo(db: AsyncSession) -> Tenant:
    await db.execute(select(func.pg_advisory_xact_lock(sync_lock_key(DEMO_TENANT_ID))))
    tenant = await db.get(Tenant, DEMO_TENANT_ID)
    if tenant is not None:
        return tenant
    tenant = Tenant(id=DEMO_TENANT_ID, company_name="Grupo Horizonte · Demo KÓRTEX",
                    plan_tier=PlanTier.BRUJULA, base_currency="USD", is_active=False, has_dual_sales_channels=True)
    db.add(tenant)
    await db.flush()
    db.add(User(tenant_id=tenant.id, email="direccion@demo.kortex.invalid", full_name="Dirección Demo",
                role=Role.OWNER_ADMIN, hashed_password=await run_in_threadpool(passwords.hash, token_urlsafe(32)),
                must_change_password=True, can_view_margins=True))
    await publish_demo_data(db, tenant, {1: list(DEMO_COMPANIES[1][1]), 2: list(DEMO_COMPANIES[2][1])})
    return tenant
