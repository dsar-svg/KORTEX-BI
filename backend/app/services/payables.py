"""Cuentas por pagar a proveedores: saldos de compras, pagos en USD/VES, anticipos y estado de cuenta.

Las lecturas financieras se construyen con una sola consulta SQL para no mezclar estados de transacciones concurrentes.
"""
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import delete, func, literal, or_, select, text, union_all
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (CashAccount, DocumentStatus, PaymentMethod, Purchase, PurchaseLine, Supplier, SupplierPayment,
                        SupplierPaymentAllocation, SupplierPaymentApplication)
from app.services.documents import DocumentError, lock_tenant
from app.services.purchases import label, purchase_totals
from app.services.receivables import (BUCKETS, CASH_METHOD, EDIT_WINDOW, bucket, cents, short_date, usd_of, ve)

ZERO = Decimal(0)


class MissingPurchaseError(DocumentError):
    pass


class ConflictPaymentError(DocumentError):
    pass


def receipt(payment: SupplierPayment) -> str:
    return f"PAG-{payment.number:05d}"


def canonical_payload(body, allocations: list[tuple[UUID, Decimal]] | None) -> dict:
    return {
        "supplier_id": str(body.supplier_id), "paid_date": body.paid_date.isoformat(), "currency": body.currency,
        "amount": str(cents(body.amount)), "exchange_rate": str(body.exchange_rate.quantize(Decimal("0.000001"))), "method": body.method,
        "bank": (body.bank or "").strip() or None, "reference": (body.reference or "").strip() or None,
        "notes": (body.notes or "").strip() or None,
        "account_id": None if body.account_id is None else str(body.account_id),
        "allocations": None if allocations is None else sorted([str(doc_id), str(cents(amount))] for doc_id, amount in allocations),
        "amount_usd": str(manual_usd(body.currency, body.amount, body.exchange_rate)),
    }


async def payables_snapshot(db: AsyncSession, tenant_id: UUID, today: date, supplier_id: UUID | None = None,
                            open_only: bool = True) -> tuple[list[dict], dict]:
    """Compras confirmadas con sus líneas, abonos y el total pagado del mes en una sola consulta (una fila aunque no haya compras)."""
    paid_sub = (select(SupplierPaymentAllocation.purchase_id, func.sum(SupplierPaymentAllocation.amount_usd).label("paid"))
                .group_by(SupplierPaymentAllocation.purchase_id).subquery())
    monthly = (select(func.coalesce(func.sum(SupplierPayment.amount_usd), 0).label("month_amount"),
                      func.count().label("month_count"))
               .where(SupplierPayment.tenant_id == tenant_id, SupplierPayment.is_cancelled.is_(False),
                      SupplierPayment.paid_date >= today.replace(day=1), SupplierPayment.paid_date <= today).cte("monthly"))
    query = (select(Purchase, Supplier.name.label("supplier_name"), PurchaseLine,
                    func.coalesce(paid_sub.c.paid, ZERO).label("paid"), monthly.c.month_amount, monthly.c.month_count)
             .select_from(monthly)
             .outerjoin(Purchase, (Purchase.tenant_id == tenant_id) & (Purchase.status == DocumentStatus.CONFIRMED))
             .outerjoin(Supplier, Supplier.id == Purchase.supplier_id)
             .outerjoin(PurchaseLine, PurchaseLine.purchase_id == Purchase.id)
             .outerjoin(paid_sub, paid_sub.c.purchase_id == Purchase.id))
    if supplier_id is not None:
        query = query.where(or_(Purchase.id.is_(None), Purchase.supplier_id == supplier_id))
    grouped: dict[UUID, dict] = {}
    month = {"amount_usd": ZERO, "count": 0}
    for purchase, supplier_name, line, paid, month_amount, month_count in await db.execute(query):
        month = {"amount_usd": month_amount, "count": month_count}
        if purchase is None:
            continue
        item = grouped.setdefault(purchase.id, {"purchase": purchase, "supplier": supplier_name, "lines": [], "paid": paid})
        if line is not None:
            item["lines"].append(line)
    rows = []
    for item in grouped.values():
        purchase = item["purchase"]
        total = purchase_totals(item["lines"], purchase.exchange_rate)["total"]
        balance = total - item["paid"]
        if open_only and balance <= 0:
            continue
        due = purchase.due_date or purchase.doc_date
        rows.append({"id": purchase.id, "number": label(purchase), "supplier_id": purchase.supplier_id,
                     "supplier": item["supplier"], "doc_date": purchase.doc_date, "due_date": due,
                     "payment_method": purchase.payment_method, "total": total, "paid": item["paid"], "balance": balance,
                     "days_overdue": max((today - due).days, 0), "bucket": bucket((today - due).days)})
    return sorted(rows, key=lambda row: (row["due_date"], row["number"])), month


