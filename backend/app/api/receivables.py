from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.api.operations import module_access, owned
from app.core.access import business_today
from app.models import Customer, Payment, PaymentAllocation, PaymentAttachment, SalesDocument
from app.services.documents import DocumentError, label
from app.services.receipt_reader import FILE_TYPES, MAX_BYTES, ReaderError, read_receipt
from app.services.receivables import (BUCKETS, aging, apply_credit, cancel_payment, edit_deadline, edit_payment, editable, invoices, receipt,
                                      register_payment, statement, ve)

BANK_METHODS = {"Pago móvil", "Transferencia Bs", "Punto de venta", "Zelle"}
router = APIRouter(prefix="/cxc", tags=["cuentas por cobrar"])
access = module_access("facturacion")


class AllocationIn(BaseModel):
    document_id: UUID
    amount_usd: Decimal = Field(gt=0, max_digits=16, decimal_places=2)


class PaymentIn(BaseModel):
    customer_id: UUID
    paid_date: date
    currency: Literal["USD", "VES"]
    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    exchange_rate: Decimal = Field(gt=0, max_digits=20, decimal_places=6)
    method: str = Field(min_length=1, max_length=40)
    reference: str | None = Field(default=None, max_length=80)
    bank: str | None = Field(default=None, max_length=80)
    notes: str | None = Field(default=None, max_length=500)
    allocations: list[AllocationIn] | None = None  # vacío: paga primero lo que vence antes
    account_id: UUID | None = None  # opcional: sin ella la caja elige la cuenta sola por moneda/banco


@router.get("/resumen")
async def summary(ctx=Depends(access)):
    user, tenant, db = ctx
    rows = await invoices(db, tenant.id, business_today())
    today = business_today()
    amount, count = (await db.execute(select(func.coalesce(func.sum(Payment.amount_usd), 0), func.count()).where(
        Payment.tenant_id == tenant.id, Payment.is_cancelled.is_(False), Payment.paid_date >= today.replace(day=1),
        Payment.paid_date <= today))).one()
    return {"buckets": BUCKETS, **aging(rows), "invoices": rows, "month_collected": {"amount_usd": amount, "count": count}}


@router.get("/clientes/{customer_id}")
async def customer_statement(customer_id: UUID, ctx=Depends(access)):
    user, tenant, db = ctx
    customer = await owned(db, Customer, customer_id, tenant, "Cliente")
    return {"customer": {"id": customer.id, "name": customer.name, "tax_id": customer.tax_id, "phone": customer.phone},
            **await statement(db, tenant.id, customer.id, business_today())}


@router.get("/cobros")
async def payments(ctx=Depends(access)):
    user, tenant, db = ctx
    items = list(await db.execute(select(Payment, Customer.name).join(Customer, Customer.id == Payment.customer_id)
                                  .where(Payment.tenant_id == tenant.id).order_by(Payment.number.desc()).limit(2000)))
    # shortcut: lista los últimos 2000 cobros; paginar en el servidor si una empresa pasa de ahí
    applied, used = {}, {}
    if items:
        for allocation, document in await db.execute(select(PaymentAllocation, SalesDocument).join(
                SalesDocument, SalesDocument.id == PaymentAllocation.document_id)
                .where(PaymentAllocation.payment_id.in_([payment.id for payment, _ in items]))):
            applied.setdefault(allocation.payment_id, []).append(f"{label(document)} (${ve(allocation.amount_usd)})")
            used[allocation.payment_id] = used.get(allocation.payment_id, Decimal(0)) + allocation.amount_usd
    return [{"id": payment.id, "number": receipt(payment), "customer": customer, "paid_date": payment.paid_date,
             "currency": payment.currency, "amount": payment.amount, "exchange_rate": payment.exchange_rate,
             "amount_usd": payment.amount_usd, "method": payment.method, "reference": payment.reference, "bank": payment.bank,
             "is_cancelled": payment.is_cancelled, "editable": editable(payment, datetime.now(UTC)), "customer_id": payment.customer_id,
             "unapplied": Decimal(0) if payment.is_cancelled else payment.amount_usd - used.get(payment.id, Decimal(0)), "applied": "Anulado" if payment.is_cancelled else ", ".join(applied.get(payment.id, [])) or "A favor del cliente"}
            for payment, customer in items]


@router.post("/cobros", status_code=201)
async def create_payment(body: PaymentIn, ctx=Depends(access)):
    user, tenant, db = ctx
    if body.paid_date > business_today():
        raise HTTPException(422, "La fecha del cobro no puede ser futura: es dinero ya recibido.")
    await owned(db, Customer, body.customer_id, tenant, "Cliente")
    try:
        payment = await register_payment(
            db, tenant.id, body.customer_id, body.paid_date, business_today(), body.currency, body.amount, body.exchange_rate,
            body.method, body.reference, body.notes, body.bank, allocations_of(body), account_id=body.account_id)
    except DocumentError as error:
        raise HTTPException(422, str(error)) from None
    await db.commit()
    return {"id": payment.id, "number": receipt(payment), "amount_usd": payment.amount_usd}


@router.post("/cobros/{payment_id}/anular")
async def cancel(payment_id: UUID, ctx=Depends(access)):
    user, tenant, db = ctx
    payment = await owned(db, Payment, payment_id, tenant, "Cobro")
    try:
        await cancel_payment(db, payment)
    except DocumentError as error:
        raise HTTPException(422, str(error)) from None
    await db.commit()
    return {"id": payment.id}


