"""Cuentas por cobrar: saldo de cada nota de entrega, cobros en USD o Bs, antigüedad y estado de cuenta."""
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

from sqlalchemy import delete, func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (CashAccount, Customer, DocumentKind, DocumentStatus, Payment, PaymentAllocation, PaymentMethod, Return,
                        ReturnAllocation, SalesDocument, SalesDocumentLine)
from app.services.documents import DocumentError, label, lock_tenant, totals

ZERO = Decimal(0)
CENT = Decimal("0.01")
CASH_METHOD = "Contado"
EDIT_WINDOW = timedelta(hours=72)  # después solo se puede anular, para que el registro no cambie a escondidas
BUCKETS = ("Por vencer", "1–30 días", "31–60 días", "61–90 días", "+90 días")


def cents(value: Decimal) -> Decimal:
    return value.quantize(CENT, ROUND_HALF_UP)


def ve(value: Decimal, places: int = 2) -> str:
    return f"{value:,.{places}f}".translate(str.maketrans(",.", ".,"))


def receipt(payment: Payment) -> str:
    return f"REC-{payment.number:05d}"


MONTHS = ("ene.", "feb.", "mar.", "abr.", "may.", "jun.", "jul.", "ago.", "sept.", "oct.", "nov.", "dic.")


def short_date(day: date) -> str:
    """Igual que las fechas de la pantalla («15 oct. 2026»), para no mezclar formatos en el estado de cuenta."""
    return f"{day.day} {MONTHS[day.month - 1]} {day.year}"


def bucket(days: int) -> str:
    return BUCKETS[0] if days <= 0 else BUCKETS[1] if days <= 30 else BUCKETS[2] if days <= 60 else BUCKETS[3] if days <= 90 else BUCKETS[4]


async def invoices(db: AsyncSession, tenant_id: UUID, today: date, customer_id: UUID | None = None, open_only: bool = True) -> list[dict]:
    """Notas de entrega confirmadas a contado o crédito. Las financiadas las cobra la financiadora."""
    query = select(SalesDocument, Customer.name).join(Customer, Customer.id == SalesDocument.customer_id).where(
        SalesDocument.tenant_id == tenant_id, SalesDocument.kind == DocumentKind.INVOICE,
        SalesDocument.status == DocumentStatus.CONFIRMED, SalesDocument.payment_method != PaymentMethod.FINANCED)
    if customer_id:
        query = query.where(SalesDocument.customer_id == customer_id)
    documents = list(await db.execute(query))
    if not documents:
        return []
    ids = [document.id for document, _ in documents]
    batches = [ids[i:i + 5000] for i in range(0, len(ids), 5000)]  # asyncpg admite hasta 32.767 parámetros
    lines = defaultdict(list)
    paid, returned, used_elsewhere, refunded, received_credit = {}, {}, {}, {}, {}
    for batch in batches:
        for line in await db.scalars(select(SalesDocumentLine).where(SalesDocumentLine.document_id.in_(batch))):
            lines[line.document_id].append(line)
        for target, value in (await db.execute(select(PaymentAllocation.document_id, func.sum(PaymentAllocation.amount_usd))
                                               .where(PaymentAllocation.document_id.in_(batch)).group_by(PaymentAllocation.document_id))):
            paid[target] = value
        for target, value in (await db.execute(select(Return.invoice_id, func.sum(Return.total))
                                               .where(Return.tenant_id == tenant_id, Return.invoice_id.in_(batch),
                                                      Return.status == DocumentStatus.CONFIRMED).group_by(Return.invoice_id))):
            returned[target] = value
        for target, value in (await db.execute(select(Return.invoice_id, func.sum(ReturnAllocation.amount_usd))
                                               .join(ReturnAllocation, ReturnAllocation.return_id == Return.id)
                                               .where(Return.tenant_id == tenant_id, Return.invoice_id.in_(batch),
                                                      Return.status == DocumentStatus.CONFIRMED).group_by(Return.invoice_id))):
            used_elsewhere[target] = value
        for target, value in (await db.execute(select(Return.invoice_id, func.sum(Return.refunded_usd))
                                               .where(Return.tenant_id == tenant_id, Return.invoice_id.in_(batch),
                                                      Return.status == DocumentStatus.CONFIRMED).group_by(Return.invoice_id))):
            refunded[target] = value
        for target, value in (await db.execute(select(ReturnAllocation.document_id, func.sum(ReturnAllocation.amount_usd))
                                               .where(ReturnAllocation.document_id.in_(batch)).group_by(ReturnAllocation.document_id))):
            received_credit[target] = value
    rows = []
    for document, customer in documents:
        total = totals(lines[document.id], document.igtf_applies, document.exchange_rate, document.igtf_base)["total"]
        # el saldo a favor deja de estar pendiente cuando se reembolsa en caja (+ refunded) o se aplica a otra nota (+ used_elsewhere)
        balance = (total - paid.get(document.id, ZERO) - returned.get(document.id, ZERO) + refunded.get(document.id, ZERO)
                   + used_elsewhere.get(document.id, ZERO) - received_credit.get(document.id, ZERO))
        if open_only and balance <= 0:
            continue
        due = document.due_date or document.doc_date
        rows.append({"id": document.id, "number": label(document), "customer_id": document.customer_id, "customer": customer,
                     "doc_date": document.doc_date, "due_date": due, "payment_method": document.payment_method,
                     "total": total, "paid": paid.get(document.id, ZERO), "returned": returned.get(document.id, ZERO), "balance": balance,
                     "days_overdue": max((today - due).days, 0), "bucket": bucket((today - due).days)})
    return sorted(rows, key=lambda row: (row["due_date"], row["number"]))


