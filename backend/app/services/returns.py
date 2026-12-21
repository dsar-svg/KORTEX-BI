"""Devoluciones de clientes: notas de crédito parciales (NC-00001) sobre notas de entrega confirmadas.

Al confirmarse: repone la existencia (en promedio entra al costo vigente; en FIFO/LIFO crea una capa
al costo original de la línea), reduce el saldo de la nota en CxC y, si había sobrepago, genera un saldo
a favor que sale de Tesorería (reembolso) o se aplica a otras notas del cliente. Anular revierte ambos.
"""
from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (DocumentKind, DocumentStatus, InventoryLayer, PaymentAllocation, PaymentMethod, Product, Return,
                        ReturnAllocation, ReturnAttempt, ReturnLine, SalesDocument, SalesDocumentLine)
from app.services.documents import (DocumentError, add_layer, doc_totals, label, lines_of, lock_tenant, money, move_stock, refresh_layer_cost,
                                    tenant_valuation, totals)
from app.services.receivables import usd_of
from app.services.treasury import resolve_account

ZERO = Decimal(0)


class ConflictReturnError(DocumentError):
    """El mismo intento ya registró otra devolución o aplicación con datos distintos."""


def return_label(item: Return) -> str:
    return f"NC-{item.number:05d}"


def credit_delta(before: Decimal, after: Decimal) -> Decimal:
    """Cuánto crece el saldo a favor (saldo negativo) al pasar de `before` a `after`.
    Una nota con deuda positiva reduce deuda hasta cruzar cero; solo lo que cruza cero es saldo a favor."""
    return max(-after, ZERO) - max(-before, ZERO)


def cumulative_amounts(new_quantities: dict[UUID, Decimal], original_lines: list[SalesDocumentLine], prior_quantities: dict[UUID, Decimal],
                       prior_totals: dict[str, Decimal], original_totals: dict[str, Decimal]) -> dict[str, Decimal]:
    """Componentes de esta devolución como diferencia entre acumulados redondeados y lo ya devuelto:
    así las devoluciones parciales suman exactamente el total de la nota, sin centavos de deriva."""
    cum_net = ZERO
    cum_tax = ZERO
    for line in original_lines:
        qty = prior_quantities.get(line.id, ZERO) + new_quantities.get(line.id, ZERO)
        net = qty * line.unit_price * (1 - line.discount_pct / 100)
        cum_net += net
        cum_tax += net * line.tax_rate / 100
    rounded_net, rounded_tax = money(cum_net), money(cum_tax)
    subtotal = rounded_net - prior_totals["subtotal"]
    tax = rounded_tax - prior_totals["tax"]
    original_base = original_totals["subtotal"] + original_totals["tax"]
    cum_igtf = money(original_totals["igtf"] * (rounded_net + rounded_tax) / original_base) if original_base > 0 else ZERO
    igtf = cum_igtf - prior_totals["igtf"]
    # El ajuste de redondeo se distribuye según la parte devuelta de la base neta y descuenta lo ya devuelto de verdad.
    original_net = original_totals["subtotal"]
    original_rounding = original_totals.get("cash_rounding", ZERO)
    if original_net > 0 and original_rounding:
        cum_rounding = money(original_rounding * (rounded_net / original_net))
        if "rounding" not in prior_totals:
            prior_totals["rounding"] = money(original_rounding * (prior_totals["subtotal"] / original_net))
        rounding = cum_rounding - prior_totals["rounding"]
        if all(prior_quantities.get(line.id, ZERO) + new_quantities.get(line.id, ZERO) >= line.quantity for line in original_lines):
            rounding = original_rounding - prior_totals["rounding"]
    else:
        rounding = ZERO
    total = subtotal + tax + igtf + rounding
    if total < ZERO:
        # Notas con devoluciones parciales de la versión anterior (reservaban el ajuste para el final):
        # el ajuste pendiente se descarta antes que generar una nota de crédito negativa.
        rounding = -(subtotal + tax + igtf)
        total = ZERO
    return {"subtotal": subtotal, "tax": tax, "igtf": igtf, "total": total}