async def plan_allocations(db: AsyncSession, tenant_id: UUID, supplier_id: UUID, today: date, amount_usd: Decimal,
                           allocations: list[tuple[UUID, Decimal]] | None) -> list[tuple[UUID, Decimal]]:
    pending, _ = await payables_snapshot(db, tenant_id, today, supplier_id)
    if allocations is not None and len({purchase_id for purchase_id, _ in allocations}) != len(allocations):
        raise DocumentError("Una compra aparece dos veces en el pago.")
    if allocations is None:
        allocations, left = [], amount_usd
        for row in pending:
            if left <= 0:
                break
            applied = min(left, row["balance"])
            allocations.append((row["id"], applied))
            left -= applied
    else:
        for purchase_id, _ in allocations:
            exists = await db.get(Purchase, purchase_id)
            if exists is None or exists.tenant_id != tenant_id:
                raise MissingPurchaseError("Compra no encontrada.")
    for purchase_id, applied in allocations:
        if purchase_id not in {row["id"] for row in pending}:
            raise DocumentError("Una de las compras ya está pagada, anulada o es de otro proveedor.")
        row = next(item for item in pending if item["id"] == purchase_id)
        if applied <= 0 or applied > row["balance"]:
            raise DocumentError(f"El abono a {row['number']} supera su saldo.")
    if sum((applied for _, applied in allocations), ZERO) > amount_usd:
        raise DocumentError("Lo aplicado supera el monto pagado.")
    return allocations


MAX_MONEY = Decimal("10000000000000000")


def manual_usd(currency: str, amount: Decimal, rate: Decimal) -> Decimal:
    value = usd_of(currency, amount, rate)
    if value <= 0:
        raise DocumentError("El equivalente en USD del pago redondea a cero; revisa el monto o la tasa.")
    if value >= MAX_MONEY:
        raise DocumentError("El equivalente en USD supera el máximo admitido (16 dígitos enteros).")
    return value


async def register_payment(db: AsyncSession, tenant_id: UUID, supplier_id: UUID, paid_date: date, today: date,
                           currency: str, amount: Decimal, rate: Decimal, method: str, reference: str | None = None,
                           notes: str | None = None, bank: str | None = None,
                           allocations: list[tuple[UUID, Decimal]] | None = None,
                           source_purchase_id: UUID | None = None, attempt_id: str | None = None,
                           attempt_payload: dict | None = None, amount_usd: Decimal | None = None,
                           account_id: UUID | None = None) -> SupplierPayment:
    await lock_tenant(db, tenant_id)
    if attempt_id is not None:
        existing = await db.scalar(select(SupplierPayment).where(
            SupplierPayment.tenant_id == tenant_id, SupplierPayment.attempt_id == attempt_id))
        if existing is not None:
            prior = dict(existing.attempt_payload or {})
            sent = dict(attempt_payload or {})
            prior.setdefault("account_id")  # intentos previos a Tesorería no llevan la clave: ausente equivale a None
            sent.setdefault("account_id")
            if prior != sent:
                raise ConflictPaymentError("Este intento de pago ya registró otro pago con datos distintos.")
            return existing
    if amount_usd is None:
        amount_usd = manual_usd(currency, amount, rate)
    from app.services.treasury import resolve_account  # import local: evita el ciclo con payables

    account = await resolve_account(db, tenant_id, currency, bank, account_id)
    allocations = await plan_allocations(db, tenant_id, supplier_id, today, amount_usd, allocations)
    await db.execute(text("select pg_advisory_xact_lock(hashtext(:key))"), {"key": f"pag:{tenant_id}"})
    number = (await db.scalar(select(func.max(SupplierPayment.number)).where(SupplierPayment.tenant_id == tenant_id)) or 0) + 1
    payment = SupplierPayment(tenant_id=tenant_id, number=number, supplier_id=supplier_id, paid_date=paid_date,
                              currency=currency, amount=amount, exchange_rate=rate, amount_usd=amount_usd, method=method,
                              reference=reference, notes=notes, bank=bank, source_purchase_id=source_purchase_id,
                              attempt_id=attempt_id, attempt_payload=attempt_payload,
                              account_id=None if account is None else account.id)
    db.add(payment)
    await db.flush()
    db.add_all(SupplierPaymentAllocation(payment_id=payment.id, purchase_id=purchase_id, amount_usd=applied)
               for purchase_id, applied in allocations)
    return payment


