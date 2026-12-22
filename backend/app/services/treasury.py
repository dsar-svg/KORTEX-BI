"""Tesorería: cuentas de caja y bancos, gastos y cierre de caja diario.

Los cobros (payments) y pagos a proveedores (supplier_payments) enlazan su cuenta con account_id;
los movimientos de una cuenta se derivan de esas filas más los gastos: no hay tabla de movimientos
que pueda desincronizarse. El saldo = saldo inicial + cobros − pagos − gastos, en la moneda de la cuenta.
"""
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select, union_all
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.access import business_today
from app.models import (CashAccount, CashClosing, Customer, DocumentStatus, Expense, FinancedInstallment,
                        FinancedInstallmentPart, FinancedSale, FinancingDeposit, FinancingProvider, Payment, Return,
                        Supplier, SupplierPayment)
from app.services.documents import DocumentError, lock_tenant
from app.services.receivables import EDIT_WINDOW, usd_of, ve

ZERO = Decimal(0)


class ConflictExpenseError(DocumentError):
    """El mismo intento de gasto ya registró otro gasto con datos distintos."""


def financed_income(account: CashAccount):
    """Inicial y cuotas de ventas financiadas que entraron a esta cuenta (columnas: fecha, número, venta, método,
    banco, referencia, monto, cliente)."""
    return (select(FinancedInstallment.paid_date, FinancedInstallment.number, FinancedSale.reference, FinancedInstallment.payment_method,
                   FinancedInstallment.bank, FinancedInstallment.reference, FinancedInstallment.paid_amount, FinancedSale.customer_name)
            .join(FinancedSale, FinancedSale.id == FinancedInstallment.sale_id)
            .where(FinancedInstallment.account_id == account.id, FinancedSale.tenant_id == account.tenant_id,
                   FinancedInstallment.deposit_id.is_(None),
                   FinancedInstallment.paid_date.is_not(None), FinancedInstallment.paid_amount.is_not(None)))


def part_income(account: CashAccount):
    """Cada parte adicional entra en su cuenta en la fecha de cobro de la cuota."""
    part = FinancedInstallmentPart
    return (select(FinancedInstallment.paid_date, FinancedInstallment.number, FinancedSale.reference,
                   part.payment_method, part.bank, part.reference, part.amount, FinancedSale.customer_name)
            .select_from(part)
            .join(FinancedInstallment, FinancedInstallment.id == part.installment_id)
            .join(FinancedSale, FinancedSale.id == FinancedInstallment.sale_id)
            .where(part.account_id == account.id, FinancedSale.tenant_id == account.tenant_id,
                   FinancedInstallment.deposit_id.is_(None), FinancedInstallment.paid_date.is_not(None)))


def deposit_income(account: CashAccount):
    """El banco recibe el neto del depósito una sola vez, independientemente de sus cuotas."""
    return (select(FinancingDeposit.deposit_date, FinancingDeposit.number, FinancingProvider.name,
                   FinancingDeposit.reference, FinancingDeposit.amount_bs)
            .join(FinancingProvider, FinancingProvider.id == FinancingDeposit.provider_id)
            .where(FinancingDeposit.account_id == account.id, FinancingDeposit.tenant_id == account.tenant_id,
                   FinancingProvider.tenant_id == account.tenant_id, FinancingDeposit.is_cancelled.is_(False)))


async def financing_events(db: AsyncSession, account: CashAccount, day: date | None = None) -> list[dict]:
    installments = financed_income(account)
    parts = part_income(account)
    deposits = deposit_income(account)
    if day is not None:
        installments = installments.where(FinancedInstallment.paid_date == day)
        parts = parts.where(FinancedInstallment.paid_date == day)
        deposits = deposits.where(FinancingDeposit.deposit_date == day)
    events = []
    for paid_date, number, sale, method, bank, reference, amount, customer in await db.execute(union_all(installments, parts)):
        title, detail = financed_event(number, sale, method, bank, reference)
        events.append({"date": paid_date, "order": number, "seq": 0, "kind": "income", "label": title,
                       "detail": f"{customer}{f' · {detail}' if detail else ''}", "amount": amount, "updated_at": None})
    for deposit_date, number, provider, reference, amount in await db.execute(deposits):
        events.append({"date": deposit_date, "order": number, "seq": 0, "kind": "income",
                       "label": f"Depósito {provider} LIQ-{number:05d}", "detail": reference or "",
                       "amount": amount, "updated_at": None})
    return events