async def check_attempt(db: AsyncSession, tenant_id: UUID, attempt_id: str, payload: dict) -> bool:
    """True si el intento ya se registró antes (reintento). Guarda el intento nuevo de forma durable:
    no se sobrescribe con aplicaciones posteriores ni desaparece al desaplicar."""
    existing = await db.scalar(select(ReturnAttempt).where(ReturnAttempt.tenant_id == tenant_id,
                                                           ReturnAttempt.attempt_id == attempt_id))
    if existing is not None:
        if dict(existing.payload) != dict(payload):
            raise ConflictReturnError("Este intento ya registró otra operación con datos distintos.")
        return True
    db.add(ReturnAttempt(tenant_id=tenant_id, attempt_id=attempt_id, payload=payload))
    return False


async def returned_by_line(db: AsyncSession, tenant_id: UUID, invoice_id: UUID) -> dict[UUID, Decimal]:
    rows = await db.execute(select(ReturnLine.source_line_id, func.sum(ReturnLine.quantity))
                            .join(Return, Return.id == ReturnLine.return_id)
                            .where(Return.tenant_id == tenant_id, Return.invoice_id == invoice_id,
                                   Return.status == DocumentStatus.CONFIRMED)
                            .group_by(ReturnLine.source_line_id))
    return {line_id: Decimal(quantity) for line_id, quantity in rows}


async def invoice_net_balance(db: AsyncSession, invoice: SalesDocument, original_total: Decimal,
                              exclude_return_id: UUID | None = None, exclude_payment_id: UUID | None = None,
                              exclude_allocation: tuple[UUID, UUID] | None = None, as_of: date | None = None) -> Decimal:
    """Saldo de la nota: negativo = saldo a favor pendiente de usar o reembolsar.
    El reembolso en caja consume el saldo a favor (+ refunded_usd), igual que el crédito aplicado fuera."""
    paid_query = select(func.coalesce(func.sum(PaymentAllocation.amount_usd), 0)).where(PaymentAllocation.document_id == invoice.id)
    if exclude_payment_id is not None:
        paid_query = paid_query.where(PaymentAllocation.payment_id != exclude_payment_id)
    if as_of is not None:
        from app.models import Payment

        paid_query = paid_query.join(Payment, Payment.id == PaymentAllocation.payment_id).where(Payment.paid_date <= as_of)
    paid = await db.scalar(paid_query) or ZERO
    prior_query = select(func.coalesce(func.sum(Return.total), 0)).where(
        Return.invoice_id == invoice.id, Return.status == DocumentStatus.CONFIRMED)
    used_query = (select(func.coalesce(func.sum(ReturnAllocation.amount_usd), 0))
                  .join(Return, Return.id == ReturnAllocation.return_id)
                  .where(Return.invoice_id == invoice.id, Return.status == DocumentStatus.CONFIRMED))
    refunded_query = select(func.coalesce(func.sum(Return.refunded_usd), 0)).where(
        Return.invoice_id == invoice.id, Return.status == DocumentStatus.CONFIRMED)
    if exclude_return_id is not None:
        prior_query = prior_query.where(Return.id != exclude_return_id)
        used_query = used_query.where(Return.id != exclude_return_id)
        refunded_query = refunded_query.where(Return.id != exclude_return_id)
    if exclude_allocation is not None:
        used_query = used_query.where(~(Return.id == exclude_allocation[0] and ReturnAllocation.document_id == exclude_allocation[1]))
    prior = await db.scalar(prior_query) or ZERO
    used_elsewhere = await db.scalar(used_query) or ZERO
    refunded = await db.scalar(refunded_query) or ZERO
    received_query = select(func.coalesce(func.sum(ReturnAllocation.amount_usd), 0)).where(ReturnAllocation.document_id == invoice.id)
    if exclude_allocation is not None:
        received_query = received_query.where(~(ReturnAllocation.return_id == exclude_allocation[0]
                                                 and ReturnAllocation.document_id == exclude_allocation[1]))
    received = await db.scalar(received_query) or ZERO
    return original_total - paid - prior + refunded + used_elsewhere - received


