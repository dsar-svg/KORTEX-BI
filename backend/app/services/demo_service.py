from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from random import Random
from secrets import token_urlsafe

from fastapi import HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.adapters.base import Finance, Invoice, InvoiceLine, Product, Snapshot
from app.core.access import business_today
from app.core.plans import PLANS
from app.core.sales_channels import SalesChannel
from app.core.security import passwords
from app.models import (CashAccount, FinancedInstallment, FinancedSale, FinancedSaleLine, FinancingDepositLine,
                        FinancingProvider, PlanTier, Role, Tenant, User, WarehouseStock)
from app.models.accounts import DEMO_TENANT_ID
from app.services.documents import lock_tenant, money
from app.services.deposits import create_deposit
from app.services.exchange_rates import RateBook
from app.services.financing import create_financed_sale
from app.services.sync_service import persist_snapshots, sync_lock_key, sync_time

DEMO_COMPANIES = {
    1: ("Suministros Horizonte C.A.", ("Caracas Centro", "Guarenas")),
    2: ("Distribuciones Horizonte C.A.", ("Valencia", "Maracay")),
    3: ("Soluciones Técnicas Horizonte C.A.", ("Barquisimeto", "Acarigua")),
    4: ("Comercial Oriente C.A.", ("Puerto La Cruz", "Maturín")),
    5: ("Horizonte Occidente C.A.", ("Maracaibo", "Cabimas")),
}
CATALOG = (
    ("Laptops", "Laptop 15 pulgadas Ryzen 5", 560), ("Laptops", "Laptop 14 pulgadas Core i5", 640),
    ("Computadoras", "PC de escritorio Core i5", 480), ("Computadoras", "PC gamer Ryzen 7", 980),
    ("Monitores", "Monitor 24 pulgadas IPS", 145), ("Monitores", "Monitor curvo 27 pulgadas", 215),
    ("Impresoras", "Impresora multifuncional de tinta", 230), ("Impresoras", "Impresora láser", 165),
    ("Almacenamiento", "Disco SSD 480 GB", 45), ("Almacenamiento", "Disco externo 1 TB", 68),
    ("Accesorios", "Teclado mecánico", 38), ("Accesorios", "Mouse inalámbrico", 16),
)
# Catálogo de la muestra anterior: las ventas que ya entraron en un depósito no se borran, solo cambian de producto.
OLD_PRODUCTS = {
    "Taladro industrial": "Monitor curvo 27 pulgadas", "Juego de brocas": "Disco externo 1 TB", "Cemento gris": "Teclado mecánico",
    "Mortero listo": "Disco externo 1 TB", "Cable THW": "Impresora láser", "Interruptor bipolar": "Disco externo 1 TB",
    "Tubería PVC": "Mouse inalámbrico", "Válvula de paso": "Disco SSD 480 GB", "Pintura exterior": "Disco externo 1 TB",
    "Esmalte industrial": "Disco externo 1 TB", "Casco de seguridad": "Disco SSD 480 GB", "Guantes anticorte": "Teclado mecánico",
}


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
            # Los equipos caros se venden por pocas unidades: así ventas, cartera y caja siguen en la misma escala.
            quantity = max(Decimal(1), (random.randint(3, 33) * 20 / product.sale_price).quantize(Decimal(1)))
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


DEMO_PROVIDERS = (
    ("Cashea", Decimal(4), Decimal(40), 3, 14, [
        {"name": "Nivel 1 · Semilla", "down_payment_pct": 60, "installments": [3]},
        {"name": "Nivel 2 · Raíz", "down_payment_pct": 50, "installments": [3]},
        {"name": "Nivel 3 · Hoja", "down_payment_pct": 40, "installments": [3, 6]},
        {"name": "Nivel 4 · Tronco", "down_payment_pct": 40, "installments": [3, 6]},
        {"name": "Nivel 5 · Árbol", "down_payment_pct": 40, "installments": [3, 6, 9]},
        {"name": "Nivel 6 · Araguaney", "down_payment_pct": 40, "installments": [3, 6, 9, 12]}]),
    ("Krece", Decimal(6), Decimal(30), 4, 15, []),
)
DEMO_BUYERS = ("María González", "José Rodríguez", "Ana Pérez", "Carlos Hernández", "Luisa Martínez", "Pedro Ramírez",
               "Carmen Torres", "Andrés Díaz", "Gabriela Rojas", "Miguel Suárez", "Valentina Mendoza", "Luis Castillo")
DEMO_FINANCED_PREFIX = "DEMO-FIN-"


async def upsert_demo_providers(db: AsyncSession, tenant: Tenant) -> dict[str, FinancingProvider]:
    """Crea las financiadoras de la muestra si faltan y, solo en la empresa demo, actualiza sus niveles."""
    providers = {item.name: item for item in await db.scalars(
        select(FinancingProvider).where(FinancingProvider.tenant_id == tenant.id))}
    for name, commission, down, count, interval, levels in DEMO_PROVIDERS:
        if name not in providers:
            providers[name] = FinancingProvider(tenant_id=tenant.id, name=name, commission_pct=commission,
                                                down_payment_pct=down, installments=count, interval_days=interval,
                                                levels=levels)
            db.add(providers[name])
        elif tenant.id == DEMO_TENANT_ID and providers[name].levels != levels:
            providers[name].levels = levels
    await db.flush()
    return providers