def edit_deadline(payment: SupplierPayment) -> datetime:
    return payment.created_at + EDIT_WINDOW


def editable(payment: SupplierPayment, now: datetime) -> bool:
    return not payment.is_cancelled and payment.source_purchase_id is None and now <= edit_deadline(payment)


async def edit_payment(db: AsyncSession, payment: SupplierPayment, now: datetime, today: date, supplier_id: UUID,
                       paid_date: date, currency: str, amount: Decimal, rate: Decimal, method: str,
                       reference: str | None, notes: str | None, bank: str | None,
                       allocations: list[tuple[UUID, Decimal]] | None, base_version: int, account_id: UUID | None = None):
    await lock_tenant(db, payment.tenant_id)
    await db.refresh(payment)
    if payment.version != base_version:
        raise ConflictPaymentError("El pago cambió mientras lo editabas (por ejemplo, se aplicó un anticipo). Recarga antes de guardar.")
    if not editable(payment, now):
        raise DocumentError(f"{receipt(payment)} ya no se puede editar. Anúlalo y registra un pago nuevo.")
    amount_usd = manual_usd(currency, amount, rate)
    from app.services.treasury import resolve_account  # import local: evita el ciclo con payables

    if account_id is not None:
        account = await resolve_account(db, payment.tenant_id, currency, bank, account_id)
        payment.account_id = None if account is None else account.id
    elif payment.account_id is not None:  # se conserva la asignación solo si sigue siendo compatible
        kept = await db.get(CashAccount, payment.account_id)
        if (kept is None or kept.tenant_id != payment.tenant_id or kept.currency != currency or not kept.is_active):
            payment.account_id = None
    await db.execute(delete(SupplierPaymentAllocation).where(SupplierPaymentAllocation.payment_id == payment.id))
    await db.flush()
    allocations = await plan_allocations(db, payment.tenant_id, supplier_id, today, amount_usd, allocations)
    payment.supplier_id, payment.paid_date, payment.currency, payment.amount = supplier_id, paid_date, currency, amount
    payment.exchange_rate, payment.amount_usd, payment.method = rate, amount_usd, method
    payment.reference, payment.notes, payment.bank, payment.updated_at = reference, notes, bank, now
    payment.version += 1
    db.add_all(SupplierPaymentAllocation(payment_id=payment.id, purchase_id=purchase_id, amount_usd=applied)
               for purchase_id, applied in allocations)


