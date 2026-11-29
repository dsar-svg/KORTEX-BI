"""Crea datos de demostración en una base dedicada. Ejecutar tras alembic upgrade head."""

import asyncio
from datetime import date, datetime, timedelta
from decimal import Decimal
from random import Random
from uuid import NAMESPACE_URL, UUID, uuid5
from zoneinfo import ZoneInfo

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert

from app.core.config import settings
from app.core.db import Session, engine
from app.core.sales_channels import SalesChannel, SalesChannelRule
from app.core.security import passwords
from app.models import (
    FinancePayable, FinancePosition, InvoiceSettlement, InvoiceStatus, PlanTier, Role, Tenant, UnifiedInvoice,
    UnifiedInvoiceLine, UnifiedProduct, User, WarehouseStock,
)

CATALOGS = {
    "ferreteria": [
        ("Herramientas", "Taladro percutor", ["Bosch GSB 13", "Makita HP1630", "DeWalt DWD024", "Stanley SDH700",
          "Total 850W", "Einhell 18V", "Truper 750W", "Ingco 680W"], 48),
        ("Construcción", "Cemento", ["Portland 42,5 kg", "Gris 50 kg", "Blanco 25 kg", "Alta resistencia 42,5 kg",
          "Albañilería 40 kg", "Impermeable 25 kg", "Rápido 20 kg", "Puzolánico 42,5 kg"], 8),
        ("Electricidad", "Cable THW rollo 100 m", ["10 AWG rojo", "10 AWG negro", "12 AWG blanco", "12 AWG azul",
          "14 AWG verde", "14 AWG rojo", "8 AWG negro", "6 AWG negro"], 42),
        ("Plomería", "Tubería PVC", ["½ in presión", "¾ in presión", "1 in presión", "1½ in sanitaria",
          "2 in sanitaria", "3 in sanitaria", "4 in sanitaria", "6 in sanitaria"], 5),
        ("Pinturas", "Pintura galón", ["Blanco satinado", "Gris perla", "Arena mate", "Azul marino",
          "Teal exteriores", "Anticorrosivo gris", "Esmalte negro", "Impermeabilizante blanco"], 19),
    ],
    "techcore": [
        ("Cómputo", "Laptop", ["Lenovo ThinkPad E14", "HP ProBook 440", "Dell Latitude 5440", "ASUS Vivobook 15",
          "Acer Aspire 5", "Lenovo IdeaPad 3", "HP EliteBook 840"], 430),
        ("Redes", "Router Wi-Fi 6", ["TP-Link AX23", "TP-Link AX73", "ASUS AX58U", "Huawei AX3",
          "Mercusys MR80X", "Xiaomi AX3000", "Ubiquiti UniFi Express"], 45),
        ("Redes", "Switch Gigabit", ["TP-Link 8 puertos", "Cisco 24 puertos", "MikroTik 16 puertos", "D-Link 5 puertos",
          "Netgear PoE 8 puertos", "Ubiquiti PoE 16 puertos", "Ruijie 24 puertos"], 29),
        ("Almacenamiento", "SSD", ["Kingston 480 GB", "Crucial MX500 1 TB", "Samsung 990 Pro 2 TB", "WD Blue 1 TB",
          "Lexar NM620 512 GB", "ADATA Legend 960 2 TB", "Seagate FireCuda 1 TB"], 34),
        ("Videovigilancia", "Cámara IP", ["Hikvision domo 4 MP", "Dahua bala 2 MP", "TP-Link VIGI 4 MP", "Reolink 5 MP",
          "Ezviz C3N", "Ubiquiti G5 Bullet", "Axis M2035-LE"], 36),
    ],
}

COMPANIES = [
    ("ferreteria", "Ferretería Industrial KÓRTEX C.A.", PlanTier.ESTRATEGA, 120,
     ["Caracas Centro", "Guarenas"], ["Mariana Rojas", "Andrés Salcedo", "Gabriela Pinto"],
     ["Constructora Ávila C.A.", "Inversiones Altamira", "Obras del Este", "FerreServicios Miranda",
      "Proyectos La Urbina", "Consorcio Orinoco", "Mantenimiento Caroní"]),
    ("techcore", "TechCore Distribuciones C.A.", PlanTier.BRUJULA, 90,
     ["Caracas Este", "Valencia"], ["Luis Méndez", "Daniela Vera", "José León"],
     ["Redes del Centro", "Infraestructura Digital C.A.", "Soluciones Guayana", "Grupo Teledata",
      "Seguridad Miranda", "Servicios Cloud Metro", "Sistemas La Castellana"]),
]