def financed_event(number: int, sale: str | None, method: str | None, bank: str | None, reference: str | None) -> tuple[str, str]:
    what = "Inicial" if number == 0 else f"Cuota {number}"
    detail = " · ".join(part for part in (method, bank, reference) if part)
    return f"{what} financiada{f' {sale}' if sale else ''}", detail


def receipt_label(number: int) -> str:
    return f"GAS-{number:05d}"


def expense_payload(account_id: UUID, spent_date: date, currency: str, amount: Decimal, rate: Decimal,
                    description: str, category: str | None) -> dict:
    from app.services.receivables import cents

    return {"account_id": str(account_id), "spent_date": spent_date.isoformat(), "currency": currency,
            "amount": str(cents(amount)), "exchange_rate": str(rate.quantize(Decimal("0.000001"))),
            "category": category, "description": description}


async def name_taken(db: AsyncSession, tenant_id: UUID, name: str, exclude_id: UUID | None = None) -> bool:
    """El nombre no se repite aunque cambien mayúsculas o acentos... al menos las mayúsculas: se
    compara en minúsculas porque la restricción única de PostgreSQL distingue mayúsculas."""
    rows = await db.scalars(select(CashAccount).where(CashAccount.tenant_id == tenant_id))
    wanted = name.strip().casefold()
    return any(account.id != exclude_id and account.name.strip().casefold() == wanted for account in rows)


def pick_account(accounts: list[CashAccount], bank: str | None) -> CashAccount | None:
    """Elige una cuenta entre las activas de la moneda: la única caja (sin banco) o el banco cuyo
    nombre coincide exacto (sin distinguir mayúsculas). Cero o varias coincidencias quedan sin
    asignar: nunca se imputa a un banco que el pago no nombró."""
    if not accounts:
        return None
    if bank:
        wanted = bank.strip().casefold()
        matches = [account for account in accounts
                   if account.kind == "bank" and account.name.strip().casefold() == wanted]
        return matches[0] if len(matches) == 1 else None
    cash = [account for account in accounts if account.kind == "cash"]
    return cash[0] if len(cash) == 1 else None


async def resolve_account(db: AsyncSession, tenant_id: UUID, currency: str, bank: str | None,
                          explicit_id: UUID | None = None) -> CashAccount | None:
    """Cuenta que recibe o emite un pago. La explícita se valida; si no hay, se elige sola."""
    if explicit_id is not None:
        account = await db.get(CashAccount, explicit_id)
        if account is None or account.tenant_id != tenant_id:
            raise DocumentError("Cuenta no encontrada.")
        if not account.is_active:
            raise DocumentError(f"{account.name} está inactiva.")
        if account.currency != currency:
            raise DocumentError(f"{account.name} es en {account.currency}: no mueve {currency}.")
        return account
    rows = list(await db.scalars(select(CashAccount).where(
        CashAccount.tenant_id == tenant_id, CashAccount.is_active.is_(True), CashAccount.currency == currency)
        .order_by(CashAccount.name)))
    return pick_account(rows, bank)


BANK_METHODS = {"Pago móvil", "Transferencia Bs", "Punto de venta", "Zelle"}
USD_METHODS = {"Efectivo USD", "Zelle"}
PAYMENT_METHODS = BANK_METHODS | {"Efectivo USD", "Efectivo Bs", "Otro"}