async def credit_generated(db: AsyncSession, invoice: SalesDocument, original_total: Decimal, new_total: Decimal) -> Decimal:
    """Cuánto sobrepago adicional genera esta devolución sobre lo que ya estaba a favor."""
    before = await invoice_net_balance(db, invoice, original_total)
    return credit_delta(before, before - new_total)


def prior_return_totals(prior_returns: list[Return]) -> dict[str, Decimal]:
    return {"subtotal": sum((item.subtotal for item in prior_returns), ZERO),
            "tax": sum((item.tax for item in prior_returns), ZERO),
            "igtf": sum((item.igtf for item in prior_returns), ZERO),
            "rounding": sum((item.total - item.subtotal - item.tax - item.igtf for item in prior_returns), ZERO)}


def ensure_returnable(original: dict, prior_returns: list[Return]):
    # Versiones antiguas podían devolver la mercancía sin descontar el ajuste de redondeo y dejar un exceso
    # de crédito. Esa inconsistencia se regulariza antes de seguir generando devoluciones o reembolsos.
    if sum((item.total for item in prior_returns), ZERO) > original["total"]:
        raise DocumentError("Las devoluciones anteriores de esta nota superan su total: regulariza esas notas de crédito "
                            "(anula la que generó el exceso) antes de registrar más devoluciones.")


async def validate_return(db: AsyncSession, tenant_id: UUID, invoice_id: UUID, items: list[tuple[UUID, Decimal]]):
    """Elegibilidad de la nota y de las líneas, compartida por previsualización y creación.
    Devuelve (nota, líneas originales por id, cantidades ya devueltas, cantidades de esta devolución, productos)."""
    invoice = await db.get(SalesDocument, invoice_id)
    if invoice is None or invoice.tenant_id != tenant_id or invoice.kind != DocumentKind.INVOICE:
        raise DocumentError("Nota de entrega no encontrada.")
    if invoice.status != DocumentStatus.CONFIRMED:
        raise DocumentError("Solo se pueden devolver productos de una nota de entrega confirmada.")
    if invoice.opening_ref or invoice.payment_method == PaymentMethod.FINANCED or invoice.financed_sale_id is not None:
        raise DocumentError("Los saldos iniciales migrados y las ventas financiadas no admiten devolución directa: "
                            "el saldo inicial se ajusta por cobro y la venta financiada requiere reversar su calendario.")
    original_lines = {line.id: line for line in await lines_of(db, invoice.id)}
    if not items or not {line_id for line_id, _ in items} <= set(original_lines):
        raise DocumentError("Una de las líneas no pertenece a esta nota de entrega o no se eligió ninguna.")
    if len({line_id for line_id, _ in items}) != len(items):
        raise DocumentError("Una línea de la nota aparece dos veces.")
    products = {item.id: item for item in await db.scalars(select(Product).where(Product.id.in_([line.product_id for line in original_lines.values()])))}
    if any(products[line.product_id].sku == "SALDO-INICIAL" for line in original_lines.values()
           if line.id in {line_id for line_id, _ in items}):
        raise DocumentError("Un saldo inicial migrado no es mercancía: no genera existencia en el almacén.")
    already = await returned_by_line(db, tenant_id, invoice.id)
    new_quantities: dict[UUID, Decimal] = {}
    for line_id, quantity in items:
        source = original_lines[line_id]
        if quantity <= 0 or quantity != quantity.quantize(Decimal("0.0001")):
            raise DocumentError("Las cantidades devueltas deben ser mayores que cero y de hasta 4 decimales.")
        if already.get(line_id, ZERO) + quantity > source.quantity:
            left = source.quantity - already.get(line_id, ZERO)
            raise DocumentError(f"{source.description}: quedan {left.normalize():f} por devolver.")
        new_quantities[line_id] = quantity
    return invoice, original_lines, already, new_quantities, products


