"""Devoluciones de clientes: notas de crédito parciales, crédito aplicado a otras notas y reembolso en caja."""
from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.operations import module_access, owned
from app.core.access import business_today, require_module
from app.models import DocumentKind, Return, ReturnAllocation, ReturnLine, SalesDocument
from app.services import returns as service
from app.services.documents import DocumentError, doc_totals, lines_of
from app.services.receivables import invoices

router = APIRouter(prefix="/facturacion/devoluciones", tags=["devoluciones"])
access = module_access("facturacion")


class LineIn(BaseModel):
    source_line_id: UUID
    quantity: Decimal = Field(gt=0, max_digits=16, decimal_places=4)


class ReturnIn(BaseModel):
    invoice_id: UUID
    doc_date: date
    lines: list[LineIn] = Field(min_length=1, max_length=200)
    refund_method: Literal["credit", "cash"] = "credit"
    account_id: UUID | None = None
    refund_currency: Literal["USD", "VES"] | None = None
    refund_amount: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=2)
    refund_rate: Decimal | None = Field(default=None, gt=0, max_digits=20, decimal_places=6)
    notes: str | None = Field(default=None, max_length=1000)
    attempt_id: str | None = Field(default=None, min_length=8, max_length=64)


class ApplyIn(BaseModel):
    document_id: UUID
    amount_usd: Decimal = Field(gt=0, max_digits=16, decimal_places=2)
    attempt_id: str | None = Field(default=None, min_length=8, max_length=64)


class PreviewIn(BaseModel):
    invoice_id: UUID
    lines: list[LineIn] = Field(min_length=1, max_length=200)


@router.post("/previsualizar")
async def preview_return(payload: PreviewIn, ctx=Depends(access)):
    """Total y saldo a favor de las cantidades elegidas, sin registrar nada: guía el monto del reembolso."""
    user, tenant, db = ctx
    try:
        return await service.return_preview(db, tenant.id, payload.invoice_id,
                                            [(line.source_line_id, line.quantity) for line in payload.lines])
    except DocumentError as error:
        raise HTTPException(422, str(error)) from None


def return_data(item: Return, unapplied: Decimal | None = None) -> dict:
    return {"id": item.id, "number": service.return_label(item), "invoice_id": item.invoice_id, "status": item.status,
            "doc_date": item.doc_date, "cancellation_date": item.cancellation_date, "subtotal": item.subtotal, "tax": item.tax, "igtf": item.igtf, "total": item.total,
            "credit_amount": item.credit_amount, "refund_method": item.refund_method, "account_id": item.account_id,
            "refund_currency": item.refund_currency, "refund_amount": item.refund_amount, "refund_rate": item.refund_rate,
            "notes": item.notes, "created_at": item.created_at,
            **({} if unapplied is None else {"unapplied_credit": unapplied})}


@router.get("/{invoice_id}")
async def invoice_returns(invoice_id: UUID, ctx=Depends(access)):
    """Líneas devolvibles de la nota (con lo ya devuelto) y las devoluciones registradas."""
    user, tenant, db = ctx
    invoice = await owned(db, SalesDocument, invoice_id, tenant, "Nota de entrega")
    if invoice.kind != DocumentKind.INVOICE:
        raise HTTPException(404, "Nota de entrega no encontrada.")
    original = await lines_of(db, invoice.id)
    already = await service.returned_by_line(db, tenant.id, invoice.id)
    summary = doc_totals(invoice, original)
    items = list(await db.scalars(select(Return).where(Return.tenant_id == tenant.id, Return.invoice_id == invoice_id)
                                  .order_by(Return.number.desc())))
    return {"invoice_id": invoice.id, "total": summary["total"], "igtf_applies": invoice.igtf_applies,
            "lines": [{"id": line.id, "description": line.description, "quantity": line.quantity, "unit_price": line.unit_price,
                       "returned": already.get(line.id, Decimal(0)), "available": line.quantity - already.get(line.id, Decimal(0))}
                      for line in original],
            "returns": [return_data(item) for item in items]}


