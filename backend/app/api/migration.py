"""Migración inicial: productos con existencia, clientes y saldos por cobrar desde el sistema anterior (Treinta u otro)."""
from datetime import date, timedelta
from hashlib import sha256
from uuid import UUID
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.access import business_today, current_user, require_module
from app.core.plans import tenant_plan
from app.core.db import get_db
from app.models import (Customer, DocumentKind, DocumentStatus, FinancingProvider, PaymentMethod, Product, SalesDocument, SalesDocumentLine, Stock,
                        User, Warehouse)
from starlette.concurrency import run_in_threadpool

from app.models import HistoryBatch, HistoryEntry, Role
from app.services import history_excel, history_import, migration
from app.services.documents import DocumentError, lock_tenant, move_stock, next_number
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
    await lock_tenant(db, tenant.id)  # la existencia se lee ya bloqueada
    await db.refresh(tenant)
    limit = tenant_plan(tenant).warehouse_limit
    stores, twins = {}, set()
    for item in await db.scalars(select(Warehouse).where(Warehouse.tenant_id == tenant.id)):
        if key(item.name) in stores:
            twins.add(key(item.name))  # almacenes viejos que solo se distinguen por tildes o mayúsculas
        stores[key(item.name)] = item
    existing = {item.sku: item for item in await db.scalars(select(Product).where(Product.tenant_id == tenant.id))}
    named: dict[str, list] = {}
    for item in existing.values():
        named.setdefault(key(item.name), []).append(item)
    cost_allowed = user.can_view_margins
    reserved = set(existing) | {row.sku for row in rows if row.coded}  # ningún código generado pisa uno del archivo
    created = moved = 0
    # 1) Cada fila se resuelve a su producto y almacén reales antes de tocar existencias: así dos filas del mismo producto
    #    (con y sin código, o «Principal» y «PRINCIPAL») suman en un solo destino y su costo se valida una vez.
    plan: dict = {}
    # Primero las filas con código: así una fila sin código se resuelve contra ellas por nombre y no crea un duplicado.
    renamed = False
    for row in sorted(rows, key=lambda item: not item.coded):
        if not row.coded and not renamed:  # las filas con código pudieron renombrar productos: se rehace el índice por nombre
            named = {}
            for item in existing.values():
                named.setdefault(key(item.name), []).append(item)
            renamed = True
        if row.coded:
            product = existing.get(row.sku)
        else:
            same = named.get(key(row.name), [])
            if len(same) > 1:
                raise ValueError(f"Hay {len(same)} productos llamados «{row.name}». Agrega su código (SKU) en el archivo.")
            product = same[0] if same else None
        if product is None:
            sku = row.sku if row.coded else migration.sku_for(row.name, reserved)
            reserved.add(sku)
            product = Product(tenant_id=tenant.id, sku=sku, unit_cost=row.cost if cost_allowed and row.cost is not None else 0)
            db.add(product)
            existing[sku] = product
            named.setdefault(key(row.name), []).append(product)
            created += 1
        product.name, product.category, product.price = row.name, row.category, row.price
        if tenant.has_dual_sales_channels and row.wholesale_price is not None:
            product.wholesale_price = row.wholesale_price
        if row.tax_rate is not None:
            product.tax_rate = row.tax_rate
        if row.min_stock is not None:
            product.min_stock = row.min_stock
        entry = plan.setdefault(id(product), {"product": product, "cost": None, "stock": {}})
        from decimal import ROUND_HALF_UP

        scale = Decimal("0.0001")
        incoming = row.cost.quantize(scale, ROUND_HALF_UP) if cost_allowed and row.cost is not None else None
        if incoming is not None:
            if entry["cost"] is not None and entry["cost"] != incoming:
                raise ValueError(f"{product.sku} aparece con costos distintos ({entry['cost']} y {incoming}). Usa un solo costo.")
            entry["cost"] = incoming
        for name, quantity in row.stock.items():
            if key(name) in twins:
                raise ValueError(f"Hay varios almacenes que se escriben como «{name}». Renómbralos para distinguirlos antes de importar.")
            store = stores.get(key(name))
            if store is None:
                if limit and len(stores) >= limit:
                    raise ValueError(f"El plan permite hasta {limit} almacenes. Revisa el archivo antes de importar.")
                channel = "wholesale" if tenant.has_dual_sales_channels else tenant.single_channel
                store = stores[key(name)] = Warehouse(tenant_id=tenant.id, name=name, channel=channel)
                db.add(store)
            entry["stock"][key(name)] = entry["stock"].get(key(name), Decimal(0)) + quantity.quantize(scale, ROUND_HALF_UP)
    await db.flush()
    # 2) Una diferencia por producto y almacén. Orden fijo para que el costo no dependa del orden de las filas: primero
    #    entra lo nuevo (al costo del archivo, promediado con todo lo que había) y luego sale lo que sobra.
    for entry in plan.values():
        product, targets = entry["product"], []
        for store_key, quantity in entry["stock"].items():
            store = stores[store_key]
            current = await db.scalar(select(Stock.quantity).where(Stock.product_id == product.id, Stock.warehouse_id == store.id)) or 0
            if quantity != current:  # la existencia queda igual a la del archivo
                targets.append((store, quantity - current))
        for store, delta in sorted(targets, key=lambda item: item[1] < 0):
            await move_stock(db, tenant.id, product, store.id, delta, entry["cost"] if delta > 0 else None,
                             "import", note="Migración inicial")
            moved += 1
        # Sin mercancía nueva el costo del archivo no cambia el promedio: así repetir la misma carga no altera nada.
        # El costo se corrige desde la ficha del producto.
    return {"rows": len(rows), "created": created, "updated": len(rows) - created, "stock_changes": moved}


