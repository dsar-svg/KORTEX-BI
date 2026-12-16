from datetime import date
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.access import business_today, current_user, modules_for
from app.core.db import get_db
from app.models import (CashAccount, FinancedInstallment, FinancedSale, FinancingDeposit,
                        FinancingDepositLine, FinancingProvider, Role, Tenant, User)
from app.services.deposits import DepositConflict, cancel_deposit, create_deposit, prepare_deposit
from app.services.documents import DocumentError, money

router = APIRouter(prefix="/depositos", tags=["depósitos de financiadoras"])


class PreviewIn(BaseModel):
    provider_id: UUID
    deposit_date: date
    amount_bs: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    installment_ids: list[UUID] = Field(min_length=1)


class DepositIn(PreviewIn):
    account_id: UUID
    reference: str | None = Field(default=None, max_length=80)
    notes: str | None = Field(default=None, max_length=500)


class CancellationIn(BaseModel):
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


async def deposit_access(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    if user.role == Role.SALES_REP or not user.tenant_id:
        raise HTTPException(403, "Sin acceso a depósitos.")
    tenant = await db.get(Tenant, user.tenant_id, populate_existing=True)
    modules = modules_for(user, tenant) if tenant and tenant.is_active and tenant.permits_financing else set()
    if not modules.intersection({"facturacion", "finanzas"}):
        raise HTTPException(403, "Módulo fuera de tu plan o permisos.")
    return user, tenant, db, user.can_view_margins and "finanzas" in modules


Access = Annotated[tuple[User, Tenant, AsyncSession, bool], Depends(deposit_access)]


def deposit_error(exc: DocumentError) -> HTTPException:
    return HTTPException(409 if isinstance(exc, DepositConflict) else 422, str(exc))


@router.get("/opciones")
async def options(access: Access):
    _, tenant, db, _ = access
    providers = await db.execute(select(FinancingProvider.id, FinancingProvider.name)
                                 .where(FinancingProvider.tenant_id == tenant.id).order_by(FinancingProvider.name))
    accounts = await db.execute(select(CashAccount.id, CashAccount.name)
                                .where(CashAccount.tenant_id == tenant.id, CashAccount.is_active,
                                       CashAccount.currency == "VES").order_by(CashAccount.name))
    return {"providers": providers.mappings().all(), "accounts": accounts.mappings().all()}


@router.get("/cuotas")
async def pending(provider_id: UUID, access: Access):
    _, tenant, db, _ = access
    today = business_today()
    rows = await db.execute(
        select(FinancedInstallment.id, FinancedInstallment.sale_id, FinancedInstallment.number,
               FinancedInstallment.due_date, FinancedInstallment.amount_usd,
               FinancedSale.customer_name, FinancedSale.reference)
        .join(FinancedSale, FinancedSale.id == FinancedInstallment.sale_id)
        .where(FinancedSale.tenant_id == tenant.id, FinancedSale.provider_id == provider_id,
               FinancedInstallment.number >= 1, FinancedInstallment.paid_date.is_(None),
               FinancedInstallment.deposit_id.is_(None))
        .order_by(FinancedInstallment.due_date, FinancedSale.customer_name, FinancedInstallment.id))
    return [{**row, "days_overdue": max(0, (today - row["due_date"]).days)} for row in rows.mappings()]


def margin_totals(gross: Decimal, received: Decimal, expected_usd: Decimal, rate: Decimal):
    difference = gross - received
    return {"difference_bs": difference, "difference_pct": money(100 * difference / gross) if gross else 0,
            "expected_commission_bs": money(expected_usd * rate), "surplus_bs": max(0, -difference)}


# Con el bruto y la tasa se deduce la retención (bruto − recibido): la vista reducida no los recibe.
HIDDEN = ("gross_bs", "bcv_rate")


def reduced(row: dict) -> dict:
    return {key: value for key, value in row.items() if key not in HIDDEN}


@router.post("/vista-previa")
async def preview(payload: PreviewIn, access: Access):
    _, tenant, db, full = access
    try:
        rate, pairs, expected = await prepare_deposit(db, tenant.id, **payload.model_dump(), full=full)
    except DocumentError as exc:
        raise deposit_error(exc) from exc
    gross = sum(money(item.amount_usd * rate) for item, _ in pairs)
    result = {"bcv_rate": rate, "gross_bs": gross, "received_bs": payload.amount_bs,
              "total_usd": sum(item.amount_usd for item, _ in pairs)}
    if full:
        result.update(margin_totals(gross, payload.amount_bs, sum(expected.values()), rate))
    return result if full else reduced(result)


@router.post("", status_code=201)
async def register(payload: DepositIn, access: Access):
    user, tenant, db, _ = access
    try:
        deposit = await create_deposit(db, tenant.id, user.id, **payload.model_dump())
    except DocumentError as exc:
        raise deposit_error(exc) from exc
    await db.commit()
    return {"id": deposit.id, "number": deposit.number}


def headers(tenant_id: UUID):
    return (select(FinancingDeposit.id, FinancingDeposit.number, FinancingDeposit.deposit_date,
                   FinancingProvider.name.label("provider"), CashAccount.name.label("account"),
                   FinancingDeposit.amount_bs.label("received_bs"), FinancingDeposit.is_cancelled)
            .select_from(FinancingDeposit)
            .join(FinancingProvider, FinancingProvider.id == FinancingDeposit.provider_id)
            .join(CashAccount, CashAccount.id == FinancingDeposit.account_id)
            .where(FinancingDeposit.tenant_id == tenant_id, FinancingProvider.tenant_id == tenant_id,
                   CashAccount.tenant_id == tenant_id))


@router.get("")
async def deposits(access: Access):
    _, tenant, db, full = access
    rows = await db.execute(
        headers(tenant.id)
        .join(FinancingDepositLine, FinancingDepositLine.deposit_id == FinancingDeposit.id)
        .add_columns(func.count().label("installments"), func.sum(FinancingDepositLine.gross_bs).label("gross_bs"))
        .group_by(FinancingDeposit.id, FinancingProvider.name, CashAccount.name)
        .order_by(FinancingDeposit.deposit_date.desc(), FinancingDeposit.number.desc()))
    result = [dict(row) for row in rows.mappings()]
    if full:
        for row in result:
            row["difference_bs"] = row["gross_bs"] - row["received_bs"]
    return result if full else [reduced(row) for row in result]


@router.get("/{deposit_id}")
async def detail(deposit_id: UUID, access: Access):
    _, tenant, db, full = access
    creator, canceller = aliased(User), aliased(User)
    header = await db.execute(
        headers(tenant.id).where(FinancingDeposit.id == deposit_id)
        .outerjoin(creator, creator.id == FinancingDeposit.created_by)
        .outerjoin(canceller, canceller.id == FinancingDeposit.cancelled_by)
        .add_columns(FinancingDeposit.bcv_rate, FinancingDeposit.reference, FinancingDeposit.notes,
                     FinancingDeposit.created_at, creator.full_name.label("created_by"),
                     FinancingDeposit.cancelled_at, canceller.full_name.label("cancelled_by"),
                     FinancingDeposit.cancellation_reason))
    row = header.mappings().one_or_none()
    if row is None:
        raise HTTPException(404, "Depósito no encontrado.")

    # El historial sobrevive a la anulación y al borrado de la venta original.
    line = FinancingDepositLine
    query = (select(line.customer_name, line.reference, line.number, line.amount_usd, line.gross_bs)
             .where(line.deposit_id == deposit_id).order_by(line.customer_name, line.sale_id, line.number))
    if full:
        query = query.add_columns(line.withheld_bs, line.expected_commission_usd)
    lines = [dict(item) for item in (await db.execute(query)).mappings()]
    gross = sum(item["gross_bs"] for item in lines)
    result = {**row, "installments": lines, "gross_bs": gross, "total_usd": sum(item["amount_usd"] for item in lines)}
    if full:
        expected = sum(item.pop("expected_commission_usd") for item in lines)
        result.update(margin_totals(gross, row["received_bs"], expected, row["bcv_rate"]))
    else:
        result = {**reduced(result), "installments": [reduced(item) for item in lines]}
    return result


@router.post("/{deposit_id}/anular", status_code=204)
async def cancel(deposit_id: UUID, payload: CancellationIn, access: Access):
    user, tenant, db, _ = access
    deposit = await db.scalar(select(FinancingDeposit).where(
        FinancingDeposit.id == deposit_id, FinancingDeposit.tenant_id == tenant.id))
    if deposit is None:
        raise HTTPException(404, "Depósito no encontrado.")
    try:
        await cancel_deposit(db, deposit, user.id, payload.reason)
    except DocumentError as exc:
        raise deposit_error(exc) from exc
    await db.commit()
