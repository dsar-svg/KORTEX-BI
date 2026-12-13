from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, or_, select

from app.api.operations import commit, module_access, owned, resolve_rate
from app.core.access import business_today
from app.models import (Product, Purchase, PurchaseLine, Supplier, SupplierPayment, SupplierPaymentAllocation, Warehouse)
from app.services.documents import DocumentError, lock_tenant, money
from app.services.excel_import import key as normalize_key
from app.services.payables import (ConflictPaymentError, MissingPurchaseError, apply_credit, cancel_payment, canonical_payload,
                                   edit_deadline, edit_payment, editable, payables_snapshot, plan_allocations, receipt,
                                   register_payment, statement)
from app.services.receivables import BUCKETS, aging as payables_aging
from app.services.purchases import cancel_purchase, confirm_purchase, label, lines_of, next_purchase_number, purchase_totals

router = APIRouter(prefix="/compras", tags=["compras"])
access = module_access("facturacion")
BANK_METHODS = {"Pago móvil", "Transferencia Bs", "Punto de venta", "Zelle"}
CANONICAL_METHODS = {name.casefold(): name for name in ("Efectivo USD", "Zelle", "Pago móvil", "Transferencia Bs", "Punto de venta", "Efectivo Bs", "Otro")}
MAX_EXPORT_BYTES = 1_000_000
MAX_EXPORT_ROWS = 500
MAX_CELL_CHARS = 500


def require_margins(user):
    if not user.can_view_margins:
        raise HTTPException(403, "Necesitas permiso de costos y márgenes para ver compras y cuentas por pagar.")


async def run_action(db, action):
    try:
        result = await action()
    except MissingPurchaseError as error:
        await db.rollback()
        raise HTTPException(404, str(error)) from None
    except ConflictPaymentError as error:
        await db.rollback()
        raise HTTPException(409, str(error)) from None
    except DocumentError as error:
        await db.rollback()
        raise HTTPException(422, str(error)) from None
    await db.commit()
    return result


# ---------- Proveedores ----------

class SupplierIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    tax_id: str | None = Field(default=None, max_length=30)
    phone: str | None = Field(default=None, max_length=40)
    email: str | None = Field(default=None, max_length=200)
    address: str | None = Field(default=None, max_length=300)
    contact_name: str | None = Field(default=None, max_length=120)
    credit_days: int = Field(default=0, ge=0, le=365)
    notes: str | None = Field(default=None, max_length=1000)
    is_active: bool = True


SUPPLIER_FIELDS = ("id", "name", "tax_id", "phone", "email", "address", "contact_name", "credit_days", "notes", "is_active")


def supplier_data(item: Supplier, balance: Decimal = Decimal(0), overdue: Decimal = Decimal(0)):
    return {**{field: getattr(item, field) for field in SUPPLIER_FIELDS}, "balance": balance, "overdue": overdue}


@router.get("/proveedores")
async def suppliers(q: str | None = None, ctx=Depends(access)):
    user, tenant, db = ctx
    query = select(Supplier).where(Supplier.tenant_id == tenant.id)
    if q:
        query = query.where(or_(Supplier.name.icontains(q, autoescape=True), Supplier.tax_id.icontains(q, autoescape=True)))
    items = list(await db.scalars(query.order_by(Supplier.name).limit(2000)))
    balances: dict[UUID, list[Decimal]] = {}
    if items and user.can_view_margins:
        rows, _ = await payables_snapshot(db, tenant.id, business_today())
        for row in rows:
            balances.setdefault(row["supplier_id"], []).append(row["balance"] if row["days_overdue"] <= 0 else -row["balance"])
    return [supplier_data(item, sum((abs(v) for v in balances.get(item.id, [])), Decimal(0)),
                           sum((-v for v in balances.get(item.id, []) if v < 0), Decimal(0))) for item in items]