async def import_customers(db, tenant, user, content):
    rows = migration.customers(content)
    await lock_tenant(db, tenant.id)  # antes de leer los clientes existentes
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
        if not tenant.has_dual_sales_channels:
            item.price_list = tenant.single_channel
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
    await lock_tenant(db, tenant.id)  # antes de leer clientes, almacén y saldos ya cargados: dos cargas no duplican nada
    today = business_today()
    book = await RateBook.load(db)
    customers = list(await db.scalars(select(Customer).where(Customer.tenant_id == tenant.id)))
    by_tax = {key(item.tax_id): item for item in customers if item.tax_id}
    by_name = {key(item.name): item for item in customers}
    warehouse = await db.scalar(select(Warehouse).where(Warehouse.tenant_id == tenant.id).order_by(Warehouse.name).limit(1))
    if warehouse is None:
        warehouse = Warehouse(tenant_id=tenant.id, name="Principal", channel="wholesale" if tenant.has_dual_sales_channels else tenant.single_channel)
        db.add(warehouse)
        await db.flush()
    product = await opening_product(db, tenant)
    # Clave estable: cliente + documento de origen, guardada aparte de las notas (que se pueden editar).
    done = set((await db.execute(select(SalesDocument.customer_id, SalesDocument.opening_ref).where(
        SalesDocument.tenant_id == tenant.id, SalesDocument.opening_ref.is_not(None),
        SalesDocument.status != DocumentStatus.CANCELLED))).all())
    reserved_refs = {key(ref) for ref in await db.scalars(select(HistoryEntry.document).where(
        HistoryEntry.tenant_id == tenant.id))}
    created = skipped = new_customers = 0
    total = Decimal(0)
    for row in rows:
        customer = (by_tax.get(key(row.tax_id)) if row.tax_id else None) or by_name.get(key(row.customer))
        if customer is None:
            customer = by_name[key(row.customer)] = Customer(tenant_id=tenant.id, name=row.customer, tax_id=row.tax_id)
            db.add(customer)
            await db.flush()
            if row.tax_id:
                by_tax[key(row.tax_id)] = customer
            new_customers += 1
        reference = row.document
        note = f"Saldo inicial · {reference} · {customer.name}"[:1000]
        if (customer.id, reference) in done:  # volver a subir el mismo archivo no duplica saldos
            skipped += 1
            continue
        if key(reference) in reserved_refs:
            raise ValueError(f"{reference} ya figura en la migración histórica. Revisa la apertura.")
        issued = row.doc_date or today
        rate = book.get("bcv", issued)
        if rate is None and row.currency == "VES":
            raise ValueError(f"{row.document} ({row.customer}): no hay tasa BCV del {issued:%d/%m/%Y} para pasar Bs a USD. "
                             "Escribe ese saldo en USD o carga la tasa de esa fecha.")
        rate = rate or book.get("bcv", today)
        if rate is None:
            raise ValueError("No hay tasa BCV cargada. Actualízala en Ventas financiadas → Tasas antes de importar saldos.")
        amount = row.balance if row.currency == "USD" else (row.balance / rate).quantize(Decimal("0.01"))
        document = SalesDocument(
            tenant_id=tenant.id, kind=DocumentKind.INVOICE, number=await next_number(db, tenant.id, DocumentKind.INVOICE),
            status=DocumentStatus.CONFIRMED, customer_id=customer.id, warehouse_id=warehouse.id, doc_date=issued,
            due_date=row.due_date or issued + timedelta(days=customer.credit_days or 0), rate_source="bcv", exchange_rate=rate,
            payment_method=PaymentMethod.CREDIT, notes=note, opening_ref=reference)
        db.add(document)
        await db.flush()
        db.add(SalesDocumentLine(document_id=document.id, position=0, product_id=product.id, description=f"Saldo inicial {reference}"[:200],
                                 quantity=1, unit_price=amount, discount_pct=0, tax_rate=0, unit_cost=0))
        done.add((customer.id, reference))
        created += 1
        total += amount
    await db.flush()
    return {"rows": len(rows), "created": created, "skipped": skipped, "new_customers": new_customers, "total_usd": total}