async def return_preview(db: AsyncSession, tenant_id: UUID, invoice_id: UUID, items: list[tuple[UUID, Decimal]]) -> dict:
    """Importes y crédito de una devolución sin registrarla: el mismo cálculo acumulado de create_return."""
    invoice, original_lines, already, new_quantities, _ = await validate_return(db, tenant_id, invoice_id, items)
    original = doc_totals(invoice, list(original_lines.values()))
    prior_returns = list(await db.scalars(select(Return).where(
        Return.invoice_id == invoice.id, Return.status == DocumentStatus.CONFIRMED)))
    ensure_returnable(original, prior_returns)
    amounts = cumulative_amounts(new_quantities, list(original_lines.values()), already, prior_return_totals(prior_returns), original)
    return {**amounts, "credit_amount": await credit_generated(db, invoice, original["total"], amounts["total"])}


async def _paid(db: AsyncSession, invoice_id: UUID, exclude_payment_id: UUID | None = None) -> Decimal:
    query = select(func.coalesce(func.sum(PaymentAllocation.amount_usd), 0)).where(PaymentAllocation.document_id == invoice_id)
    if exclude_payment_id is not None:
        query = query.where(PaymentAllocation.payment_id != exclude_payment_id)
    return await db.scalar(query) or ZERO


async def _received(db: AsyncSession, invoice_id: UUID, exclude_allocation: tuple[UUID, UUID] | None = None) -> Decimal:
    query = select(func.coalesce(func.sum(ReturnAllocation.amount_usd), 0)).where(ReturnAllocation.document_id == invoice_id)
    if exclude_allocation is not None:
        query = query.where(~(ReturnAllocation.return_id == exclude_allocation[0]
                              and ReturnAllocation.document_id == exclude_allocation[1]))
    return await db.scalar(query) or ZERO


async def ensure_credit_backed(db: AsyncSession, invoice_id: UUID, exclude_return_id: UUID | None = None,
                               exclude_payment_id: UUID | None = None, exclude_allocation: tuple[UUID, UUID] | None = None):
    """No se puede retirar el respaldo (un cobro, una devolución anterior o un crédito recibido) de un
    saldo a favor que otra devolución ya reembolsó o aplicó a otra nota."""
    invoice = await db.get(SalesDocument, invoice_id)
    original = doc_totals(invoice, await lines_of(db, invoice_id))
    returns_query = select(Return).where(Return.invoice_id == invoice_id, Return.status == DocumentStatus.CONFIRMED)
    if exclude_return_id is not None:
        returns_query = returns_query.where(Return.id != exclude_return_id)
    returns = list(await db.scalars(returns_query))
    ids = [item.id for item in returns]
    # Lo generado no incluye lo aplicado a otras notas (ese uso se suma en `used`).
    generated = max(-(original["total"] - (paid := await _paid(db, invoice_id, exclude_payment_id))
                      - sum((item.total for item in returns), ZERO)
                      + sum((item.refunded_usd for item in returns), ZERO)
                      - await _received(db, invoice_id, exclude_allocation)), ZERO)
    used = sum((item.refunded_usd for item in returns), ZERO)
    if ids:
        used_query = select(func.coalesce(func.sum(ReturnAllocation.amount_usd), 0)).where(ReturnAllocation.return_id.in_(ids))
        if exclude_allocation is not None:
            used_query = used_query.where(~(ReturnAllocation.return_id == exclude_allocation[0]
                                            and ReturnAllocation.document_id == exclude_allocation[1]))
        used += await db.scalar(used_query) or ZERO
    if used > generated:
        raise DocumentError("Ya hay un saldo a favor de otra devolución reembolsado o aplicado a otra nota. "
                            "Desaplica ese crédito o anula esa devolución primero.")