async def require_account(db: AsyncSession, tenant_id: UUID, currency: str, method: str | None, bank: str | None) -> CashAccount | None:
    """Cuenta donde entra un cobro de venta financiada. Si la empresa ya usa Tesorería en esa moneda, el cobro debe
    caer en una cuenta: nunca se registra en silencio fuera de los saldos y del cierre de caja."""
    if method not in PAYMENT_METHODS:
        raise DocumentError("Elige una forma de pago válida.")
    if method in BANK_METHODS and not (bank or "").strip():
        raise DocumentError(f"Indica el banco donde entró el {method}.")
    if method not in BANK_METHODS and (bank or "").strip():
        raise DocumentError("Elige una forma de pago bancaria para indicar un banco.")
    account = await resolve_account(db, tenant_id, currency, bank)
    if account is not None:
        return account
    active = list(await db.scalars(select(CashAccount).where(
        CashAccount.tenant_id == tenant_id, CashAccount.is_active.is_(True), CashAccount.currency == currency).order_by(CashAccount.name)))
    if not active:
        return None  # la empresa no lleva Tesorería en esa moneda
    kind = "bank" if bank else "cash"
    names = ", ".join(account.name for account in active if account.kind == kind) or "ninguna"
    where = f"la cuenta «{bank.strip()}»" if bank else "una sola caja de efectivo"
    raise DocumentError(f"No hay {where} activa en {'USD' if currency == 'USD' else 'Bs'} en Caja y bancos. "
                        f"{'Cuentas bancarias' if bank else 'Cajas'} en esa moneda: {names}. Escribe el nombre exacto de la cuenta.")


async def owned_account(db: AsyncSession, tenant_id: UUID, account_id: UUID, for_expense: bool = False) -> CashAccount:
    account = await db.get(CashAccount, account_id)
    if account is None or account.tenant_id != tenant_id:
        raise DocumentError("Cuenta no encontrada.")
    if not account.is_active and not for_expense:
        raise DocumentError(f"{account.name} está inactiva.")
    return account


async def balance_until(db: AsyncSession, account: CashAccount, day: date) -> Decimal:
    return (await account_totals(db, account, day))["closing"]


async def account_totals(db: AsyncSession, account: CashAccount, day: date) -> dict:
    scope = account.tenant_id
    income = await db.scalar(select(func.coalesce(func.sum(Payment.amount), 0)).where(
        Payment.account_id == account.id, Payment.tenant_id == scope, Payment.is_cancelled.is_(False),
        Payment.paid_date <= day)) or ZERO
    paid = await db.scalar(select(func.coalesce(func.sum(SupplierPayment.amount), 0)).where(
        SupplierPayment.account_id == account.id, SupplierPayment.tenant_id == scope, SupplierPayment.is_cancelled.is_(False),
        SupplierPayment.paid_date <= day)) or ZERO
    spent = await db.scalar(select(func.coalesce(func.sum(Expense.amount), 0)).where(
        Expense.account_id == account.id, Expense.tenant_id == scope, Expense.is_cancelled.is_(False),
        Expense.spent_date <= day)) or ZERO
    refunded = await db.scalar(select(func.coalesce(func.sum(Return.refund_amount), 0)).where(
        Return.account_id == account.id, Return.tenant_id == scope, Return.status == DocumentStatus.CONFIRMED,
        Return.refund_method == "cash", Return.doc_date <= day)) or ZERO
    amounts = union_all(
        financed_income(account).where(FinancedInstallment.paid_date <= day)
        .with_only_columns(FinancedInstallment.paid_amount.label("amount")),
        part_income(account).where(FinancedInstallment.paid_date <= day).with_only_columns(FinancedInstallmentPart.amount),
        deposit_income(account).where(FinancingDeposit.deposit_date <= day).with_only_columns(FinancingDeposit.amount_bs),
    ).subquery()
    financed = await db.scalar(select(func.sum(amounts.c.amount))) or ZERO
    return {"income": income + financed, "outflow": paid + spent + refunded,
            "closing": account.opening_balance + income + financed - paid - spent - refunded}


