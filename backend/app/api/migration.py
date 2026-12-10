"""Migración inicial: productos con existencia, clientes y saldos por cobrar desde el sistema anterior (Treinta u otro)."""
from datetime import timedelta
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.access import business_today, current_user, require_module
from app.core.db import get_db
from app.models import (Customer, DocumentKind, DocumentStatus, FinancingProvider, PaymentMethod, Product, SalesDocument, SalesDocumentLine, Stock,
                        User, Warehouse)
from app.services import migration
from app.services.documents import DocumentError, move_stock, next_number
from app.services.excel_import import key
from app.services.exchange_rates import RateBook

router = APIRouter(prefix="/migracion", tags=["migración"])
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
Kind = Literal["productos", "clientes", "saldos"]
OPENING_SKU = "SALDO-INICIAL"


async def access(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    tenant = await require_module("almacen", user, db)
    await require_module("facturacion", user, db)
    return user, tenant, db


@router.get("/plantilla/{kind}")
async def template(kind: Kind, _=Depends(access)):
    return Response(migration.template(kind), media_type=XLSX,
                    headers={"Content-Disposition": f'attachment; filename="kortex-{kind}.xlsx"'})


@router.post("/{kind}")
async def import_file(kind: Kind, request: Request, context=Depends(access)):
    user, tenant, db = context
    content = await request.body()
    if len(content) > 20 * 1024 * 1024:
        raise HTTPException(413, "El archivo supera 20 MB.")
    try:
        result = await {"productos": import_products, "clientes": import_customers, "saldos": import_balances}[kind](
            db, tenant, user, content)
    except (ValueError, DocumentError) as error:
        await db.rollback()
        raise HTTPException(422, str(error)) from None
    await db.commit()
    return result


async def import_products(db, tenant, user, content):
    rows = migration.products(content)
    stores = {key(item.name): item for item in await db.scalars(select(Warehouse).where(Warehouse.tenant_id == tenant.id))}
    existing = {item.sku: item for item in await db.scalars(select(Product).where(Product.tenant_id == tenant.id))}
    by_name = {key(item.name): item for item in existing.values()}
    created = moved = 0
    for row in rows:
        product = existing.get(row.sku) or by_name.get(key(row.name))  # sin código en el archivo: se busca por nombre
        if product is None:
            product = Product(tenant_id=tenant.id, sku=row.sku, unit_cost=row.cost)
            db.add(product)
            created += 1
        product.name, product.category, product.price = row.name, row.category, row.price
        if row.wholesale_price is not None:
            product.wholesale_price = row.wholesale_price
        if row.tax_rate is not None:
            product.tax_rate = row.tax_rate
        if row.min_stock is not None:
            product.min_stock = row.min_stock
        if user.can_view_margins:
            product.unit_cost = row.cost
        await db.flush()
        for name, quantity in row.stock.items():
            store = stores.get(key(name))
            if store is None:
                store = stores[key(name)] = Warehouse(tenant_id=tenant.id, name=name)
                db.add(store)
                await db.flush()
            current = await db.scalar(select(Stock.quantity).where(Stock.product_id == product.id, Stock.warehouse_id == store.id)) or 0
            if quantity != current:  # la existencia queda igual a la del archivo
                await move_stock(db, tenant.id, product, store.id, quantity - current, product.unit_cost, "import", note="Migración inicial")
                moved += 1
    return {"rows": len(rows), "created": created, "updated": len(rows) - created, "stock_changes": moved}


async def import_customers(db, tenant, user, content):
    rows = migration.customers(content)
    existing = list(await db.scalars(select(Customer).where(Customer.tenant_id == tenant.id)))
    by_tax = {key(item.tax_id): item for item in existing if item.tax_id}
    by_name = {key(item.name): item for item in existing}
    created = 0
    for row in rows:
        item = (by_tax.get(key(row.tax_id)) if row.tax_id else None) or by_name.get(key(row.name))
        if item is None:
            item = Customer(tenant_id=tenant.id)
            db.add(item)
            created += 1
        for field_, value in vars(row).items():
            if value is not None or field_ in {"name", "price_list", "credit_days"}:
                setattr(item, field_, value)
        by_name[key(row.name)] = item
        if row.tax_id:
            by_tax[key(row.tax_id)] = item
    await db.flush()
    return {"rows": len(rows), "created": created, "updated": len(rows) - created}


async def opening_product(db, tenant) -> Product:
    product = await db.scalar(select(Product).where(Product.tenant_id == tenant.id, Product.sku == OPENING_SKU))
    if product is None:
        product = Product(tenant_id=tenant.id, sku=OPENING_SKU, name="Saldo inicial", category="Migración", unit_cost=0, price=0,
                          tax_rate=0, is_active=False)
        db.add(product)
        await db.flush()
    return product


async def import_balances(db, tenant, user, content):
    """Cada saldo queda como una nota de entrega a crédito ya confirmada, sin mover inventario, para cobrarla en Cuentas por cobrar."""
    rows = migration.balances(content)
    today = business_today()
    book = await RateBook.load(db)
    customers = list(await db.scalars(select(Customer).where(Customer.tenant_id == tenant.id)))
    by_tax = {key(item.tax_id): item for item in customers if item.tax_id}
    by_name = {key(item.name): item for item in customers}
    warehouse = await db.scalar(select(Warehouse).where(Warehouse.tenant_id == tenant.id).order_by(Warehouse.name).limit(1))
    if warehouse is None:
        warehouse = Warehouse(tenant_id=tenant.id, name="Principal")
        db.add(warehouse)
        await db.flush()
    product = await opening_product(db, tenant)
    done = set(await db.scalars(select(SalesDocument.notes).where(SalesDocument.tenant_id == tenant.id,
                                                                  SalesDocument.notes.like("Saldo inicial · %"))))
    created = skipped = new_customers = 0
    total = Decimal(0)
    for row in rows:
        customer = (by_tax.get(key(row.tax_id)) if row.tax_id else None) or by_name.get(key(row.customer))
        if customer is None:
            customer = by_name[key(row.customer)] = Customer(tenant_id=tenant.id, name=row.customer, tax_id=row.tax_id)
            db.add(customer)
            await db.flush()
            new_customers += 1
        note = f"Saldo inicial · {row.document} · {customer.name}"[:1000]
        if note in done:  # volver a subir el mismo archivo no duplica saldos
            skipped += 1
            continue
        issued = row.doc_date or today
        rate = book.get("bcv", issued) or book.get("bcv", today)
        if rate is None:
            raise ValueError("No hay tasa BCV cargada. Actualízala en Ventas financiadas → Tasas antes de importar saldos.")
        amount = row.balance if row.currency == "USD" else (row.balance / rate).quantize(Decimal("0.01"))
        document = SalesDocument(
            tenant_id=tenant.id, kind=DocumentKind.INVOICE, number=await next_number(db, tenant.id, DocumentKind.INVOICE),
            status=DocumentStatus.CONFIRMED, customer_id=customer.id, warehouse_id=warehouse.id, doc_date=issued,
            due_date=row.due_date or issued + timedelta(days=customer.credit_days or 0), rate_source="bcv", exchange_rate=rate,
            payment_method=PaymentMethod.CREDIT, notes=note)
        db.add(document)
        await db.flush()
        db.add(SalesDocumentLine(document_id=document.id, position=0, product_id=product.id, description=f"Saldo inicial {row.document}",
                                 quantity=1, unit_price=amount, discount_pct=0, tax_rate=0, unit_cost=0))
        done.add(note)
        created += 1
        total += amount
    await db.flush()
    return {"rows": len(rows), "created": created, "skipped": skipped, "new_customers": new_customers, "total_usd": total}


@router.get("/resumen")
async def summary(context=Depends(access)):
    """Lo que ya hay cargado, para que la pantalla diga qué falta migrar."""
    _, tenant, db = context
    count = lambda model, *where: db.scalar(select(func.count()).select_from(model).where(model.tenant_id == tenant.id, *where))  # noqa: E731
    real_sales = (SalesDocument.kind == DocumentKind.INVOICE, SalesDocument.status == DocumentStatus.CONFIRMED,
                  or_(SalesDocument.notes.is_(None), SalesDocument.notes.not_like("Saldo inicial · %")))
    return {"products": await count(Product, Product.sku != OPENING_SKU),
            "customers": await count(Customer, Customer.name != "Consumidor final"),
            "warehouses": await count(Warehouse), "retail_warehouses": await count(Warehouse, Warehouse.channel == "retail"),
            "providers": await count(FinancingProvider), "sales": await count(SalesDocument, *real_sales),
            "rate_today": (await RateBook.load(db)).get("bcv", business_today()) is not None,
            "opening_balances": await count(SalesDocument, SalesDocument.notes.like("Saldo inicial · %"),
                                            SalesDocument.status == DocumentStatus.CONFIRMED)}