async def create_return(db: AsyncSession, tenant_id: UUID, invoice_id: UUID, items: list[tuple[UUID, Decimal]],
                        doc_date: date, refund_method: str, account_id: UUID | None, refund_currency: str | None,
                        refund_amount: Decimal | None, refund_rate: Decimal | None, notes: str | None,
                        attempt_id: str | None = None, attempt_payload: dict | None = None) -> Return:
    await lock_tenant(db, tenant_id)
    if attempt_id is not None:
        existing = await db.scalar(select(Return).where(Return.tenant_id == tenant_id, Return.attempt_id == attempt_id))
        if existing is not None:
            if dict(existing.attempt_payload or {}) != dict(attempt_payload or {}):
                raise ConflictReturnError("Este intento ya registró otra devolución con datos distintos.")
            return existing
    invoice, original_lines, already, new_quantities, products = await validate_return(db, tenant_id, invoice_id, items)
    if doc_date < invoice.doc_date:
        raise DocumentError(f"La devolución no puede ser anterior a {label(invoice)}.")
    from app.services.commissions import assign_snapshot, freeze_invoice, new_return_snapshot, reconcile_return_amounts, stored_snapshot

    await freeze_invoice(db, invoice)
    valuation = await tenant_valuation(db, tenant_id)
    return_item = Return(tenant_id=tenant_id, invoice_id=invoice.id, customer_id=invoice.customer_id,
                         warehouse_id=invoice.warehouse_id, doc_date=doc_date, exchange_rate=invoice.exchange_rate,
                         refund_method=refund_method, notes=notes, status=DocumentStatus.CONFIRMED,
                         attempt_id=attempt_id, attempt_payload=attempt_payload)
    lines: list[ReturnLine] = []
    for position, (line_id, quantity) in enumerate(items, start=1):
        source = original_lines[line_id]
        return_line = ReturnLine(return_id=return_item.id, position=position, source_line_id=source.id, product_id=source.product_id,
                                 description=source.description, quantity=quantity, unit_price=source.unit_price,
                                 discount_pct=source.discount_pct, tax_rate=source.tax_rate, unit_cost=source.unit_cost)
        snapshot = new_return_snapshot(source, already.get(line_id, ZERO), already.get(line_id, ZERO) + quantity)
        return_line.commission_has_plan = snapshot["has_plan"]
        return_line.commission_margin_pct = snapshot["margin_pct"]
        return_line.commission_pct = snapshot["pct"]
        return_line.commission_net = snapshot["net"]
        return_line.commission_profit = snapshot["profit"]
        return_line.commission_amount = snapshot["commission"]
        lines.append(return_line)
    original = doc_totals(invoice, list(original_lines.values()))
    prior_returns = list(await db.scalars(select(Return).where(
        Return.invoice_id == invoice.id, Return.status == DocumentStatus.CONFIRMED)))
    ensure_returnable(original, prior_returns)
    prior_totals = prior_return_totals(prior_returns)
    amounts = cumulative_amounts(new_quantities, list(original_lines.values()), already, prior_totals, original)
    return_item.subtotal, return_item.tax = amounts["subtotal"], amounts["tax"]
    return_item.igtf, return_item.total = amounts["igtf"], amounts["total"]
    reconciled = [(line, stored_snapshot(line)) for line in lines]
    reconcile_return_amounts(reconciled, return_item.subtotal, force=True)
    for line, snapshot in reconciled:
        assign_snapshot(line, snapshot)
    return_item.credit_amount = await credit_generated(db, invoice, original["total"], amounts["total"])
    if refund_method == "cash":
        if return_item.credit_amount <= 0:
            raise DocumentError("No hay sobrepago que reembolsar: esta devolución solo reduce lo que debe el cliente.")
        if refund_amount is None or refund_rate is None or refund_currency not in {"USD", "VES"}:
            raise DocumentError("Indica moneda, monto y tasa del reembolso.")
        refunded_usd = usd_of(refund_currency, refund_amount, refund_rate)
        if refunded_usd != return_item.credit_amount:
            raise DocumentError(f"El reembolso debe cubrir exactamente el saldo a favor de ${return_item.credit_amount:,.2f}.")
        account = await resolve_account(db, tenant_id, refund_currency, None, account_id)
        if account is None:
            raise DocumentError("Elige la cuenta desde la que sale el reembolso.")
        # el reembolso sale en doc_date: el sobrepago debe existir ya en esa fecha, no respaldado por un cobro posterior
        net_at_date = await invoice_net_balance(db, invoice, original["total"], as_of=doc_date)
        if net_at_date - amounts["total"] > -return_item.credit_amount:
            raise DocumentError("El cobro que respalda este reembolso es posterior a la fecha de la devolución.")
        return_item.account_id = account.id
        return_item.refund_currency = refund_currency
        return_item.refund_amount = refund_amount
        return_item.refund_rate = refund_rate
        return_item.refunded_usd = refunded_usd
    else:
        return_item.account_id = None
        return_item.refund_currency = None
        return_item.refund_amount = ZERO
        return_item.refund_rate = None
        return_item.refunded_usd = ZERO
    number = (await db.scalar(select(func.max(Return.number)).where(Return.tenant_id == tenant_id)) or 0) + 1
    return_item.number = number
    db.add(return_item)
    await db.flush()
    for line in lines:
        product = products[line.product_id]
        await db.refresh(product, ["unit_cost"])
        # En promedio la mercancía vuelve al costo promedio vigente para no descuadrar el costo del pool;
        # en FIFO/LIFO entra como capa nueva al costo con que salió, vinculada a esta devolución.
        cost = line.unit_cost if valuation in {"fifo", "lifo"} else None
        await move_stock(db, tenant_id, product, invoice.warehouse_id, line.quantity, cost, "return",
                         invoice.id, f"Devolución {return_label(return_item)}", skip_layers=True)
        if valuation in {"fifo", "lifo"}:
            await add_layer(db, tenant_id, product.id, invoice.warehouse_id, line.quantity, line.unit_cost, return_id=return_item.id)
            await refresh_layer_cost(db, tenant_id, product)
    for line in lines:
        line.return_id = return_item.id
    db.add_all(lines)
    return return_item