async def store_supplier(db, tenant, supplier: Supplier, payload: SupplierIn):
    await lock_tenant(db, tenant.id)
    name = payload.name.strip()
    supplier.name, supplier.name_key = name, normalize_key(name)
    for field in SUPPLIER_FIELDS[2:]:
        value = getattr(payload, field)
        setattr(supplier, field, (value.strip() or None) if isinstance(value, str) else value)
    supplier.tenant_id = tenant.id
    db.add(supplier)
    await commit(db, "Ya existe un proveedor con ese nombre (aunque cambien mayúsculas o acentos).")
    return supplier_data(supplier)


@router.post("/proveedores", status_code=201)
async def create_supplier(payload: SupplierIn, ctx=Depends(access)):
    _, tenant, db = ctx
    return await store_supplier(db, tenant, Supplier(), payload)


@router.put("/proveedores/{supplier_id}")
async def update_supplier(supplier_id: UUID, payload: SupplierIn, ctx=Depends(access)):
    _, tenant, db = ctx
    return await store_supplier(db, tenant, await owned(db, Supplier, supplier_id, tenant, "Proveedor"), payload)


@router.get("/proveedores/{supplier_id}")
async def supplier_card(supplier_id: UUID, start: date | None = None, end: date | None = None, ctx=Depends(access)):
    user, tenant, db = ctx
    item = await owned(db, Supplier, supplier_id, tenant, "Proveedor")
    today = business_today()
    if not user.can_view_margins:
        return {**supplier_data(item), "documents": []}
    rows, _ = await payables_snapshot(db, tenant.id, today, supplier_id, open_only=False)
    documents = [{"id": row["id"], "number": row["number"], "doc_date": row["doc_date"], "due_date": row["due_date"],
                  "payment_method": row["payment_method"], "total": row["total"], "paid": row["paid"],
                  "balance": row["balance"], "days_overdue": row["days_overdue"]} for row in rows]
    return {**supplier_data(item), "documents": documents, **await statement(db, tenant.id, supplier_id, today, start, end)}


# ---------- Compras ----------

class PurchaseLineIn(BaseModel):
    product_id: UUID
    description: str | None = Field(default=None, max_length=200)
    quantity: Decimal = Field(gt=0, max_digits=16, decimal_places=4)
    unit_price: Decimal = Field(ge=0, max_digits=16, decimal_places=4)
    tax_rate: Decimal | None = Field(default=None, ge=0, le=100)


class PurchaseIn(BaseModel):
    supplier_id: UUID
    warehouse_id: UUID
    doc_date: date
    due_date: date | None = None
    supplier_ref: str | None = Field(default=None, max_length=80)
    rate_source: Literal["bcv", "custom"] = "bcv"
    exchange_rate: Decimal | None = Field(default=None, gt=0, max_digits=20, decimal_places=6)
    payment_method: Literal["cash", "credit"] = "credit"
    payment_currency: Literal["USD", "VES"] = "USD"
    notes: str | None = Field(default=None, max_length=1000)
    lines: list[PurchaseLineIn] = Field(min_length=1, max_length=300)


def purchase_summary(purchase: Purchase, supplier: str, lines, margins: bool):
    summary = purchase_totals(lines, purchase.exchange_rate)
    if not margins:
        summary.pop("subtotal"), summary.pop("tax"), summary.pop("total"), summary.pop("total_bs")
    return {"id": purchase.id, "number": label(purchase), "status": purchase.status, "supplier": supplier,
            "doc_date": purchase.doc_date, "due_date": purchase.due_date, "payment_method": purchase.payment_method, **summary}