async def apply_credit(db: AsyncSession, payment: SupplierPayment, purchase_id: UUID, amount_usd: Decimal,
                       today: date, attempt_id: str):
    await lock_tenant(db, payment.tenant_id)
    await db.refresh(payment)
    payload = {"payment_id": str(payment.id), "purchase_id": str(purchase_id), "amount_usd": str(cents(amount_usd))}
    prior = await db.scalar(select(SupplierPaymentApplication).where(
        SupplierPaymentApplication.tenant_id == payment.tenant_id, SupplierPaymentApplication.attempt_id == attempt_id))
    if prior is not None:
        if prior.payload != payload:
            raise ConflictPaymentError("Esta aplicación ya registró otra operación con datos distintos.")
        return prior
    if payment.is_cancelled:
        raise DocumentError(f"{receipt(payment)} está anulado.")
    target = await db.get(Purchase, purchase_id)
    if target is None or target.tenant_id != payment.tenant_id:
        raise MissingPurchaseError("Compra no encontrada.")
    used = await db.scalar(select(func.coalesce(func.sum(SupplierPaymentAllocation.amount_usd), 0))
                           .where(SupplierPaymentAllocation.payment_id == payment.id))
    if amount_usd <= 0 or amount_usd > payment.amount_usd - used:
        raise DocumentError(f"{receipt(payment)} solo tiene {ve(payment.amount_usd - used)} USD sin aplicar.")
    (purchase_id, amount_usd), = await plan_allocations(db, payment.tenant_id, payment.supplier_id, today, amount_usd,
                                                        [(purchase_id, amount_usd)])
    current = await db.get(SupplierPaymentAllocation, (payment.id, purchase_id))
    if current:
        current.amount_usd += amount_usd
    else:
        db.add(SupplierPaymentAllocation(payment_id=payment.id, purchase_id=purchase_id, amount_usd=amount_usd))
    payment.version += 1
    application = SupplierPaymentApplication(tenant_id=payment.tenant_id, payment_id=payment.id, purchase_id=purchase_id,
                                             amount_usd=amount_usd, attempt_id=attempt_id, payload=payload)
    db.add(application)
    return application


async def cancel_payment(db: AsyncSession, payment: SupplierPayment):
    await lock_tenant(db, payment.tenant_id)
    await db.refresh(payment)
    if payment.is_cancelled:
        raise DocumentError(f"{receipt(payment)} ya está anulado.")
    await db.execute(delete(SupplierPaymentAllocation).where(SupplierPaymentAllocation.payment_id == payment.id))
    payment.is_cancelled = True
    payment.version += 1


async def release_purchase(db: AsyncSession, purchase: Purchase):
    """Al anular una compra: su pago automático se anula con ella; de un pago compartido solo se quita esta compra."""
    payments = list(await db.scalars(select(SupplierPayment).where(SupplierPayment.is_cancelled.is_(False), or_(
        SupplierPayment.source_purchase_id == purchase.id,
        SupplierPayment.id.in_(select(SupplierPaymentAllocation.payment_id).where(
            SupplierPaymentAllocation.purchase_id == purchase.id))))))
    for payment in payments:
        shared = await db.scalar(select(func.count()).select_from(SupplierPaymentAllocation).where(
            SupplierPaymentAllocation.payment_id == payment.id, SupplierPaymentAllocation.purchase_id != purchase.id))
        if payment.source_purchase_id == purchase.id and not shared:
            await cancel_payment(db, payment)
        else:
            await db.execute(delete(SupplierPaymentAllocation).where(
                SupplierPaymentAllocation.payment_id == payment.id, SupplierPaymentAllocation.purchase_id == purchase.id))
            payment.version += 1