async def allocated_credit(db: AsyncSession, item: Return) -> Decimal:
    """Crédito disponible: limitado al respaldo vigente de la nota origen (si se anuló un cobro que
    lo respaldaba, deja de estar disponible aunque el monto guardado no haya cambiado)."""
    invoice = await db.get(SalesDocument, item.invoice_id)
    original = doc_totals(invoice, await lines_of(db, item.invoice_id))
    used = await db.scalar(select(func.coalesce(func.sum(ReturnAllocation.amount_usd), 0))
                           .where(ReturnAllocation.return_id == item.id)) or ZERO
    prior = await db.scalar(select(func.coalesce(func.sum(Return.total), 0)).where(
        Return.invoice_id == item.invoice_id, Return.status == DocumentStatus.CONFIRMED, Return.id != item.id)) or ZERO
    if prior + item.total > original["total"]:
        # Exceso histórico (devoluciones de versiones que no descontaban el ajuste): el crédito queda
        # congelado en cero hasta regularizar la nota; no se puede aplicar ni reembolsar el excedente.
        return ZERO
    backing = max(-(original["total"] - await _paid(db, item.invoice_id) - prior - item.total - await _received(db, item.invoice_id)), ZERO)
    return max(min(item.credit_amount, backing) - item.refunded_usd - used, ZERO)


async def requires_regularization(db: AsyncSession, item: Return) -> bool:
    """True si las NC de la nota origen superan su total (histórico): su crédito queda congelado."""
    invoice = await db.get(SalesDocument, item.invoice_id)
    original = doc_totals(invoice, await lines_of(db, item.invoice_id))
    prior = await db.scalar(select(func.coalesce(func.sum(Return.total), 0)).where(
        Return.invoice_id == item.invoice_id, Return.status == DocumentStatus.CONFIRMED)) or ZERO
    return prior > original["total"]