DEMO_IDS = {
    "superadmin": UUID("bbb42944-8f2e-5460-ad2a-b6c4fbb540e0"),
    "ferreteria": UUID("31dd8495-4080-54d5-bf94-eb95a7911573"),
    "techcore": UUID("e39df7e1-3ffa-584b-bdb2-f9d2718aa91f"),
    "ferreteria/dueno": UUID("a6c3c018-07cf-5663-a986-a7a59f3137cd"),
    "ferreteria/gerente": UUID("e472bd64-05c9-5901-a2bf-e21a3a712895"),
    "ferreteria/ventas": UUID("9c118c64-0c4a-55ee-9202-a88267f55e92"),
    "techcore/dueno": UUID("5ba23d99-ae19-534d-bfa5-d4f205bdfe85"),
    "techcore/gerente": UUID("86a22eca-bcc5-5e9b-8242-d0d9e1c0e654"),
    "techcore/ventas": UUID("674cf12e-87d0-5d12-839c-777f3ed2d512"),
}

DEMO_WHOLESALE = ["Ventas al Mayor"]
DEMO_RETAIL = ["Mostrador"]


def seed_id(path: str) -> UUID:
    return DEMO_IDS.get(path) or uuid5(NAMESPACE_URL, f"https://kortex.com/demo/{path}")


def demo_channel(invoice_number: int) -> SalesChannel:
    return SalesChannel.WHOLESALE if invoice_number % 4 in (0, 1) else SalesChannel.RETAIL


async def backfill_demo_channels(db, tenant_id: UUID):
    tenant = await db.get(Tenant, tenant_id)
    if (not tenant.has_dual_sales_channels or tenant.sales_channel_rule != SalesChannelRule.JOURNAL_POS
            or tenant.wholesale_erp_values != DEMO_WHOLESALE or tenant.retail_erp_values != DEMO_RETAIL):
        return
    invoices = await db.scalars(select(UnifiedInvoice).where(
        UnifiedInvoice.tenant_id == tenant_id, UnifiedInvoice.sales_channel.is_(None),
        UnifiedInvoice.external_id.startswith("demo-"),
    ))
    for invoice in invoices:
        number = invoice.external_id.removeprefix("demo-")
        if number.isascii() and number.isdecimal():
            invoice.sales_channel = demo_channel(int(number))


async def seed_finance(db, tenant_id: UUID, today: date, slug: str):
    if await db.get(FinancePosition, (tenant_id, 0)):
        return
    invoices = (await db.scalars(select(UnifiedInvoice).where(
        UnifiedInvoice.tenant_id == tenant_id, UnifiedInvoice.external_id.startswith("demo-"),
    ).order_by(UnifiedInvoice.invoice_date, UnifiedInvoice.external_id))).all()
    if not invoices:
        return
    random = Random(f"{slug}/finance")
    cash = Decimal("24680.45") if slug == "ferreteria" else Decimal("37120.80")
    db.add(FinancePosition(tenant_id=tenant_id, erp_company_id=0, cash_balance=cash, payables_available=True))
    db.add_all(FinancePayable(tenant_id=tenant_id, due_date=today + timedelta(days=day),
                              amount_due=Decimal(random.randrange(150000, 950000)) / 100)
               for day in (4, 9, 12, 16, 20, 23, 26, 30))
    db.add_all(InvoiceSettlement(tenant_id=tenant_id, invoice_id=invoice.id,
                                  paid_date=min(today, invoice.invoice_date + timedelta(days=random.randrange(8, 45))))
               for invoice in invoices if invoice.amount_due == 0)