async def account_movements(db: AsyncSession, account: CashAccount, limit: int = 300) -> dict:
    """Movimientos con saldo acumulado. El saldo final se calcula sobre todo el historial aunque la lista se acorte."""
    scope = account.tenant_id
    events = []
    incomes = await db.execute(select(Payment.paid_date, Payment.number, Payment.method, Payment.bank, Payment.reference,
                                      Payment.amount, Customer.name, Payment.updated_at)
                               .join(Customer, Customer.id == Payment.customer_id)
                               .where(Payment.account_id == account.id, Payment.tenant_id == scope, Payment.is_cancelled.is_(False)))
    for day, number, method, bank, reference, amount, customer, updated in incomes:
        detail = f"{customer} · {method}{f' · {bank}' if bank else ''}{f' · {reference}' if reference else ''}"
        events.append({"date": day, "order": number, "seq": 0, "kind": "income", "label": f"Cobro REC-{number:05d}",
                       "detail": detail, "amount": amount, "updated_at": updated})
    outcomes = await db.execute(select(SupplierPayment.paid_date, SupplierPayment.number, SupplierPayment.method,
                                       SupplierPayment.bank, SupplierPayment.reference, SupplierPayment.amount, Supplier.name,
                                       SupplierPayment.updated_at)
                                .join(Supplier, Supplier.id == SupplierPayment.supplier_id)
                                .where(SupplierPayment.account_id == account.id, SupplierPayment.tenant_id == scope,
                                       SupplierPayment.is_cancelled.is_(False)))
    for day, number, method, bank, reference, amount, supplier, updated in outcomes:
        detail = f"{supplier} · {method}{f' · {bank}' if bank else ''}{f' · {reference}' if reference else ''}"
        events.append({"date": day, "order": number, "seq": 1, "kind": "outcome", "label": f"Pago PAG-{number:05d}",
                       "detail": detail, "amount": amount, "updated_at": updated})
    expenses = await db.execute(select(Expense.spent_date, Expense.number, Expense.category, Expense.description,
                                       Expense.amount, Expense.updated_at)
                                .where(Expense.account_id == account.id, Expense.tenant_id == scope, Expense.is_cancelled.is_(False)))
    for day, number, category, description, amount, updated in expenses:
        events.append({"date": day, "order": number, "seq": 2, "kind": "outcome",
                       "label": f"Gasto {receipt_label(number)}", "detail": f"{category} · {description}" if category else description,
                       "amount": amount, "updated_at": updated})
    refunds = await db.execute(select(Return.doc_date, Return.number, Return.refund_currency, Return.refund_amount,
                                      Return.notes, Customer.name)
                               .join(Customer, Customer.id == Return.customer_id)
                               .where(Return.account_id == account.id, Return.tenant_id == scope,
                                      Return.status == DocumentStatus.CONFIRMED, Return.refund_method == "cash"))
    for day, number, refund_currency, amount, notes, customer in refunds:
        events.append({"date": day, "order": number, "seq": 3, "kind": "outcome", "label": f"Reembolso NC-{number:05d}",
                       "detail": f"{customer} · {refund_currency}{f' · {notes}' if notes else ''}", "amount": amount, "updated_at": None})
    events.extend(await financing_events(db, account))
    events.sort(key=lambda event: (event["date"], event["seq"], event["order"]))
    today = business_today()  # el saldo «disponible» corta hoy: cobros y pagos futuros no cuentan todavía
    events = [event for event in events if event["date"] <= today]
    balance = account.opening_balance
    for event in events:
        balance += event["amount"] if event["kind"] == "income" else -event["amount"]
        event["balance"] = balance
    return {"movements": events[-limit:], "balance": balance}


async def register_expense(db: AsyncSession, tenant_id: UUID, account_id: UUID, spent_date: date, currency: str,
                           amount: Decimal, rate: Decimal, description: str, category: str | None = None,
                           attempt_id: str | None = None, attempt_payload: dict | None = None) -> Expense:
    await lock_tenant(db, tenant_id)  # primero el bloqueo: la cuenta no se desactiva a mitad de la operación
    if attempt_id is not None:  # la respuesta pudo perderse tras el commit: el mismo intento devuelve el gasto hecho
        existing = await db.scalar(select(Expense).where(Expense.tenant_id == tenant_id, Expense.attempt_id == attempt_id))
        if existing is not None:
            if dict(existing.attempt_payload or {}) != dict(attempt_payload or {}):
                raise ConflictExpenseError("Este intento de gasto ya registró otro gasto con datos distintos.")
            return existing
    account = await owned_account(db, tenant_id, account_id, for_expense=True)
    if not account.is_active:
        raise DocumentError(f"{account.name} está inactiva.")
    if account.currency != currency:
        raise DocumentError(f"{account.name} es en {account.currency}: no se gastan {currency} desde ahí.")
    amount_usd = usd_of(currency, amount, rate)
    number = (await db.scalar(select(func.max(Expense.number)).where(Expense.tenant_id == tenant_id)) or 0) + 1
    expense = Expense(tenant_id=tenant_id, number=number, account_id=account.id, spent_date=spent_date, currency=currency,
                      amount=amount, exchange_rate=rate, amount_usd=amount_usd, category=category, description=description,
                      attempt_id=attempt_id, attempt_payload=attempt_payload)
    db.add(expense)
    await db.flush()
    return expense