async def fill_purchase(db, tenant, purchase: Purchase, payload: PurchaseIn):
    if payload.due_date and payload.due_date < payload.doc_date:
        raise HTTPException(422, "La fecha de vencimiento no puede ser anterior a la fecha de la compra.")
    supplier = await owned(db, Supplier, payload.supplier_id, tenant, "Proveedor")
    await db.refresh(supplier)
    if not supplier.is_active:
        raise HTTPException(422, "El proveedor está inactivo; actívalo antes de registrar la compra.")
    await owned(db, Warehouse, payload.warehouse_id, tenant, "Almacén")
    products = {item.id: item for item in await db.scalars(select(Product).where(
        Product.tenant_id == tenant.id, Product.id.in_([line.product_id for line in payload.lines])))}
    if len(products) != len({line.product_id for line in payload.lines}):
        raise HTTPException(404, "Algún producto no existe.")
    purchase.supplier_id = payload.supplier_id
    purchase.warehouse_id = payload.warehouse_id
    purchase.doc_date = payload.doc_date
    purchase.due_date = payload.due_date
    purchase.supplier_ref = (payload.supplier_ref or "").strip() or None
    purchase.rate_source = payload.rate_source
    purchase.exchange_rate = await resolve_rate(db, payload.rate_source, payload.exchange_rate, payload.doc_date)
    purchase.payment_method = payload.payment_method
    purchase.payment_currency = payload.payment_currency
    purchase.notes = (payload.notes or "").strip() or None
    from decimal import ROUND_HALF_UP

    new_lines = [PurchaseLine(
        purchase_id=purchase.id, position=index, product_id=line.product_id,
        description=(line.description or "").strip() or products[line.product_id].name,
        quantity=line.quantity, unit_price=line.unit_price,
        tax_rate=(products[line.product_id].tax_rate if line.tax_rate is None else line.tax_rate).quantize(Decimal("0.001"), ROUND_HALF_UP))
        for index, line in enumerate(payload.lines)]
    try:
        purchase_totals(new_lines, purchase.exchange_rate)
    except DocumentError as error:
        raise HTTPException(422, str(error)) from None
    await db.execute(delete(PurchaseLine).where(PurchaseLine.purchase_id == purchase.id))
    db.add_all(new_lines)


@router.get("/documentos")
async def purchases(q: str | None = None, ctx=Depends(access)):
    user, tenant, db = ctx
    require_margins(user)
    query = select(Purchase, Supplier.name).join(Supplier, Supplier.id == Purchase.supplier_id).where(
        Purchase.tenant_id == tenant.id)
    if q:
        query = query.where(or_(Supplier.name.icontains(q, autoescape=True), Purchase.supplier_ref.icontains(q, autoescape=True)))
    rows = list(await db.execute(query.order_by(Purchase.doc_date.desc(), Purchase.number.desc()).limit(300)))
    lines: dict[UUID, list] = {}
    if rows:
        for line in await db.scalars(select(PurchaseLine).where(PurchaseLine.purchase_id.in_([doc.id for doc, _ in rows]))):
            lines.setdefault(line.purchase_id, []).append(line)
    return [purchase_summary(doc, name, lines[doc.id], True) for doc, name in rows]


@router.post("/documentos", status_code=201)
async def create_purchase(payload: PurchaseIn, ctx=Depends(access)):
    user, tenant, db = ctx
    require_margins(user)
    await lock_tenant(db, tenant.id)
    purchase = Purchase(id=uuid4(), tenant_id=tenant.id, number=await next_purchase_number(db, tenant.id),
                        status="draft", exchange_rate=Decimal(1))
    await fill_purchase(db, tenant, purchase, payload)
    db.add(purchase)
    await db.commit()
    return {"id": purchase.id, "number": label(purchase)}


@router.get("/documentos/{purchase_id}")
async def purchase_detail(purchase_id: UUID, ctx=Depends(access)):
    user, tenant, db = ctx
    require_margins(user)
    purchase = await owned(db, Purchase, purchase_id, tenant, "Compra")
    supplier = await db.get(Supplier, purchase.supplier_id)
    warehouse = await db.get(Warehouse, purchase.warehouse_id)
    lines = await lines_of(db, purchase.id)
    products = {item.id: item for item in await db.scalars(select(Product).where(Product.id.in_([line.product_id for line in lines])))} if lines else {}
    payment = await db.scalar(select(SupplierPayment.id).where(
        SupplierPayment.source_purchase_id == purchase.id, SupplierPayment.is_cancelled.is_(False)))
    return {**purchase_summary(purchase, supplier.name, lines, True),
            "supplier_id": purchase.supplier_id, "warehouse": {"id": warehouse.id, "name": warehouse.name},
            "supplier_ref": purchase.supplier_ref, "rate_source": purchase.rate_source,
            "exchange_rate": purchase.exchange_rate, "payment_currency": purchase.payment_currency,
            "notes": purchase.notes, "payment_id": payment, "created_at": purchase.created_at,
            "lines": [{"product_id": line.product_id, "sku": products[line.product_id].sku, "description": line.description,
                       "quantity": line.quantity, "unit_price": line.unit_price, "tax_rate": line.tax_rate} for line in lines]}


