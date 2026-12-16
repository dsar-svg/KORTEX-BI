"""Tesorería: cuentas de caja y bancos, gastos y cierre de caja diario."""
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select

from app.api.operations import commit, owned
from app.core.access import business_today, current_user
from app.core.db import get_db
from app.models import CashAccount, Expense, Role, User
from app.services.documents import DocumentError, lock_tenant
from app.services import treasury

router = APIRouter(prefix="/tesoreria", tags=["tesorería"])


async def access(user: User = Depends(current_user), db=Depends(get_db)):
    """Finanzas con saldos: igual que Ventas financiadas, los saldos son dato sensible."""
    from app.core.access import require_module
    tenant = await require_module("finanzas", user, db)
    if tenant.product_type == "connected":
        raise HTTPException(403, "Esta operación requiere KÓRTEX ERP.")
    if user.role == Role.SALES_REP or not user.can_view_margins:
        raise HTTPException(403, "Caja y bancos muestra saldos: requiere permiso para ver márgenes.")
    return user, tenant, db


class Stripped(BaseModel):
    @field_validator("*", mode="before")
    @classmethod
    def strip_text(cls, value):
        return value.strip() if isinstance(value, str) else value


class AccountIn(Stripped):
    name: str = Field(min_length=1, max_length=80)  # el banco de cada cobro guarda este nombre en 80 caracteres
    currency: Literal["USD", "VES"]
    kind: Literal["cash", "bank"]
    opening_balance: Decimal = Field(default=Decimal(0), ge=0, max_digits=16, decimal_places=4)


class AccountPatch(Stripped):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    is_active: bool | None = None
    opening_balance: Decimal | None = Field(default=None, ge=0, max_digits=16, decimal_places=4)


class ExpenseIn(Stripped):
    account_id: UUID
    spent_date: date
    currency: Literal["USD", "VES"]
    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    exchange_rate: Decimal = Field(gt=0, max_digits=20, decimal_places=6)
    category: str | None = Field(default=None, max_length=80)
    description: str = Field(min_length=1, max_length=300)
    attempt_id: str | None = Field(default=None, min_length=8, max_length=64)


class ClosingIn(Stripped):
    account_id: UUID
    closing_date: date
    counted_amount: Decimal = Field(ge=0, max_digits=18, decimal_places=2)
    note: str | None = Field(default=None, max_length=300)


def account_data(account: CashAccount, balance: Decimal | None = None) -> dict:
    data = {"id": account.id, "name": account.name, "currency": account.currency, "kind": account.kind,
            "is_active": account.is_active, "opening_balance": account.opening_balance}
    if balance is not None:
        data["balance"] = balance
    return data


@router.get("/cuentas")
async def accounts(ctx=Depends(access), db=Depends(get_db)):
    user, tenant, db = ctx
    rows = list(await db.scalars(select(CashAccount).where(CashAccount.tenant_id == tenant.id).order_by(CashAccount.name)))
    items = []
    for account in rows:
        balance = (await treasury.account_movements(db, account, limit=1))["balance"]
        items.append(account_data(account, balance))
    totals = {}
    for account in rows:
        if not account.is_active:
            continue
        balance = next(item["balance"] for item in items if item["id"] == account.id)
        totals[account.currency] = totals.get(account.currency, Decimal(0)) + balance
    return {"accounts": items, "totals": totals}


@router.post("/cuentas", status_code=201)
async def create_account(payload: AccountIn, ctx=Depends(access)):
    user, tenant, db = ctx
    await lock_tenant(db, tenant.id)
    if await treasury.name_taken(db, tenant.id, payload.name):
        raise HTTPException(409, "Ya existe una cuenta con ese nombre.")
    account = CashAccount(tenant_id=tenant.id, name=payload.name, currency=payload.currency, kind=payload.kind,
                          opening_balance=payload.opening_balance)
    db.add(account)
    await commit(db, "Ya existe una cuenta con ese nombre.")
    return account_data(account, account.opening_balance)


@router.put("/cuentas/{account_id}")
async def update_account(account_id: UUID, payload: AccountPatch, ctx=Depends(access)):
    user, tenant, db = ctx
    await lock_tenant(db, tenant.id)
    account = await owned(db, CashAccount, account_id, tenant, "Cuenta")
    if payload.name is not None and await treasury.name_taken(db, tenant.id, payload.name, exclude_id=account.id):
        raise HTTPException(409, "Ya existe una cuenta con ese nombre.")
    if payload.name is not None:
        account.name = payload.name
    if payload.is_active is not None:
        account.is_active = payload.is_active
    if payload.opening_balance is not None:
        account.opening_balance = payload.opening_balance
    await commit(db, "Ya existe una cuenta con ese nombre.")
    return account_data(account, (await treasury.account_movements(db, account, limit=1))["balance"])


@router.get("/cuentas/{account_id}/movimientos")
async def movements(account_id: UUID, ctx=Depends(access), limit: int = Query(default=300, ge=1, le=2000)):
    user, tenant, db = ctx
    account = await owned(db, CashAccount, account_id, tenant, "Cuenta")
    book = await treasury.account_movements(db, account, limit=limit)
    return {"account": account_data(account), **book}