def editable_expense(expense: Expense, now: datetime) -> bool:
    return not expense.is_cancelled and now <= expense.created_at + EDIT_WINDOW


async def edit_expense(db: AsyncSession, expense: Expense, now: datetime, account_id: UUID, spent_date: date, currency: str,
                       amount: Decimal, rate: Decimal, description: str, category: str | None):
    await lock_tenant(db, expense.tenant_id)
    await db.refresh(expense)
    if not editable_expense(expense, now):
        raise DocumentError(f"{receipt_label(expense.number)} ya no se puede editar. Anúlalo y registra un gasto nuevo.")
    account = await owned_account(db, expense.tenant_id, account_id, for_expense=True)
    if not account.is_active:
        raise DocumentError(f"{account.name} está inactiva.")
    if account.currency != currency:
        raise DocumentError(f"{account.name} es en {account.currency}: no se gastan {currency} desde ahí.")
    expense.account_id, expense.spent_date, expense.currency, expense.amount = account.id, spent_date, currency, amount
    expense.exchange_rate, expense.amount_usd, expense.description, expense.category = rate, usd_of(currency, amount, rate), description, category
    expense.updated_at = now


async def cancel_expense(db: AsyncSession, expense: Expense):
    await lock_tenant(db, expense.tenant_id)
    await db.refresh(expense)
    if expense.is_cancelled:
        raise DocumentError(f"{receipt_label(expense.number)} ya está anulado.")
    expense.is_cancelled = True


async def day_book(db: AsyncSession, account: CashAccount, day: date) -> dict:
    """Lo que entró y salió de la cuenta en un día, con el saldo esperado al cierre: base del cierre de caja."""
    scope = account.tenant_id
    movements = []
    incomes = await db.execute(select(Payment.paid_date, Payment.number, Payment.method, Payment.bank, Payment.reference, Payment.amount)
                               .where(Payment.account_id == account.id, Payment.tenant_id == scope, Payment.is_cancelled.is_(False),
                                      Payment.paid_date == day))
    for paid_date, number, method, bank, reference, amount in incomes:
        movements.append({"date": paid_date, "order": number, "seq": 0, "kind": "income", "label": f"Cobro REC-{number:05d}",
                          "detail": f"{method}{f' · {bank}' if bank else ''}{f' · {reference}' if reference else ''}", "amount": amount})
    outcomes = await db.execute(select(SupplierPayment.paid_date, SupplierPayment.number, SupplierPayment.method,
                                       SupplierPayment.bank, SupplierPayment.reference, SupplierPayment.amount)
                                .where(SupplierPayment.account_id == account.id, SupplierPayment.tenant_id == scope,
                                       SupplierPayment.is_cancelled.is_(False), SupplierPayment.paid_date == day))
    for paid_date, number, method, bank, reference, amount in outcomes:
        movements.append({"date": paid_date, "order": number, "seq": 1, "kind": "outcome", "label": f"Pago PAG-{number:05d}",
                          "detail": f"{method}{f' · {bank}' if bank else ''}{f' · {reference}' if reference else ''}", "amount": amount})
    expenses = await db.execute(select(Expense.spent_date, Expense.number, Expense.category, Expense.description, Expense.amount)
                                .where(Expense.account_id == account.id, Expense.tenant_id == scope, Expense.is_cancelled.is_(False),
                                       Expense.spent_date == day))
    for spent_date, number, category, description, amount in expenses:
        movements.append({"date": spent_date, "order": number, "seq": 2, "kind": "outcome",
                          "label": f"Gasto {receipt_label(number)}", "detail": f"{category} · {description}" if category else description,
                          "amount": amount})
    refunds = await db.execute(select(Return.doc_date, Return.number, Return.refund_currency, Return.refund_amount, Return.notes)
                               .where(Return.account_id == account.id, Return.tenant_id == scope,
                                      Return.status == DocumentStatus.CONFIRMED, Return.refund_method == "cash",
                                      Return.doc_date == day))
    for refund_date, number, refund_currency, amount, notes in refunds:
        movements.append({"date": refund_date, "order": number, "seq": 3, "kind": "outcome", "label": f"Reembolso NC-{number:05d}",
                          "detail": f"{refund_currency}{f' · {notes}' if notes else ''}", "amount": amount})
    movements.extend(await financing_events(db, account, day))
    movements.sort(key=lambda event: (event["seq"], event["order"]))
    closing = await db.scalar(select(CashClosing).where(CashClosing.tenant_id == account.tenant_id,
                                                        CashClosing.account_id == account.id, CashClosing.closing_date == day))
    return {"date": day, "movements": movements, "expected_end": await balance_until(db, account, day),
            "closing": closing}