async def statement(db: AsyncSession, tenant_id: UUID, supplier_id: UUID, today: date,
                    start: date | None = None, end: date | None = None) -> dict:
    """Estado de cuenta en una sola consulta (UNION ALL): compras y pagos, con saldo a favor de anticipos sin aplicar."""
    paid_sub = (select(SupplierPaymentAllocation.purchase_id, func.sum(SupplierPaymentAllocation.amount_usd).label("paid"))
                .group_by(SupplierPaymentAllocation.purchase_id).subquery())
    used_sub = (select(SupplierPaymentAllocation.payment_id, func.sum(SupplierPaymentAllocation.amount_usd).label("used"))
                .group_by(SupplierPaymentAllocation.payment_id).subquery())
    purchases = (select(literal("purchase").label("kind"), Purchase.id.label("id"), Purchase.doc_date.label("date"),
                        Purchase.due_date.label("due_date"), Purchase.number.label("number"),
                        PurchaseLine.quantity.label("quantity"), PurchaseLine.unit_price.label("unit_price"),
                        PurchaseLine.tax_rate.label("tax_rate"), func.coalesce(paid_sub.c.paid, ZERO).label("paid"),
                        literal(None).label("currency"), literal(None).label("method"), literal(None).label("bank"),
                        literal(None).label("reference"), literal(None).label("amount_usd"), literal(ZERO).label("unapplied"),
                        literal(False).label("is_cancelled"))
                 .join(Supplier, Supplier.id == Purchase.supplier_id)
                 .join(PurchaseLine, PurchaseLine.purchase_id == Purchase.id)
                 .outerjoin(paid_sub, paid_sub.c.purchase_id == Purchase.id)
                 .where(Purchase.tenant_id == tenant_id, Purchase.supplier_id == supplier_id,
                        Purchase.status == DocumentStatus.CONFIRMED))
    payments = (select(literal("payment").label("kind"), SupplierPayment.id.label("id"), SupplierPayment.paid_date.label("date"),
                       literal(None).label("due_date"), SupplierPayment.number.label("number"),
                       literal(None).label("quantity"), literal(None).label("unit_price"), literal(None).label("tax_rate"),
                       literal(ZERO).label("paid"), SupplierPayment.currency.label("currency"), SupplierPayment.method.label("method"),
                       SupplierPayment.bank.label("bank"), SupplierPayment.reference.label("reference"),
                       SupplierPayment.amount_usd.label("amount_usd"),
                       SupplierPayment.amount_usd - func.coalesce(used_sub.c.used, ZERO), SupplierPayment.is_cancelled.label("is_cancelled"))
                .outerjoin(used_sub, used_sub.c.payment_id == SupplierPayment.id)
                .where(SupplierPayment.tenant_id == tenant_id, SupplierPayment.supplier_id == supplier_id))
    combined = union_all(purchases, payments).subquery()
    raw = list(await db.execute(select(combined).order_by(combined.c.date, combined.c.kind, combined.c.number, combined.c.id)))
    grouped: dict[UUID, dict] = {}
    events = []
    unapplied = ZERO
    for row in raw:
        if row.kind == "purchase":
            item = grouped.setdefault(row.id, {"id": row.id, "date": row.date, "number": row.number, "due": row.due_date,
                                               "paid": row.paid, "lines": []})
            item["lines"].append(type("Line", (), {"quantity": row.quantity, "unit_price": row.unit_price,
                                                   "tax_rate": row.tax_rate})())
        else:
            if row.is_cancelled:
                continue
            unapplied += row.unapplied
            detail = f"{row.method}{f' · {row.bank}' if row.bank else ''}{f' · Ref. {row.reference}' if row.reference else ''}"
            events.append({"date": row.date, "seq": row.number, "kind_order": 1, "document": f"PAG-{row.number:05d}",
                           "kind": "payment", "detail": detail, "debit": ZERO, "credit": row.amount_usd, "purchase_id": None})
    open_total = ZERO
    for item in grouped.values():
        total = purchase_totals(item["lines"], Decimal(1))["total"]
        open_total += max(total - item["paid"], ZERO)
        events.append({"date": item["date"], "seq": item["number"], "kind_order": 0,
                       "document": f"COM-{item['number']:05d}", "kind": "invoice",
                       "detail": f"Vence {short_date(item['due'] or item['date'])}", "debit": total, "credit": ZERO,
                       "purchase_id": item["id"]})
    events.sort(key=lambda event: (event["date"], event["kind_order"], event["seq"]))
    running = ZERO
    for event in events:
        running += event["debit"] - event["credit"]
        event["balance"] = running
    current_balance = running
    opening = ZERO
    if start or end:
        visible = []
        for event in events:
            if start and event["date"] < start:
                opening += event["debit"] - event["credit"]
                continue
            if end and event["date"] > end:
                continue
            visible.append(event)
        running = opening
        for event in visible:
            running += event["debit"] - event["credit"]
            event["balance"] = running
        events = visible
    return {"events": events, "opening": opening, "balance": open_total - unapplied, "range_balance": running,
            "current_balance": current_balance, "open_total": open_total, "unapplied": unapplied}


if __name__ == "__main__":
    assert cents(Decimal("1") / Decimal(1000)) == Decimal("0.00")
    try:
        manual_usd("VES", Decimal("1"), Decimal(1000))
        raise AssertionError("debería rechazar USD 0")
    except DocumentError:
        pass
    assert manual_usd("VES", Decimal("937.35"), Decimal("937.3539")) == Decimal("1.00")
    print("ok")