def allocations_of(body: PaymentIn):
    if body.method in BANK_METHODS and not (body.bank or "").strip():
        raise HTTPException(422, "Indica el banco donde entró el pago.")
    return None if body.allocations is None else [(item.document_id, item.amount_usd) for item in body.allocations]


async def file_body(request: Request) -> tuple[bytes, str]:
    content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if content_type not in FILE_TYPES:
        raise HTTPException(415, "Sube una imagen (JPG, PNG o WEBP) o un PDF.")
    content = await request.body()
    if not content or len(content) > MAX_BYTES:
        raise HTTPException(413, "El comprobante debe pesar menos de 5 MB.")
    return content, content_type


@router.post("/comprobantes/leer")
async def read_voucher(request: Request, ctx=Depends(access)):
    content, content_type = await file_body(request)
    try:
        return await read_receipt(content, content_type)
    except ReaderError as error:
        raise HTTPException(503, str(error)) from None


@router.get("/cobros/{payment_id}")
async def payment_detail(payment_id: UUID, ctx=Depends(access)):
    user, tenant, db = ctx
    payment = await owned(db, Payment, payment_id, tenant, "Cobro")
    customer = await db.get(Customer, payment.customer_id)
    rows = await db.execute(select(PaymentAllocation, SalesDocument).join(SalesDocument, SalesDocument.id == PaymentAllocation.document_id)
                            .where(PaymentAllocation.payment_id == payment.id))
    attachment = await db.execute(select(PaymentAttachment.filename).where(PaymentAttachment.payment_id == payment.id))
    applied = [{"document_id": document.id, "number": label(document), "amount_usd": allocation.amount_usd} for allocation, document in rows]
    return {"id": payment.id, "number": receipt(payment), "customer_id": payment.customer_id, "customer": customer.name,
            "paid_date": payment.paid_date, "currency": payment.currency, "amount": payment.amount, "exchange_rate": payment.exchange_rate,
            "amount_usd": payment.amount_usd, "method": payment.method, "reference": payment.reference, "notes": payment.notes, "bank": payment.bank,
            "account_id": payment.account_id,
            "is_cancelled": payment.is_cancelled, "created_at": payment.created_at, "updated_at": payment.updated_at,
            "editable": editable(payment, datetime.now(UTC)), "edit_deadline": edit_deadline(payment), "allocations": applied,
            "unapplied": payment.amount_usd - sum((item["amount_usd"] for item in applied), Decimal(0)) if not payment.is_cancelled else Decimal(0),
            "attachment": attachment.scalar()}


@router.put("/cobros/{payment_id}")
async def update_payment(payment_id: UUID, body: PaymentIn, ctx=Depends(access)):
    user, tenant, db = ctx
    if body.paid_date > business_today():
        raise HTTPException(422, "La fecha del cobro no puede ser futura: es dinero ya recibido.")
    payment = await owned(db, Payment, payment_id, tenant, "Cobro")
    await owned(db, Customer, body.customer_id, tenant, "Cliente")
    try:
        await edit_payment(db, payment, datetime.now(UTC), business_today(), body.customer_id, body.paid_date, body.currency, body.amount,
                           body.exchange_rate, body.method, body.reference, body.notes, body.bank, allocations_of(body),
                           account_id=body.account_id)
    except DocumentError as error:
        raise HTTPException(422, str(error)) from None
    await db.commit()
    return {"id": payment.id, "number": receipt(payment), "amount_usd": payment.amount_usd}


@router.put("/cobros/{payment_id}/comprobante", status_code=204)
async def attach(payment_id: UUID, request: Request, filename: str = Query(default="comprobante", max_length=200), ctx=Depends(access)):
    user, tenant, db = ctx
    payment = await owned(db, Payment, payment_id, tenant, "Cobro")
    if payment.is_cancelled:
        raise HTTPException(422, "El cobro está anulado.")
    content, content_type = await file_body(request)
    attachment = await db.get(PaymentAttachment, payment.id) or PaymentAttachment(payment_id=payment.id)
    attachment.filename, attachment.content_type, attachment.content = filename, content_type, content
    attachment.uploaded_at = datetime.now(UTC)
    db.add(attachment)
    await db.commit()


@router.get("/cobros/{payment_id}/comprobante")
async def voucher(payment_id: UUID, ctx=Depends(access)):
    user, tenant, db = ctx
    await owned(db, Payment, payment_id, tenant, "Cobro")
    attachment = await db.get(PaymentAttachment, payment_id)
    if attachment is None:
        raise HTTPException(404, "Este cobro no tiene comprobante.")
    # inline para verlo en el navegador; nosniff para que no se interprete como otra cosa
    return Response(attachment.content, media_type=attachment.content_type, headers={
        "Content-Disposition": "inline", "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"})


@router.post("/cobros/{payment_id}/aplicar")
async def apply(payment_id: UUID, body: AllocationIn, ctx=Depends(access)):
    user, tenant, db = ctx
    payment = await owned(db, Payment, payment_id, tenant, "Cobro")
    try:
        await apply_credit(db, payment, body.document_id, body.amount_usd, business_today())
    except DocumentError as error:
        raise HTTPException(422, str(error)) from None
    await db.commit()
    return {"id": payment.id, "number": receipt(payment)}