@router.get("/resumen")
async def summary(context=Depends(access)):
    """Lo que ya hay cargado, para que la pantalla diga qué falta migrar."""
    user, tenant, db = context
    count = lambda model, *where: db.scalar(select(func.count()).select_from(model).where(model.tenant_id == tenant.id, *where))  # noqa: E731
    real_sales = (SalesDocument.kind == DocumentKind.INVOICE, SalesDocument.status == DocumentStatus.CONFIRMED,
                  or_(SalesDocument.notes.is_(None), SalesDocument.notes.not_like("Saldo inicial · %")))
    return {"history_enabled": user.role == Role.OWNER_ADMIN and not tenant.is_demo,
            "financing_enabled": tenant.permits_financing, "products": await count(Product, Product.sku != OPENING_SKU),
            "customers": await count(Customer, Customer.name != "Consumidor final"),
            "warehouses": await count(Warehouse), "retail_warehouses": await count(Warehouse, Warehouse.channel == "retail"),
            "providers": await count(FinancingProvider), "sales": await count(SalesDocument, *real_sales),
            "rate_today": (await RateBook.load(db)).get("bcv", business_today()) is not None,
            "opening_balances": await count(SalesDocument, SalesDocument.notes.like("Saldo inicial · %"),
                                            SalesDocument.status == DocumentStatus.CONFIRMED)}


HistoryKind = Literal["historicas", "financiadas"]


def check_history(user, tenant, kind=None):
    if user.role != Role.OWNER_ADMIN or tenant.is_demo or not tenant.is_active or tenant.product_type != "erp":
        raise HTTPException(403, "La migración histórica requiere un administrador de la empresa ERP.")
    if kind == "financiadas" and not tenant.permits_financing:
        raise HTTPException(403, "Activa ventas financiadas en tu plan.")


@router.get("/historial/plantilla/{kind}")
async def history_template(kind: HistoryKind, context=Depends(access)):
    user, tenant, _ = context
    check_history(user, tenant, kind)
    return Response(await run_in_threadpool(history_excel.template, kind), media_type=XLSX,
                    headers={"Content-Disposition": f'attachment; filename="kortex-{kind}-v1.xlsx"'})


@router.post("/historial/{kind}")
async def history_upload(kind: HistoryKind, request: Request, source: str, cutoff: date,
                         confirm: str | None = None, context=Depends(access)):
    user, tenant, db = context
    check_history(user, tenant, kind)
    source = " ".join(source.casefold().split())
    if not source or len(source) > 80 or "\x00" in source or not 1901 <= cutoff.year or cutoff > business_today():
        raise HTTPException(422, "Indica el sistema de origen y una fecha de corte válida hasta hoy.")
    content = await request.body()
    if len(content) > 20 * 1024**2:
        raise HTTPException(413, "El archivo supera 20 MB.")
    try:
        sheets, errors = await run_in_threadpool(history_excel.read, kind, content)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    if errors:
        return {"errors": errors}
    if confirm is not None:
        await lock_tenant(db, tenant.id)
        await db.refresh(tenant, with_for_update=True)
        await db.refresh(user)
        check_history(user, tenant, kind)
    fresh, summary, errors = await history_import.reconcile(db, tenant, source, cutoff, kind, sheets)
    digest = sha256(content).hexdigest()
    token = history_import.fingerprint(tenant, kind, source, cutoff, digest, fresh)
    preview = [{"sale": sid, "document": row["Documento"], "customer": row["Cliente"],
                "total": row["TotalUSD"], "pending": row["SaldoUSD"]} for sid, row, _, _ in fresh[:10]]
    if confirm is None or errors or not fresh:
        return {"errors": errors, "summary": summary, "token": token, "preview": preview}
    if confirm != token:
        raise HTTPException(409, "Cambió el archivo o la apertura. Repite la vista previa.")
    batch_id = await history_import.save(db, tenant, user, source, cutoff, kind, digest, fresh, summary)
    await db.commit()
    return {"batch_id": batch_id, "summary": summary, "errors": []}


@router.get("/historial/lotes")
async def history_batches(context=Depends(access)):
    user, tenant, db = context
    check_history(user, tenant)
    batches = await db.scalars(select(HistoryBatch).where(HistoryBatch.tenant_id == tenant.id)
                               .order_by(HistoryBatch.created_at.desc()))
    return [{k: getattr(b, k) for k in ("id", "source", "kind", "cutoff", "created_at", "reversed_at", "summary")}
            for b in batches]


@router.post("/historial/lotes/{batch_id}/revertir", status_code=204)
async def reverse_history(batch_id: UUID, context=Depends(access)):
    user, tenant, db = context
    check_history(user, tenant)
    await lock_tenant(db, tenant.id)
    try:
        await history_import.reverse(db, tenant, user, batch_id)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None
    await db.commit()