async def seed():
    if not settings().demo_enabled:
        raise SystemExit("Activa DEMO_ENABLED únicamente en una base de demostración.")
    today = datetime.now(ZoneInfo("America/Caracas")).date()
    demo_hash = passwords.hash("Demo1234!")
    async with Session.begin() as db:
        superadmin = insert(User).values(
            id=seed_id("superadmin"), email="admin@kortex.com", full_name="Soporte KÓRTEX",
            hashed_password=passwords.hash("Admin1234!"), role=Role.SUPERADMIN,
        )
        await db.execute(superadmin.on_conflict_do_update(
            index_elements=["id"], set_={"email": superadmin.excluded.email, "full_name": superadmin.excluded.full_name},
        ))
        for slug, name, plan, count, warehouses, agents, customers in COMPANIES:
            tenant_id = seed_id(slug)
            dual_channels = slug == "ferreteria"
            created = await db.scalar(insert(Tenant).values(
                id=tenant_id, company_name=name, plan_tier=plan, has_dual_sales_channels=dual_channels,
                wholesale_erp_values=DEMO_WHOLESALE if dual_channels else [],
                retail_erp_values=DEMO_RETAIL if dual_channels else [],
            )
                                      .on_conflict_do_nothing().returning(Tenant.id))
            if created is None:
                await db.execute(update(Tenant).where(Tenant.id == tenant_id, Tenant.company_name != name)
                                 .values(company_name=name))
                for mailbox in ("dueno", "gerente", "ventas"):
                    email = f"{mailbox}@{slug}.kortex.com"
                    await db.execute(update(User).where(
                        User.id == seed_id(f"{slug}/{mailbox}"), User.tenant_id == tenant_id, User.email != email,
                    ).values(email=email))
                await seed_finance(db, tenant_id, today, slug)
                if dual_channels:
                    await backfill_demo_channels(db, tenant_id)
                continue
            for mailbox, full_name, role, modules in [
                ("dueno", "Dirección General", Role.OWNER_ADMIN, []),
                ("gerente", "Gerencia de Operaciones", Role.AREA_MANAGER, ["ventas", "inventario"]),
                ("ventas", agents[0], Role.SALES_REP, ["ventas", "clientes", "finanzas"]),
            ]:
                db.add(User(
                    id=seed_id(f"{slug}/{mailbox}"), tenant_id=tenant_id, email=f"{mailbox}@{slug}.kortex.com",
                    full_name=full_name, hashed_password=demo_hash, role=role,
                    erp_salesperson_name=agents[0] if role == Role.SALES_REP else None,
                    allowed_modules=modules, allowed_warehouses=[] if role == Role.OWNER_ADMIN else warehouses[:1],
                    can_view_margins=role == Role.OWNER_ADMIN,
                ))
            random = Random(slug)
            products = []
            for category, label, variants, base_price in CATALOGS[slug]:
                for variant in variants:
                    sku = f"{slug[:3].upper()}-{len(products) + 1:03}"
                    cost = Decimal(base_price) * Decimal(random.randrange(70, 145)) / 100
                    price = (cost * Decimal(random.randrange(129, 190)) / 100).quantize(Decimal(".01"))
                    available = [random.choice([0, 0, *range(4, 95)]) for _ in warehouses]
                    if len(products) in {3, 16}:
                        available = [0, 0]
                    product = UnifiedProduct(
                        id=seed_id(f"{slug}/{sku}"), tenant_id=tenant_id, external_id=f"demo-{sku}", sku=sku,
                        name=f"{label} {variant}", category=category, cost_price=cost, sale_price=price,
                        current_stock=sum(available),
                    )
                    products.append(product)
                    db.add(product)
                    await db.flush()
                    db.add_all(WarehouseStock(tenant_id=tenant_id, product_id=product.id,
                                             warehouse_name=warehouse, available=units)
                               for warehouse, units in zip(warehouses, available, strict=True))
            for index in range(count):
                issued = today - timedelta(days=index * 119 // (count - 1))
                due = issued + timedelta(days=random.choice([15, 30, 45]))
                invoice_id = seed_id(f"{slug}/invoice/{index}")
                lines = []
                pool = products[:-6] if (today - issued).days < 65 else products
                for position, product in enumerate(random.sample(pool, random.randint(2, 5))):
                    units = random.randint(1, 18 if slug == "ferreteria" else 6)
                    product.last_sale_date = max(product.last_sale_date or date.min, issued)
                    lines.append(UnifiedInvoiceLine(
                        id=seed_id(f"{slug}/invoice/{index}/{position}"), tenant_id=tenant_id, invoice_id=invoice_id,
                        product_id=product.id, quantity=units, unit_price=product.sale_price,
                        unit_cost=product.cost_price, subtotal=product.sale_price * units,
                        line_margin=(product.sale_price - product.cost_price) * units,
                    ))
                total = sum(line.subtotal for line in lines)
                balance = (total * random.choice([Decimal("0"), Decimal(".45"), Decimal("1")])
                           if random.random() < .48 else Decimal("0"))
                status = InvoiceStatus.PAID if balance == 0 else (
                    InvoiceStatus.OVERDUE if due < today else InvoiceStatus.OPEN
                )
                db.add(UnifiedInvoice(
                    id=invoice_id, tenant_id=tenant_id, external_id=f"demo-{index + 1}", invoice_number=f"FAC-{index + 1:05}",
                    customer_name=random.choice(customers), salesperson_name=agents[index % len(agents)],
                    warehouse_name=warehouses[index % len(warehouses)], invoice_date=issued, due_date=due,
                    sales_channel=demo_channel(index + 1) if dual_channels else None,
                    total_amount=total, amount_due=balance, total_margin=sum(line.line_margin for line in lines), status=status,
                ))
                await db.flush()
                db.add_all(lines)
            await seed_finance(db, tenant_id, today, slug)
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(seed())