def aging(rows: list[dict]) -> dict:
    customers = {}
    for row in rows:
        item = customers.setdefault(row["customer_id"], {"customer_id": row["customer_id"], "customer": row["customer"],
                                                         "balance": ZERO, "invoices": 0, **{name: ZERO for name in BUCKETS}})
        item["balance"] += row["balance"]
        item["invoices"] += 1
        item[row["bucket"]] += row["balance"]
    listing = sorted(customers.values(), key=lambda item: item["balance"], reverse=True)
    return {"customers": listing, "totals": {name: sum((item[name] for item in listing), ZERO) for name in (*BUCKETS, "balance")}}


async def plan_allocations(db: AsyncSession, tenant_id: UUID, customer_id: UUID, today: date, amount_usd: Decimal,
                           allocations: list[tuple[UUID, Decimal]] | None) -> list[tuple[UUID, Decimal]]:
    """Valida los abonos. Sin `allocations`, paga primero lo que vence antes. Lo que sobra queda a favor del cliente."""
    pending = {row["id"]: row for row in await invoices(db, tenant_id, today, customer_id)}
    if allocations is not None and len({document_id for document_id, _ in allocations}) != len(allocations):
        raise DocumentError("Una nota aparece dos veces en el cobro.")
    if allocations is None:
        allocations, left = [], amount_usd
        for row in pending.values():
            if left <= 0:
                break
            applied = min(left, row["balance"])
            allocations.append((row["id"], applied))
            left -= applied
    for document_id, applied in allocations:
        if document_id not in pending:
            raise DocumentError("Una de las notas ya está pagada o no es de este cliente.")
        if applied <= 0 or applied > pending[document_id]["balance"]:
            raise DocumentError(f"El abono a {pending[document_id]['number']} supera su saldo.")
    if sum((applied for _, applied in allocations), ZERO) > amount_usd:
        raise DocumentError("Lo aplicado supera el monto cobrado.")
    return allocations


def usd_of(currency: str, amount: Decimal, rate: Decimal) -> Decimal:
    if amount <= 0 or rate <= 0:
        raise DocumentError("El monto y la tasa deben ser mayores que cero.")
    value = cents(amount if currency == "USD" else amount / rate)
    if value >= Decimal("1e16"):
        raise DocumentError("El equivalente en USD supera el máximo admitido (16 dígitos enteros).")
    return value