@router.get("/gastos")
async def expenses(ctx=Depends(access), days: int = Query(default=90, ge=1, le=730)):
    user, tenant, db = ctx
    since = business_today() - timedelta(days=days)
    rows = list(await db.scalars(select(Expense).where(Expense.tenant_id == tenant.id, Expense.spent_date >= since)
                                 .order_by(Expense.spent_date.desc(), Expense.number.desc())))
    accounts = {item.id: item.name for item in await db.scalars(select(CashAccount).where(CashAccount.tenant_id == tenant.id))}
    items = []
    for expense in rows:
        item = treasury.expense_data(expense)
        item["account"] = accounts.get(expense.account_id, "")
        items.append(item)
    return {"expenses": items}


@router.post("/gastos", status_code=201)
async def create_expense(payload: ExpenseIn, ctx=Depends(access)):
    user, tenant, db = ctx
    if payload.spent_date > business_today():
        raise HTTPException(422, "La fecha del gasto no puede ser futura.")
    try:
        expense = await treasury.register_expense(db, tenant.id, payload.account_id, payload.spent_date, payload.currency,
                                                  payload.amount, payload.exchange_rate, payload.description, payload.category,
                                                  attempt_id=payload.attempt_id,
                                                  attempt_payload=treasury.expense_payload(
                                                      payload.account_id, payload.spent_date, payload.currency, payload.amount,
                                                      payload.exchange_rate, payload.description, payload.category))
        await db.commit()
    except treasury.ConflictExpenseError as error:
        await db.rollback()
        raise HTTPException(409, str(error)) from None
    except DocumentError as error:
        raise HTTPException(422, str(error)) from None
    return treasury.expense_data(expense)


@router.put("/gastos/{expense_id}")
async def update_expense(expense_id: UUID, payload: ExpenseIn, ctx=Depends(access)):
    user, tenant, db = ctx
    if payload.spent_date > business_today():
        raise HTTPException(422, "La fecha del gasto no puede ser futura.")
    expense = await owned(db, Expense, expense_id, tenant, "Gasto")
    try:
        await treasury.edit_expense(db, expense, datetime.now(UTC), payload.account_id, payload.spent_date, payload.currency,
                                    payload.amount, payload.exchange_rate, payload.description, payload.category)
        await db.commit()
    except DocumentError as error:
        raise HTTPException(422, str(error)) from None
    return treasury.expense_data(expense)


@router.post("/gastos/{expense_id}/anular")
async def cancel_expense(expense_id: UUID, ctx=Depends(access)):
    user, tenant, db = ctx
    expense = await owned(db, Expense, expense_id, tenant, "Gasto")
    try:
        await treasury.cancel_expense(db, expense)
        await db.commit()
    except DocumentError as error:
        raise HTTPException(422, str(error)) from None
    return treasury.expense_data(expense)


@router.get("/cierre")
async def day_summary(account_id: UUID, day: date | None = None, ctx=Depends(access)):
    user, tenant, db = ctx
    account = await owned(db, CashAccount, account_id, tenant, "Cuenta")
    day = day or business_today()
    book = await treasury.day_book(db, account, day)
    closing = book["closing"]
    return {"account": account_data(account), "date": day, "movements": book["movements"],
            "expected_end": book["expected_end"],
            "closing": None if closing is None else {"id": closing.id, "counted_amount": closing.counted_amount,
                                                     "expected_amount": closing.expected_amount,
                                                     "note": closing.note, "created_at": closing.created_at,
                                                     "difference": closing.counted_amount - closing.expected_amount}}


@router.post("/cierre")
async def close_till(payload: ClosingIn, ctx=Depends(access)):
    user, tenant, db = ctx
    if payload.closing_date > business_today():
        raise HTTPException(422, "La fecha de cierre no puede ser futura.")
    try:
        closing, expected, existed = await treasury.close_till(db, tenant.id, payload.account_id, payload.closing_date,
                                                               payload.counted_amount, payload.note)
        await db.commit()
    except DocumentError as error:
        raise HTTPException(422, str(error)) from None
    return {"id": closing.id, "account_id": closing.account_id, "date": closing.closing_date,
            "counted_amount": closing.counted_amount, "expected_end": expected,
            "difference": closing.counted_amount - expected, "already_closed": existed}


@router.get("/cierres")
async def closing_list(account_id: UUID | None = None, ctx=Depends(access)):
    user, tenant, db = ctx
    rows = await treasury.closings(db, tenant.id, account_id)
    result = []
    for closing in rows:
        account = await db.get(CashAccount, closing.account_id)
        result.append({"id": closing.id, "account": None if account is None else account.name, "account_id": closing.account_id,
                       "date": closing.closing_date, "counted_amount": closing.counted_amount,
                       "expected_end": closing.expected_amount, "difference": closing.counted_amount - closing.expected_amount,
                       "note": closing.note, "created_at": closing.created_at})
    return {"closings": result}