async def apply_return_credit(db: AsyncSession, item: Return, target_id: UUID, amount_usd: Decimal, today: date,
                              attempt_id: str | None = None, attempt_payload: dict | None = None):
    from app.services.receivables import invoices

    await lock_tenant(db, item.tenant_id)
    await db.refresh(item)
    if item.status != DocumentStatus.CONFIRMED:
        raise DocumentError(f"{return_label(item)} está anulada.")
    # Primero el intento durable: reenviar una aplicación ya registrada reproduce su respuesta aunque la
    # nota haya quedado marcada para regularización; solo las aplicaciones nuevas se bloquean.
    if attempt_id is not None and await check_attempt(db, item.tenant_id, attempt_id, attempt_payload or {}):
        return
    invoice = await db.get(SalesDocument, item.invoice_id)
    original = doc_totals(invoice, await lines_of(db, item.invoice_id))
    prior_returns = list(await db.scalars(select(Return).where(
        Return.invoice_id == item.invoice_id, Return.status == DocumentStatus.CONFIRMED)))
    ensure_returnable(original, prior_returns)  # el exceso histórico se regulariza antes de mover crédito
    target = await db.get(SalesDocument, target_id)
    if target is None or target.tenant_id != item.tenant_id or target.customer_id != item.customer_id or target.id == item.invoice_id:
        raise DocumentError("Elige otra nota abierta del mismo cliente.")
    open_rows = await invoices(db, item.tenant_id, today, item.customer_id)
    target_row = next((row for row in open_rows if row["id"] == target_id), None)
    if target_row is None:
        raise DocumentError("Esa nota ya está saldada.")
    if amount_usd <= 0 or amount_usd > target_row["balance"]:
        raise DocumentError(f"El abono supera el saldo de {target_row['number']}.")
    available = await allocated_credit(db, item)
    if amount_usd > available:
        raise DocumentError(f"{return_label(item)} solo tiene ${available:,.2f} sin aplicar.")
    current = await db.get(ReturnAllocation, (item.id, target_id))
    if current:
        current.amount_usd += amount_usd
        current.created_at = datetime.now(UTC)
    else:
        db.add(ReturnAllocation(return_id=item.id, document_id=target_id, amount_usd=amount_usd))


async def unapply_return_credit(db: AsyncSession, item: Return):
    await lock_tenant(db, item.tenant_id)
    await db.refresh(item)
    if item.status != DocumentStatus.CONFIRMED:
        raise DocumentError(f"{return_label(item)} está anulada.")
    for allocation in list(await db.scalars(select(ReturnAllocation).where(ReturnAllocation.return_id == item.id))):
        # quitar el abono puede retirar el respaldo de una devolución hecha sobre la nota receptora
        await ensure_credit_backed(db, allocation.document_id, exclude_allocation=(item.id, allocation.document_id))
        await db.delete(allocation)


async def cancel_return(db: AsyncSession, item: Return):
    await lock_tenant(db, item.tenant_id)
    await db.refresh(item)
    if item.status == DocumentStatus.CANCELLED:
        raise DocumentError(f"{return_label(item)} ya está anulada.")
    allocated = await db.scalar(select(func.count()).select_from(ReturnAllocation).where(ReturnAllocation.return_id == item.id))
    if allocated:
        raise DocumentError("Primero quita la aplicación del crédito en otras notas.")
    newer = await db.scalar(select(Return).where(Return.invoice_id == item.invoice_id, Return.status == DocumentStatus.CONFIRMED,
                                                 Return.number > item.number).order_by(Return.number).limit(1))
    if newer is not None:
        raise DocumentError(f"Anula primero {return_label(newer)} (la más reciente) para que el redondeo acumulado quede consistente.")
    await ensure_credit_backed(db, item.invoice_id, exclude_return_id=item.id)
    lines = list(await db.scalars(select(ReturnLine).where(ReturnLine.return_id == item.id)))
    valuation = await tenant_valuation(db, item.tenant_id)
    layers = list(await db.scalars(select(InventoryLayer).where(InventoryLayer.return_id == item.id))) if valuation in {"fifo", "lifo"} else []
    if any(layer.remaining < layer.quantity_in for layer in layers):
        raise DocumentError("La mercancía devuelta ya salió en ventas posteriores: no se puede anular sin descuadrar las capas.")
    for line in lines:
        product = await db.get(Product, line.product_id)
        await db.refresh(product, ["unit_cost"])
        cost = line.unit_cost if valuation in {"fifo", "lifo"} else None
        await move_stock(db, item.tenant_id, product, item.warehouse_id, -line.quantity, cost, "return",
                         item.invoice_id, f"Anulación {return_label(item)}", skip_layers=True)
        if valuation in {"fifo", "lifo"} and not layers:
            # devolución hecha antes de un cambio de método: descuenta de la capa base/activa más antigua
            oldest = await db.scalar(select(InventoryLayer).where(
                InventoryLayer.tenant_id == item.tenant_id, InventoryLayer.product_id == line.product_id,
                InventoryLayer.active.is_(True), InventoryLayer.remaining >= line.quantity)
                .order_by(InventoryLayer.seq).limit(1).with_for_update())
            if oldest is None:
                raise DocumentError("No hay capa activa con cantidad suficiente para revertir esta devolución.")
            oldest.remaining -= line.quantity
            await refresh_layer_cost(db, item.tenant_id, product)
    for layer in layers:
        layer.remaining = ZERO
        product = await db.get(Product, layer.product_id)
        await refresh_layer_cost(db, item.tenant_id, product)
    from app.core.access import business_today

    item.cancellation_date = business_today()
    item.cancelled_at = datetime.now(UTC)
    last_number = await db.scalar(select(func.max(Return.number)).where(Return.invoice_id == item.invoice_id)) or item.number
    item.cancel_order = Decimal(last_number) + Decimal("0.5")
    item.status = DocumentStatus.CANCELLED