@router.get("/detalle/{return_id}")
async def return_detail(return_id: UUID, ctx=Depends(access)):
    user, tenant, db = ctx
    item = await owned(db, Return, return_id, tenant, "Devolución")
    lines = list(await db.scalars(select(ReturnLine).where(ReturnLine.return_id == item.id).order_by(ReturnLine.position)))
    allocations = []
    for allocation in await db.scalars(select(ReturnAllocation).where(ReturnAllocation.return_id == item.id)):
        target = await db.get(SalesDocument, allocation.document_id)
        allocations.append({"document_id": allocation.document_id, "number": target.number if target else None,
                            "amount_usd": allocation.amount_usd})
    return {**return_data(item, await service.allocated_credit(db, item)),
            "requires_regularization": await service.requires_regularization(db, item),
            "lines": [{"id": line.id, "description": line.description, "quantity": line.quantity, "unit_price": line.unit_price,
                       "discount_pct": line.discount_pct, "tax_rate": line.tax_rate} for line in lines],
            "allocations": allocations}


@router.post("", status_code=201)
async def create_return(payload: ReturnIn, ctx=Depends(access)):
    user, tenant, db = ctx
    if payload.doc_date > business_today():
        raise HTTPException(422, "La fecha de la devolución no puede ser futura.")
    if payload.refund_method == "cash":
        await require_module("finanzas", user, db)
        if not user.can_view_margins:
            raise HTTPException(403, "Reembolsar dinero en caja mueve saldos: requiere permiso de Tesorería.")
    body = payload.model_dump()
    body["invoice_id"] = str(payload.invoice_id)
    body["doc_date"] = payload.doc_date.isoformat()
    body["lines"] = [{"source_line_id": str(line.source_line_id), "quantity": str(line.quantity.quantize(Decimal("0.0001")))}
                     for line in payload.lines]
    for key in ("refund_amount", "refund_rate", "account_id"):
        if body[key] is not None:
            body[key] = str(body[key])
    try:
        item = await service.create_return(
            db, tenant.id, payload.invoice_id, [(line.source_line_id, line.quantity) for line in payload.lines], payload.doc_date,
            payload.refund_method, payload.account_id, payload.refund_currency, payload.refund_amount, payload.refund_rate,
            payload.notes, attempt_id=payload.attempt_id, attempt_payload=body)
        await db.commit()
    except service.ConflictReturnError as error:
        await db.rollback()
        raise HTTPException(409, str(error)) from None
    except DocumentError as error:
        await db.rollback()
        raise HTTPException(422, str(error)) from None
    return return_data(item, await service.allocated_credit(db, item))


@router.post("/{return_id}/aplicar")
async def apply_credit(return_id: UUID, payload: ApplyIn, ctx=Depends(access)):
    user, tenant, db = ctx
    item = await owned(db, Return, return_id, tenant, "Devolución")
    body = {"document_id": str(payload.document_id), "amount_usd": str(payload.amount_usd)}
    try:
        await service.apply_return_credit(db, item, payload.document_id, payload.amount_usd, business_today(),
                                          attempt_id=payload.attempt_id, attempt_payload=body)
        await db.commit()
    except service.ConflictReturnError as error:
        await db.rollback()
        raise HTTPException(409, str(error)) from None
    except DocumentError as error:
        await db.rollback()
        raise HTTPException(422, str(error)) from None
    return {"id": item.id, "number": service.return_label(item)}


@router.post("/{return_id}/desaplicar")
async def unapply_credit(return_id: UUID, ctx=Depends(access)):
    user, tenant, db = ctx
    item = await owned(db, Return, return_id, tenant, "Devolución")
    try:
        await service.unapply_return_credit(db, item)
        await db.commit()
    except DocumentError as error:
        raise HTTPException(422, str(error)) from None
    return {"id": item.id, "number": service.return_label(item)}


@router.post("/{return_id}/anular")
async def cancel_return(return_id: UUID, ctx=Depends(access)):
    user, tenant, db = ctx
    item = await owned(db, Return, return_id, tenant, "Devolución")
    if item.refund_method == "cash":
        await require_module("finanzas", user, db)
        if not user.can_view_margins:
            raise HTTPException(403, "Anular un reembolso mueve saldos: requiere permiso de Tesorería.")
    try:
        await service.cancel_return(db, item)
        await db.commit()
    except DocumentError as error:
        await db.rollback()
        raise HTTPException(422, str(error)) from None
    return {"id": item.id, "number": service.return_label(item)}