@router.put("/documentos/{purchase_id}")
async def update_purchase(purchase_id: UUID, payload: PurchaseIn, ctx=Depends(access)):
    user, tenant, db = ctx
    require_margins(user)
    purchase = await owned(db, Purchase, purchase_id, tenant, "Compra")
    await lock_tenant(db, tenant.id)
    await db.refresh(purchase)
    if purchase.status != "draft":
        raise HTTPException(409, "Solo se editan compras en borrador.")
    await fill_purchase(db, tenant, purchase, payload)
    await db.commit()
    return {"id": purchase.id}


@router.post("/documentos/{purchase_id}/confirmar")
async def confirm(purchase_id: UUID, ctx=Depends(access)):
    user, tenant, db = ctx
    require_margins(user)
    purchase = await owned(db, Purchase, purchase_id, tenant, "Compra")
    await run_action(db, lambda: confirm_purchase(db, purchase))
    return {"id": purchase.id, "status": purchase.status}


@router.post("/documentos/{purchase_id}/anular")
async def cancel(purchase_id: UUID, ctx=Depends(access)):
    user, tenant, db = ctx
    require_margins(user)
    purchase = await owned(db, Purchase, purchase_id, tenant, "Compra")
    await run_action(db, lambda: cancel_purchase(db, purchase))
    return {"id": purchase.id, "status": purchase.status}


class PrintColumn(BaseModel):
    label: str = Field(max_length=80)
    align: Literal["left", "right"] | None = None
    width: float | None = None


class PrintBlock(BaseModel):
    label: str = Field(max_length=80)
    lines: list[str] = Field(max_length=12)


class PrintTotal(BaseModel):
    label: str = Field(max_length=80)
    value: str = Field(max_length=80)
    strong: bool = False


class PrintablePurchase(BaseModel):
    title: str = Field(max_length=80)
    number: str | None = Field(default=None, max_length=40)
    badge: str | None = Field(default=None, max_length=80)
    date: str | None = Field(default=None, max_length=120)
    company: str = Field(max_length=240)
    blocks: list[PrintBlock] = Field(default=[], max_length=6)
    columns: list[PrintColumn] = Field(min_length=1, max_length=12)
    rows: list[list[str]] = Field(max_length=MAX_EXPORT_ROWS)
    totals: list[PrintTotal] = Field(default=[], max_length=12)
    notes: str | None = Field(default=None, max_length=2000)
    footer: str | None = Field(default=None, max_length=200)
    filename: str | None = Field(default=None, max_length=80)