if __name__ == "__main__":  # autoprueba del redondeo acumulativo y del saldo a favor
    from types import SimpleNamespace as Line

    def line(quantity, price, tax=16):
        return Line(id=UUID(int=1), quantity=Decimal(quantity), unit_price=Decimal(price), discount_pct=ZERO,
                    tax_rate=Decimal(tax), unit_cost=Decimal(1))

    original_lines = [line(3, "0.20")]
    original = totals(original_lines, True, Decimal(1))
    first = cumulative_amounts({UUID(int=1): Decimal(1)}, original_lines, {}, {"subtotal": ZERO, "tax": ZERO, "igtf": ZERO}, original)
    second = cumulative_amounts({UUID(int=1): Decimal(1)}, original_lines, {UUID(int=1): Decimal(1)}, first, original)
    third = cumulative_amounts({UUID(int=1): Decimal(1)}, original_lines,
                               {UUID(int=1): Decimal(2)}, {"subtotal": first["subtotal"] + second["subtotal"],
                                                           "tax": first["tax"] + second["tax"],
                                                           "igtf": first["igtf"] + second["igtf"]}, original)
    assert original["total"] == Decimal("0.72"), original
    assert first["total"] + second["total"] + third["total"] == Decimal("0.72"), (first, second, third)
    free = cumulative_amounts({UUID(int=1): Decimal(1)}, [line(1, 0)], {}, {"subtotal": ZERO, "tax": ZERO, "igtf": ZERO}, original)
    assert free["total"] == 0
    assert credit_delta(Decimal("92.80"), Decimal("69.60")) == 0          # nota impaga: solo reduce deuda
    assert credit_delta(Decimal("50"), Decimal("-10")) == Decimal("10")   # mitad deuda, mitad saldo a favor
    assert credit_delta(Decimal("0"), Decimal("-23.20")) == Decimal("23.20")
    assert credit_delta(Decimal("-30"), Decimal("-50")) == Decimal("20")  # ya tenía 30 a favor
    pair = [line(2, 50, tax=0)]
    partial = totals(pair, True, Decimal(1), igtf_base=Decimal("50"))
    assert partial["igtf"] == Decimal("1.50")
    half = cumulative_amounts({UUID(int=1): Decimal(1)}, pair, {}, {"subtotal": ZERO, "tax": ZERO, "igtf": ZERO}, partial)
    assert half["igtf"] == Decimal("0.75") and half["total"] == Decimal("50.75")
    assert totals(pair, True, Decimal(1), ZERO)["igtf"] == ZERO
    assert totals(pair, False, Decimal(1), Decimal(50))["igtf"] == ZERO
    print("ok")