async def register_payment(db: AsyncSession, tenant_id: UUID, customer_id: UUID, paid_date: date, today: date, currency: str,
                           amount: Decimal, rate: Decimal, method: str, reference: str | None = None, notes: str | None = None,
                           bank: str | None = None, allocations: list[tuple[UUID, Decimal]] | None = None,
                           source_document_id: UUID | None = None, account_id: UUID | None = None, *,
                           till_usd: Decimal | None = None) -> Payment:
    amount_usd = usd_of(currency, amount, rate)
    if till_usd is not None:
        # La caja redondea los Bs acumulados y ajusta el último abono por la tolerancia del total.
        # Guardar el mismo equivalente en recibo y abono evita saldo a favor por redondeo.
        if source_document_id is None or allocations != [(source_document_id, till_usd)] or abs(till_usd - amount_usd) > 2 * CENT:
            raise DocumentError("El abono de caja no corresponde al importe cobrado.")
        amount_usd = till_usd
    await lock_tenant(db, tenant_id)  # los saldos se leen ya bloqueados: dos cobros no pagan dos veces la misma nota
    from app.services.treasury import resolve_account  # import local: evita el ciclo con receivables

    account = await resolve_account(db, tenant_id, currency, bank, account_id)
    allocations = await plan_allocations(db, tenant_id, customer_id, today, amount_usd, allocations)
    await db.execute(text("select pg_advisory_xact_lock(hashtext(:key))"), {"key": f"pay:{tenant_id}"})
    number = (await db.scalar(select(func.max(Payment.number)).where(Payment.tenant_id == tenant_id)) or 0) + 1
    payment = Payment(tenant_id=tenant_id, number=number, customer_id=customer_id, paid_date=paid_date, currency=currency,
                      amount=amount, exchange_rate=rate, amount_usd=amount_usd, method=method, reference=reference, notes=notes, bank=bank,
                      source_document_id=source_document_id, account_id=None if account is None else account.id)
    db.add(payment)
    await db.flush()
    db.add_all(PaymentAllocation(payment_id=payment.id, document_id=document_id, amount_usd=applied)
               for document_id, applied in allocations)
    return payment


def edit_deadline(payment: Payment) -> datetime:
    return payment.created_at + EDIT_WINDOW


def editable(payment: Payment, now: datetime) -> bool:
    return (not payment.is_cancelled and payment.method != CASH_METHOD and payment.source_document_id is None
            and now <= edit_deadline(payment))


async def edit_payment(db: AsyncSession, payment: Payment, now: datetime, today: date, customer_id: UUID, paid_date: date,
                       currency: str, amount: Decimal, rate: Decimal, method: str, reference: str | None, notes: str | None,
                       bank: str | None, allocations: list[tuple[UUID, Decimal]] | None, account_id: UUID | None = None):
    """Corrige un cobro reciente: se quitan sus abonos y se vuelven a aplicar con los datos nuevos."""
    await lock_tenant(db, payment.tenant_id)
    await db.refresh(payment)
    if not editable(payment, now):
        raise DocumentError(f"{receipt(payment)} ya no se puede editar. Anúlalo y registra un cobro nuevo.")
    amount_usd = usd_of(currency, amount, rate)
    from app.services.treasury import resolve_account  # import local: evita el ciclo con receivables

    if account_id is not None:
        account = await resolve_account(db, payment.tenant_id, currency, bank, account_id)
        payment.account_id = None if account is None else account.id
    elif payment.account_id is not None:  # se conserva la asignación solo si sigue siendo compatible
        kept = await db.get(CashAccount, payment.account_id)
        if (kept is None or kept.tenant_id != payment.tenant_id or kept.currency != currency or not kept.is_active):
            payment.account_id = None
    from app.services.returns import ensure_credit_backed  # import local: evita el ciclo con returns

    unchanged_terms = (amount_usd == payment.amount_usd and currency == payment.currency and customer_id == payment.customer_id)
    if not unchanged_terms:
        for invoice_id in [row[0] for row in await db.execute(
                select(PaymentAllocation.document_id).where(PaymentAllocation.payment_id == payment.id))]:
            await ensure_credit_backed(db, invoice_id, exclude_payment_id=payment.id)
    if unchanged_terms and allocations is None:  # editar solo referencia/notas conserva los abonos ya hechos
        payment.reference, payment.notes, payment.bank, payment.updated_at = reference, notes, bank, now
        return
    await db.execute(delete(PaymentAllocation).where(PaymentAllocation.payment_id == payment.id))
    await db.flush()
    allocations = await plan_allocations(db, payment.tenant_id, customer_id, today, amount_usd, allocations)
    payment.customer_id, payment.paid_date, payment.currency, payment.amount = customer_id, paid_date, currency, amount
    payment.exchange_rate, payment.amount_usd, payment.method = rate, amount_usd, method
    payment.reference, payment.notes, payment.bank, payment.updated_at = reference, notes, bank, now
    db.add_all(PaymentAllocation(payment_id=payment.id, document_id=document_id, amount_usd=applied)
               for document_id, applied in allocations)