async def publish_financed_demo(db: AsyncSession, tenant: Tenant, today: date):
    """Renueva la muestra hasta 16 ventas. Las que ya entraron en un depósito se conservan, porque su detalle es inmutable
    en la base; el resto se borra y se genera de nuevo."""
    await lock_tenant(db, tenant.id)
    demo_sales = (FinancedSale.tenant_id == tenant.id, FinancedSale.reference.startswith(DEMO_FINANCED_PREFIX))
    await db.execute(delete(FinancedSale).where(*demo_sales, ~select(FinancingDepositLine.id).where(
        FinancingDepositLine.sale_id == FinancedSale.id).exists()))  # las cuotas y sus partes caen en cascada
    kept = {sale.reference: sale for sale in await db.scalars(select(FinancedSale).where(*demo_sales))}
    skus = {name: f"H1-{index:02}-1" for index, (_, name, _) in enumerate(CATALOG, 1)}
    for line in await db.scalars(select(FinancedSaleLine).where(FinancedSaleLine.sale_id.in_([sale.id for sale in kept.values()]))):
        if name := OLD_PRODUCTS.get(line.product_name.split(" · ")[0]):
            line.product_name, line.sku = f"{name} · Modelo 1", skus[name]
    providers = await upsert_demo_providers(db, tenant)
    book = await RateBook.load(db)
    random = Random(7)
    sample = {}
    for index in range(16):  # una venta cada ~5 días en los últimos 80: hay cobradas, al día, vencidas y por empezar
        day = today - timedelta(days=index * 5 + today.toordinal() % 5)
        if index == 0 and book.get("bcv", day) is None:
            day = today
        base_rate = book.get("bcv", day)
        if base_rate is None:  # sin tasa BCV de ese día no se puede fijar la venta
            continue
        provider = providers["Krece" if index % 3 == 2 else "Cashea"]
        level = provider.levels[index % len(provider.levels)] if provider.levels else None
        lines = []
        for category_index in random.sample(range(len(CATALOG)), random.randint(1, 2)):
            _, product, price = CATALOG[category_index]
            unit_price = Decimal(price)
            lines.append({"sku": f"H1-{category_index + 1:02}-1", "product_name": f"{product} · Modelo 1",
                          "quantity": Decimal(random.randint(1, 3) if price < 100 else 1), "unit_price": unit_price,
                          "unit_cost": (unit_price * random.randrange(58, 72) / 100).quantize(Decimal(".01"))})
        reference = f"{DEMO_FINANCED_PREFIX}{day:%Y%m%d}"
        if reference in kept:
            sample[kept[reference].id] = kept[reference]
            continue
        sale = await create_financed_sale(
            db, tenant.id, provider, DEMO_BUYERS[index % len(DEMO_BUYERS)], reference, day, lines,
            base_rate, level and Decimal(level["down_payment_pct"]), level and level["installments"][0], level=level and level["name"],
            provider_ref=f"{provider.name[:2].upper()}-{48210 + index * 37}")
        sample[sale.id] = sale
    await db.flush()
    groups = defaultdict(list)
    for item in await db.scalars(select(FinancedInstallment).where(
            FinancedInstallment.sale_id.in_(sample), FinancedInstallment.due_date <= today,
            FinancedInstallment.paid_date.is_(None)).order_by(FinancedInstallment.due_date, FinancedInstallment.number)):
        sale = sample[item.sale_id]
        if item.number == 0:
            item.paid_date, item.paid_bs = sale.sale_date, item.amount_bs
            usd = sale.sale_date.toordinal() % 4 == 0
            item.payment_method = "Efectivo USD" if usd else "Pago móvil"
            item.bank = None if usd else "Banesco"
            item.currency, item.paid_amount = ("USD", item.amount_usd) if usd else ("VES", item.paid_bs)
        elif (sale.sale_date.toordinal() + item.number * 7) % 20 >= 3:
            friday = item.due_date + timedelta(days=4 - item.due_date.weekday())
            groups[sale.provider_id, min(friday, today)].append(item)
    if not groups:
        return
    account = await db.scalar(select(CashAccount).where(CashAccount.tenant_id == tenant.id,
                                                        CashAccount.name == "Banesco Demo"))
    if account is None:
        account = CashAccount(tenant_id=tenant.id, name="Banesco Demo", kind="bank", currency="VES")
        db.add(account)
    await db.flush()
    if not account.is_active or account.currency != "VES":
        return
    for (provider_id, paid), items in groups.items():
        rate = book.get("bcv", paid)
        if not rate:
            continue
        gross = sum(money(item.amount_usd * rate) for item in items)
        pct = sample[items[0].sale_id].commission_pct + (1 if paid.isocalendar().week % 4 == 0 else 0)
        received = money(gross * (100 - pct) / 100)
        if received > 0:
            await create_deposit(db, tenant.id, None, provider_id, paid, account.id, received,
                                 f"DEMO-LIQ-{paid:%Y%m%d}", "Depósito de muestra", [i.id for i in items])
    await db.flush()


async def publish_demo_data(db: AsyncSession, tenant: Tenant, scope: dict[int, list[str]]):
    tenant.erp_companies = [{"id": company, "name": DEMO_COMPANIES[company][0]} for company in sorted(scope)]
    today = business_today()
    snapshots = [(company, build_snapshot(company, sorted(warehouses), today)) for company, warehouses in sorted(scope.items())]
    await persist_snapshots(db, tenant, snapshots)
    await publish_financed_demo(db, tenant, today)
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
