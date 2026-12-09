from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.operations import module_access, owned
from app.core.access import business_today
from app.models import Customer, Payment, PaymentAllocation, SalesDocument
from app.services.documents import DocumentError, label
from app.services.receivables import BUCKETS, aging, cancel_payment, invoices, receipt, ve, register_payment, statement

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
    notes: str | None = Field(default=None, max_length=500)
    allocations: list[AllocationIn] | None = None  # vacío: paga primero lo que vence antes


@router.get("/resumen")
async def summary(ctx=Depends(access)):
    user, tenant, db = ctx
    rows = await invoices(db, tenant.id, business_today())
    return {"buckets": BUCKETS, **aging(rows), "invoices": rows}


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
                                  .where(Payment.tenant_id == tenant.id).order_by(Payment.number.desc()).limit(300)))
    applied = {}
    if items:
        for allocation, document in await db.execute(select(PaymentAllocation, SalesDocument).join(
                SalesDocument, SalesDocument.id == PaymentAllocation.document_id)
                .where(PaymentAllocation.payment_id.in_([payment.id for payment, _ in items]))):
            applied.setdefault(allocation.payment_id, []).append(f"{label(document)} (${ve(allocation.amount_usd)})")
    return [{"id": payment.id, "number": receipt(payment), "customer": customer, "paid_date": payment.paid_date,
             "currency": payment.currency, "amount": payment.amount, "exchange_rate": payment.exchange_rate,
             "amount_usd": payment.amount_usd, "method": payment.method, "reference": payment.reference,
             "is_cancelled": payment.is_cancelled, "applied": "Anulado" if payment.is_cancelled else ", ".join(applied.get(payment.id, [])) or "A favor del cliente"}
            for payment, customer in items]


@router.post("/cobros", status_code=201)
async def create_payment(body: PaymentIn, ctx=Depends(access)):
    user, tenant, db = ctx
    await owned(db, Customer, body.customer_id, tenant, "Cliente")
    try:
        payment = await register_payment(
            db, tenant.id, body.customer_id, body.paid_date, business_today(), body.currency, body.amount, body.exchange_rate,
            body.method, body.reference, body.notes,
            None if body.allocations is None else [(item.document_id, item.amount_usd) for item in body.allocations])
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