async def close_till(db: AsyncSession, tenant_id: UUID, account_id: UUID, day: date, counted: Decimal,
                     note: str | None = None) -> tuple[CashClosing, Decimal, bool]:
    """Cierra una caja de efectivo en una fecha. Un reintento con la misma fecha devuelve el cierre hecho,
    con los valores guardados: la diferencia histórica no cambia si luego entran movimientos retroactivos."""
    account = await db.get(CashAccount, account_id)
    if account is None or account.tenant_id != tenant_id:
        raise DocumentError("Cuenta no encontrada.")
    await lock_tenant(db, tenant_id)  # después del bloqueo se lee de nuevo: ni saldo inicial ni activa cambian a mitad
    await db.refresh(account)
    existing = await db.scalar(select(CashClosing).where(CashClosing.tenant_id == tenant_id,
                                                         CashClosing.account_id == account.id, CashClosing.closing_date == day))
    if existing is not None:
        return existing, existing.expected_amount, True
    if not account.is_active:
        raise DocumentError(f"{account.name} está inactiva.")
    if account.kind != "cash":
        raise DocumentError("Solo las cajas de efectivo se cierran por día. Los bancos se concilian con su estado.")
    expected = await balance_until(db, account, day)
    closing = CashClosing(tenant_id=tenant_id, account_id=account.id, closing_date=day, counted_amount=counted,
                          expected_amount=expected, note=note)
    db.add(closing)
    await db.flush()
    return closing, expected, False


async def closings(db: AsyncSession, tenant_id: UUID, account_id: UUID | None = None, limit: int = 60) -> list[CashClosing]:
    query = select(CashClosing).where(CashClosing.tenant_id == tenant_id)
    if account_id is not None:
        query = query.where(CashClosing.account_id == account_id)
    return list(await db.scalars(query.order_by(CashClosing.closing_date.desc()).limit(limit)))


def expense_data(expense: Expense) -> dict:
    return {"id": expense.id, "number": receipt_label(expense.number), "account_id": expense.account_id, "spent_date": expense.spent_date,
            "currency": expense.currency, "amount": expense.amount, "exchange_rate": expense.exchange_rate, "amount_usd": expense.amount_usd,
            "category": expense.category, "description": expense.description, "is_cancelled": expense.is_cancelled,
            "editable": editable_expense(expense, datetime.now(expense.created_at.tzinfo))}


if __name__ == "__main__":  # autoprueba de la elección de cuenta
    class FakeAccount:
        def __init__(self, name, kind):
            self.name, self.kind = name, kind

    usd = [FakeAccount("Caja USD", "cash")]
    mixed = [FakeAccount("Caja USD", "cash"), FakeAccount("Caja Bs", "cash"), FakeAccount("Banesco", "bank")]
    assert pick_account([], None) is None
    assert pick_account(usd, None).name == "Caja USD"                 # única caja: se elige sola
    assert pick_account(usd, "Zelle") is None                         # sin banco que coincida ni banco único
    assert pick_account(mixed, None) is None                          # dos cajas: ambigua
    assert pick_account(mixed, "Banesco").name == "Banesco"           # por nombre del banco
    assert pick_account(mixed, "banesco").name == "Banesco"           # sin distinguir mayúsculas
    assert pick_account(mixed, "Mercantil") is None                   # banco no nombrado: no se adivina
    only_bank = [FakeAccount("Banesco", "bank")]
    assert pick_account(only_bank, None) is None                      # sin banco no cae en un banco
    assert pick_account(only_bank, "Zelle") is None                   # único banco no atrae pagos ajenos
    print("ok")
