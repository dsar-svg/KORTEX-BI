from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, select

from app.models import CashAccount, FinancedInstallment, FinancedSale, Purchase, SalesDocument
from app.services import receivables, payables, treasury
from app.services.exchange_rates import RateBook
from app.services.deposits import expected_commissions
from app.models import FinancePayable, FinancePosition, InvoiceReceipt
from app.models import UnifiedInvoice as Invoice


async def collection_timing(db, period, today):
    receipts = select(
        InvoiceReceipt.paid_date, InvoiceReceipt.amount, Invoice.invoice_date,
        func.lag(InvoiceReceipt.paid_date).over(
            partition_by=InvoiceReceipt.invoice_id, order_by=InvoiceReceipt.paid_date,
        ).label("previous"),
    ).join(Invoice, (Invoice.id == InvoiceReceipt.invoice_id) & (Invoice.tenant_id == InvoiceReceipt.tenant_id)
           ).where(*period, InvoiceReceipt.paid_date <= today).subquery()
    elapsed = func.greatest(0, receipts.c.paid_date - receipts.c.invoice_date)
    gap, weighted, count = (await db.execute(select(
        func.avg(receipts.c.paid_date - receipts.c.previous),
        func.sum(elapsed * receipts.c.amount) / func.nullif(func.sum(receipts.c.amount), 0),
        func.count(receipts.c.previous),
    ))).one()
    return {"average_installment_gap": gap, "weighted_receipt_days": weighted, "installment_interval_count": count}


def weekly_projection(today: date, days: int, delay: int, opening: Decimal | None,
                      receivables: dict[date, Decimal], payables: dict[date, Decimal] | None):
    last = today + timedelta(days=days - 1)
    incoming = {}
    outgoing = {}
    for due, amount in receivables.items():
        expected = due + timedelta(days=delay)
        if today <= due and expected <= last:
            week = (expected - today).days // 7
            incoming[week] = incoming.get(week, Decimal(0)) + amount
    for due, amount in (payables or {}).items():
        if due > last:
            continue
        week = max(0, (due - today).days // 7)
        outgoing[week] = outgoing.get(week, Decimal(0)) + amount
    balance = opening if payables is not None else None
    weeks = []
    for index, offset in enumerate(range(0, days, 7)):
        start = today + timedelta(days=offset)
        receipts = incoming.get(index, Decimal(0))
        payments = outgoing.get(index, Decimal(0)) if payables is not None else None
        if balance is not None and payments is not None:
            balance += receipts - payments
        weeks.append({"start": start, "end": min(last, start + timedelta(days=6)),
                      "receipts": receipts, "payments": payments, "balance": balance})
    return weeks


async def cash_plan(db, tenant, company_id, today, days, delay):
    position = await db.get(FinancePosition, (tenant.id, company_id))
    if position is None:
        return {"currency": tenant.base_currency, "has_snapshot": False}
    last = today + timedelta(days=days - 1)
    outstanding = dict((await db.execute(select(Invoice.due_date, func.sum(Invoice.amount_due)).where(
        Invoice.tenant_id == tenant.id, Invoice.erp_company_id == company_id, Invoice.amount_due > 0,
        Invoice.invoice_date <= today, Invoice.due_date <= last,
    ).group_by(Invoice.due_date))).all())
    payables = None
    if position.payables_available:
        payables = dict((await db.execute(select(FinancePayable.due_date, FinancePayable.amount_due).where(
            FinancePayable.tenant_id == tenant.id, FinancePayable.erp_company_id == company_id, FinancePayable.due_date <= last,
        ))).all())
    weeks = weekly_projection(today, days, delay, position.cash_balance, outstanding, payables)
    return {"currency": tenant.base_currency, "has_snapshot": True, "opening_balance": position.cash_balance,
            "overdue_receivables": sum(amount for day, amount in outstanding.items() if day < today),
            "payables_available": payables is not None, "weeks": weeks}


async def has_operations(db, tenant_id):
    return await db.scalar(select(
        select(CashAccount.id).where(CashAccount.tenant_id == tenant_id, CashAccount.is_active).exists()
        | select(SalesDocument.id).where(SalesDocument.tenant_id == tenant_id).exists()
        | select(Purchase.id).where(Purchase.tenant_id == tenant_id).exists()
        | select(FinancedSale.id).where(FinancedSale.tenant_id == tenant_id).exists()
    ))


async def operations_plan(db, tenant_id, today, days, delay):
    accounts = list(await db.scalars(select(CashAccount).where(
        CashAccount.tenant_id == tenant_id, CashAccount.is_active)))
    balances = defaultdict(Decimal)
    for account in accounts:
        balances[account.currency] += await treasury.balance_until(db, account, today)
    rate = (await RateBook.load(db)).get("bcv", today) if balances["VES"] else None
    opening = None
    if accounts and (not balances["VES"] or rate):
        opening = balances["USD"] + ((balances["VES"] / rate).quantize(Decimal("0.01")) if rate else 0)

    incoming = defaultdict(Decimal)
    outgoing = defaultdict(Decimal)
    for row in await receivables.invoices(db, tenant_id, today):
        if row["doc_date"] <= today:
            incoming[row["due_date"]] += row["balance"]
    purchases, _ = await payables.payables_snapshot(db, tenant_id, today)
    for row in purchases:
        if row["doc_date"] <= today:
            outgoing[row["due_date"]] += row["balance"]

    installments = (await db.execute(select(FinancedInstallment, FinancedSale)
        .join(FinancedSale, FinancedSale.id == FinancedInstallment.sale_id).where(
            FinancedSale.tenant_id == tenant_id, FinancedSale.sale_date <= today,
            FinancedInstallment.due_date < today + timedelta(days=days),
            FinancedInstallment.paid_date.is_(None), FinancedInstallment.deposit_id.is_(None),
        ))).all()
    commissions = await expected_commissions(db, installments)
    overdue = sum((amount for due, amount in incoming.items() if due < today), Decimal(0))
    overdue_financed = Decimal(0)
    for item, _ in installments:
        if item.due_date < today:
            overdue_financed += item.amount_usd
        else:
            incoming[item.due_date] += item.amount_usd - commissions[item.id]
    for due in incoming:
        incoming[due] = incoming[due].quantize(Decimal("0.01"))
    return {"source": "operations", "currency": "USD", "has_snapshot": True,
            "opening_balance": opening, "bcv_rate": rate, "missing_rate": bool(balances["VES"] and not rate),
            "overdue_receivables": overdue, "overdue_financed": overdue_financed, "payables_available": True,
            "weeks": weekly_projection(today, days, delay, opening, incoming, outgoing)}