async def apply_credit(db: AsyncSession, payment: Payment, document_id: UUID, amount_usd: Decimal, today: date):
    """Aplica a una nota el saldo que un cobro dejó a favor del cliente. No cambia el cobro: por eso no tiene plazo."""
    await lock_tenant(db, payment.tenant_id)
    await db.refresh(payment)
    if payment.is_cancelled:
        raise DocumentError(f"{receipt(payment)} está anulado.")
    used = await db.scalar(select(func.coalesce(func.sum(PaymentAllocation.amount_usd), 0)).where(PaymentAllocation.payment_id == payment.id))
    if amount_usd <= 0 or amount_usd > payment.amount_usd - used:
        raise DocumentError(f"{receipt(payment)} solo tiene {ve(payment.amount_usd - used)} USD sin aplicar.")
    (document_id, amount_usd), = await plan_allocations(db, payment.tenant_id, payment.customer_id, today, amount_usd,
                                                        [(document_id, amount_usd)])
    current = await db.get(PaymentAllocation, (payment.id, document_id))
    if current:
        current.amount_usd += amount_usd
    else:
        db.add(PaymentAllocation(payment_id=payment.id, document_id=document_id, amount_usd=amount_usd))


async def cancel_payment(db: AsyncSession, payment: Payment):
    await lock_tenant(db, payment.tenant_id)
    await db.refresh(payment)
    if payment.is_cancelled:
        raise DocumentError(f"{receipt(payment)} ya está anulado.")
    from app.services.returns import ensure_credit_backed  # import local: evita el ciclo con returns

    old_invoices = [row[0] for row in await db.execute(select(PaymentAllocation.document_id).where(PaymentAllocation.payment_id == payment.id))]
    for invoice_id in old_invoices:
        await ensure_credit_backed(db, invoice_id, exclude_payment_id=payment.id)
    await db.execute(delete(PaymentAllocation).where(PaymentAllocation.payment_id == payment.id))
    payment.is_cancelled = True


def till_note(document: SalesDocument) -> str:
    """Marca del cobro que la venta rápida registra junto con su nota."""
    return f"Venta rápida {label(document)}"


async def release_invoice(db: AsyncSession, document: SalesDocument):
    """Antes de anular una nota: su cobro automático (contado o venta rápida) se anula con ella; de cualquier otro cobro
    solo se quita lo aplicado a esta nota, que queda a favor del cliente."""
    payments = list(await db.scalars(select(Payment).where(Payment.is_cancelled.is_(False), or_(
        Payment.source_document_id == document.id,
        Payment.id.in_(select(PaymentAllocation.payment_id).where(PaymentAllocation.document_id == document.id))))))
    for payment in payments:
        shared = await db.scalar(select(func.count()).select_from(PaymentAllocation).where(
            PaymentAllocation.payment_id == payment.id, PaymentAllocation.document_id != document.id))
        if payment.source_document_id == document.id and not shared:
            await cancel_payment(db, payment)
        else:
            await db.execute(delete(PaymentAllocation).where(PaymentAllocation.payment_id == payment.id,
                                                             PaymentAllocation.document_id == document.id))