@router.post("/exportar")
async def export_purchase(request: Request, ctx=Depends(access)):
    import json
    import re

    from pydantic import ValidationError

    user, _, _ = ctx
    require_margins(user)
    content_length = request.headers.get("content-length")
    if content_length and int(content_length) > MAX_EXPORT_BYTES:
        raise HTTPException(413, "El documento supera 1 MB.")
    size = 0
    chunks = []
    async for chunk in request.stream():
        size += len(chunk)
        if size > MAX_EXPORT_BYTES:
            raise HTTPException(413, "El documento supera 1 MB.")
        chunks.append(chunk)
    try:
        body = PrintablePurchase.model_validate(json.loads(b"".join(chunks)))
    except (ValueError, ValidationError) as error:
        raise HTTPException(422, "Contenido de exportación inválido.") from None
    if any(len(row) != len(body.columns) for row in body.rows):
        raise HTTPException(422, "Cada fila debe tener la misma cantidad de celdas que columnas.")
    if any(len(cell) > MAX_CELL_CHARS for row in body.rows for cell in row):
        raise HTTPException(422, f"Cada celda puede tener hasta {MAX_CELL_CHARS} caracteres.")
    from app.services.document_excel import CONTROL_CHARS, build

    texts = [body.title, body.number or "", body.badge or "", body.date or "", body.company, body.notes or "", body.footer or "",
             *(block.label for block in body.blocks), *(line for block in body.blocks for line in block.lines),
             *(col.label for col in body.columns), *(cell for row in body.rows for cell in row),
             *(total.label for total in body.totals), *(total.value for total in body.totals)]
    if any(CONTROL_CHARS.search(value) for value in texts):
        raise HTTPException(422, "El documento contiene caracteres de control no admitidos.")
    from app.services.document_excel import build

    raw_name = re.sub(r"[^A-Za-z0-9_.-]+", "_", (body.filename or f"{body.title}_{body.number or ''}").strip("_"))[:80] or "documento"
    return Response(build(body.model_dump()), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{raw_name}.xlsx"'})


# ---------- Cuentas por pagar y pagos ----------

class AllocationIn(BaseModel):
    purchase_id: UUID
    amount_usd: Decimal = Field(gt=0, max_digits=16, decimal_places=2)


class ApplyIn(AllocationIn):
    attempt_id: str = Field(min_length=8, max_length=64)


class PaymentIn(BaseModel):
    supplier_id: UUID
    paid_date: date
    currency: Literal["USD", "VES"]
    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    exchange_rate: Decimal = Field(gt=0, max_digits=20, decimal_places=6)
    method: str = Field(min_length=1, max_length=40)
    reference: str | None = Field(default=None, max_length=80)
    bank: str | None = Field(default=None, max_length=80)
    notes: str | None = Field(default=None, max_length=500)
    allocations: list[AllocationIn] | None = None
    account_id: UUID | None = None  # opcional: sin ella la caja elige la cuenta sola por moneda/banco


class PaymentCreateIn(PaymentIn):
    attempt_id: str = Field(min_length=8, max_length=64)


class PaymentEditIn(PaymentIn):
    base_version: int = Field(ge=1)


def normalize_payment(body: PaymentIn):
    from app.services.receivables import CASH_METHOD

    cleaned = " ".join(body.method.split())
    body.method = CANONICAL_METHODS.get(cleaned.casefold(), cleaned)
    if not body.method or body.method == CASH_METHOD:
        raise HTTPException(422, "Elige una forma de pago manual válida.")
    if body.method in BANK_METHODS and not (body.bank or "").strip():
        raise HTTPException(422, "Indica el banco desde el que salió el pago.")
    if body.bank:
        body.bank = body.bank.strip()
    return None if body.allocations is None else [(item.purchase_id, item.amount_usd) for item in body.allocations]


@router.get("/por-pagar/resumen")
async def summary(ctx=Depends(access)):
    user, tenant, db = ctx
    require_margins(user)
    today = business_today()
    rows, month = await payables_snapshot(db, tenant.id, today)
    return {"buckets": BUCKETS, **payables_aging([{**row, "customer_id": row["supplier_id"], "customer": row["supplier"],
                                                   "invoices": 1} for row in rows]),
            "purchases": rows, "month_paid": month}


@router.get("/por-pagar/proveedores/{supplier_id}")
async def supplier_statement(supplier_id: UUID, start: date | None = None, end: date | None = None, ctx=Depends(access)):
    user, tenant, db = ctx
    require_margins(user)
    item = await owned(db, Supplier, supplier_id, tenant, "Proveedor")
    if start and end and end < start:
        raise HTTPException(422, "La fecha final del rango es anterior a la inicial.")
    return {"supplier": {"id": item.id, "name": item.name, "tax_id": item.tax_id, "phone": item.phone},
            **await statement(db, tenant.id, item.id, business_today(), start, end)}


@router.get("/por-pagar/pagos")
async def payments(supplier_id: UUID | None = None, ctx=Depends(access)):
    user, tenant, db = ctx
    require_margins(user)
    ids_query = select(SupplierPayment.id).where(SupplierPayment.tenant_id == tenant.id)
    if supplier_id is not None:
        ids_query = ids_query.where(SupplierPayment.supplier_id == supplier_id)
    page = ids_query.order_by(SupplierPayment.number.desc()).limit(2000).subquery()
    query = (select(SupplierPayment, Supplier.name, SupplierPaymentAllocation, Purchase)
             .join(page, page.c.id == SupplierPayment.id)
             .join(Supplier, Supplier.id == SupplierPayment.supplier_id)
             .outerjoin(SupplierPaymentAllocation, SupplierPaymentAllocation.payment_id == SupplierPayment.id)
             .outerjoin(Purchase, Purchase.id == SupplierPaymentAllocation.purchase_id))
    rows = list(await db.execute(query.order_by(SupplierPayment.number.desc())))
    grouped: dict[UUID, dict] = {}
    for payment, supplier, allocation, purchase in rows:
        item = grouped.setdefault(payment.id, {"payment": payment, "supplier": supplier, "applied": [], "used": Decimal(0)})
        if allocation is not None and purchase is not None:
            from app.services.receivables import ve

            item["applied"].append(f"{label(purchase)} (${ve(allocation.amount_usd)})")
            item["used"] += allocation.amount_usd
    return [{"id": item["payment"].id, "number": receipt(item["payment"]), "supplier": item["supplier"],
             "supplier_id": item["payment"].supplier_id, "paid_date": item["payment"].paid_date,
             "currency": item["payment"].currency, "amount": item["payment"].amount,
             "exchange_rate": item["payment"].exchange_rate, "amount_usd": item["payment"].amount_usd,
             "method": item["payment"].method, "reference": item["payment"].reference, "bank": item["payment"].bank,
             "is_cancelled": item["payment"].is_cancelled,
             "source_purchase_id": item["payment"].source_purchase_id, "version": item["payment"].version,
             "editable": editable(item["payment"], datetime.now(UTC)),
             "unapplied": Decimal(0) if item["payment"].is_cancelled else item["payment"].amount_usd - item["used"],
             "applied": "Anulado" if item["payment"].is_cancelled else ", ".join(item["applied"]) or "A favor del proveedor"}
            for item in grouped.values()]


@router.post("/por-pagar/pagos", status_code=201)
async def create_payment(body: PaymentCreateIn, ctx=Depends(access)):
    user, tenant, db = ctx
    require_margins(user)
    if body.paid_date > business_today():
        raise HTTPException(422, "La fecha del pago no puede ser futura: es dinero ya entregado.")
    await owned(db, Supplier, body.supplier_id, tenant, "Proveedor")
    allocations = normalize_payment(body)

    async def create():
        return await register_payment(
            db, tenant.id, body.supplier_id, body.paid_date, business_today(), body.currency, body.amount, body.exchange_rate,
            body.method, body.reference, body.notes, body.bank, allocations, attempt_id=body.attempt_id,
            attempt_payload=canonical_payload(body, allocations), account_id=body.account_id)

    payment = await run_action(db, create)
    original_usd = Decimal(payment.attempt_payload["amount_usd"]) if payment.attempt_payload else payment.amount_usd
    return {"id": payment.id, "number": receipt(payment), "amount_usd": money(original_usd)}


@router.get("/por-pagar/pagos/{payment_id}")
async def payment_detail(payment_id: UUID, ctx=Depends(access)):
    user, tenant, db = ctx
    require_margins(user)
    await owned(db, SupplierPayment, payment_id, tenant, "Pago")
    rows = list(await db.execute(select(SupplierPayment, Supplier.name, SupplierPaymentAllocation, Purchase)
                                 .join(Supplier, Supplier.id == SupplierPayment.supplier_id)
                                 .outerjoin(SupplierPaymentAllocation, SupplierPaymentAllocation.payment_id == SupplierPayment.id)
                                 .outerjoin(Purchase, Purchase.id == SupplierPaymentAllocation.purchase_id)
                                 .where(SupplierPayment.id == payment_id)))
    if not rows:
        raise HTTPException(404, "Pago no encontrado.")
    payment, supplier_name = rows[0][0], rows[0][1]
    applied = [{"purchase_id": purchase.id, "number": label(purchase), "amount_usd": allocation.amount_usd}
               for _, _, allocation, purchase in rows if allocation is not None and purchase is not None]
    return {"id": payment.id, "number": receipt(payment), "supplier_id": payment.supplier_id, "supplier": supplier_name,
            "paid_date": payment.paid_date, "currency": payment.currency, "amount": payment.amount,
            "exchange_rate": payment.exchange_rate, "amount_usd": payment.amount_usd, "method": payment.method,
            "reference": payment.reference, "notes": payment.notes, "bank": payment.bank, "account_id": payment.account_id,
            "is_cancelled": payment.is_cancelled, "source_purchase_id": payment.source_purchase_id, "version": payment.version,
            "created_at": payment.created_at, "updated_at": payment.updated_at,
            "editable": editable(payment, datetime.now(UTC)), "edit_deadline": edit_deadline(payment), "allocations": applied,
            "unapplied": payment.amount_usd - sum((item["amount_usd"] for item in applied), Decimal(0)) if not payment.is_cancelled else Decimal(0)}


@router.get("/catalogo/productos")
async def catalog_products(ctx=Depends(access)):
    _, tenant, db = ctx
    require_margins(ctx[0])
    items = await db.scalars(select(Product).where(Product.tenant_id == tenant.id, Product.sku != "SALDO-INICIAL", Product.is_active.is_(True))
                             .order_by(Product.name).limit(5000))
    return [{"id": item.id, "sku": item.sku, "name": item.name, "tax_rate": item.tax_rate, "unit_cost": item.unit_cost} for item in items]


@router.get("/catalogo/almacenes")
async def catalog_warehouses(ctx=Depends(access)):
    _, tenant, db = ctx
    require_margins(ctx[0])
    items = await db.scalars(select(Warehouse).where(Warehouse.tenant_id == tenant.id).order_by(Warehouse.name))
    return [{"id": item.id, "name": item.name} for item in items]


@router.put("/por-pagar/pagos/{payment_id}")
async def update_payment(payment_id: UUID, body: PaymentEditIn, ctx=Depends(access)):
    user, tenant, db = ctx
    require_margins(user)
    if body.paid_date > business_today():
        raise HTTPException(422, "La fecha del pago no puede ser futura: es dinero ya entregado.")
    payment = await owned(db, SupplierPayment, payment_id, tenant, "Pago")
    await owned(db, Supplier, body.supplier_id, tenant, "Proveedor")
    allocations = normalize_payment(body)
    await run_action(db, lambda: edit_payment(
        db, payment, datetime.now(UTC), business_today(), body.supplier_id, body.paid_date, body.currency, body.amount,
        body.exchange_rate, body.method, body.reference, body.notes, body.bank, allocations, body.base_version,
        account_id=body.account_id))
    return {"id": payment.id, "number": receipt(payment)}


@router.post("/por-pagar/pagos/{payment_id}/anular")
async def cancel_supplier_payment(payment_id: UUID, ctx=Depends(access)):
    user, tenant, db = ctx
    require_margins(user)
    payment = await owned(db, SupplierPayment, payment_id, tenant, "Pago")
    if payment.source_purchase_id is not None:
        raise HTTPException(422, "Este pago pertenece a una compra de contado; anula la compra para revertirlo.")
    await run_action(db, lambda: cancel_payment(db, payment))
    return {"id": payment.id}


@router.post("/por-pagar/pagos/{payment_id}/aplicar")
async def apply(payment_id: UUID, body: ApplyIn, ctx=Depends(access)):
    user, tenant, db = ctx
    require_margins(user)
    payment = await owned(db, SupplierPayment, payment_id, tenant, "Pago")
    application = await run_action(db, lambda: apply_credit(db, payment, body.purchase_id, body.amount_usd,
                                                            business_today(), body.attempt_id))
    return {"id": payment.id, "application_id": application.id}