async def statement(db: AsyncSession, tenant_id: UUID, customer_id: UUID, today: date) -> dict:
    rows = await invoices(db, tenant_id, today, customer_id, open_only=False)
    payments = list(await db.scalars(select(Payment).where(Payment.tenant_id == tenant_id, Payment.customer_id == customer_id,
                                                          Payment.is_cancelled.is_(False))))
    events = [{"date": row["doc_date"], "document": row["number"], "kind": "invoice", "detail": f"Vence {short_date(row['due_date'])}",
               "debit": row["total"], "credit": ZERO} for row in rows]
    events += [{"date": item.paid_date, "document": receipt(item), "kind": "payment",
                "detail": f"{item.method}{f' · {item.bank}' if item.bank else ''}{f' · {item.reference}' if item.reference else ''}"
                          f"{'' if item.currency == 'USD' else f' · Bs {ve(item.amount)} a {ve(item.exchange_rate, 4)}'}",
                "debit": ZERO, "credit": item.amount_usd} for item in payments]
    returns = list(await db.scalars(select(Return).where(Return.tenant_id == tenant_id, Return.customer_id == customer_id,
                                                         Return.status == DocumentStatus.CONFIRMED)))
    for item in returns:
        code = f"NC-{item.number:05d}"
        events.append({"date": item.doc_date, "document": code, "kind": "return",
                       "detail": f"Devolución de nota{'' if item.refund_method == 'cash' else ' · saldo a favor'}",
                       "debit": ZERO, "credit": item.total})
        if item.refunded_usd > 0:
            events.append({"date": item.doc_date, "document": code, "kind": "refund",
                           "detail": "Reembolso de devolución entregado al cliente", "debit": item.refunded_usd, "credit": ZERO})
        for allocation in await db.scalars(select(ReturnAllocation).where(ReturnAllocation.return_id == item.id)):
            target = await db.get(SalesDocument, allocation.document_id)
            target_label = label(target) if target else "otra nota"
            events.append({"date": allocation.created_at.date(), "document": code, "kind": "allocation",
                           "detail": f"Crédito de devolución aplicado a {target_label}", "debit": allocation.amount_usd, "credit": ZERO})
    # contrapartida del crédito recibido: el traslado entre notas del mismo cliente suma cero en el saldo global
    invoice_ids = [row["id"] for row in rows]
    if invoice_ids:
        for allocation in await db.scalars(select(ReturnAllocation).where(ReturnAllocation.document_id.in_(invoice_ids))):
            source = await db.get(Return, allocation.return_id)
            target = await db.get(SalesDocument, allocation.document_id)
            if source is not None and source.status == DocumentStatus.CONFIRMED and target is not None:
                events.append({"date": allocation.created_at.date(), "document": f"NC-{source.number:05d}", "kind": "allocation_in",
                               "detail": f"Crédito aplicado a {label(target)}", "debit": ZERO, "credit": allocation.amount_usd})
    events.sort(key=lambda event: (event["date"], event["kind"] == "payment", event["document"]))
    balance = ZERO
    for event in events:
        balance += event["debit"] - event["credit"]
        event["balance"] = balance
    return {"events": events, "balance": balance, "open": [row for row in rows if row["balance"] > 0],
            "credit": max(-balance, ZERO)}


if __name__ == "__main__":  # autoprueba de la antigüedad
    assert [bucket(days) for days in (-3, 0, 1, 30, 31, 90, 91)] == [BUCKETS[0], BUCKETS[0], BUCKETS[1], BUCKETS[1], BUCKETS[2], BUCKETS[3], BUCKETS[4]]
    result = aging([{"customer_id": 1, "customer": "A", "balance": Decimal(10), "bucket": BUCKETS[1]},
                    {"customer_id": 1, "customer": "A", "balance": Decimal(5), "bucket": BUCKETS[4]},
                    {"customer_id": 2, "customer": "B", "balance": Decimal(20), "bucket": BUCKETS[0]}])
    assert result["customers"][0]["customer"] == "B" and result["customers"][1]["balance"] == 15 and result["totals"]["balance"] == 35
    print("ok")
