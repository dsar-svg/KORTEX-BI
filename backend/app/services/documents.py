"""Documentos de venta: totales en USD y Bs, numeración, existencias y paso de un documento al siguiente."""
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

from sqlalchemy import delete, func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (Customer, DocumentKind, DocumentStatus, FinancedSale, FinancingProvider, PaymentMethod, Product,
                        SalesDocument, SalesDocumentLine, Stock, StockMove)
from app.services.financing import create_financed_sale

ZERO = Decimal(0)
CENT = Decimal("0.01")
IGTF_PCT = Decimal(3)
PREFIX = {DocumentKind.QUOTE: "COT", DocumentKind.ORDER: "PED", DocumentKind.DISPATCH: "NS", DocumentKind.INVOICE: "NE"}
NEXT = {DocumentKind.QUOTE: {DocumentKind.ORDER},  # la cotización solo se convierte en pedido
        DocumentKind.ORDER: {DocumentKind.DISPATCH, DocumentKind.INVOICE}, DocumentKind.DISPATCH: {DocumentKind.INVOICE},
        DocumentKind.INVOICE: set()}


class DocumentError(ValueError):
    pass


def money(value: Decimal) -> Decimal:
    return value.quantize(CENT, ROUND_HALF_UP)


def totals(lines, igtf_applies: bool, rate: Decimal) -> dict:
    """Subtotal neto de descuentos, IVA por línea e IGTF (3 %) sobre el total si se paga en divisas."""
    gross = sum((line.quantity * line.unit_price for line in lines), ZERO)
    net = [line.quantity * line.unit_price * (1 - line.discount_pct / 100) for line in lines]
    subtotal = money(sum(net, ZERO))
    tax = money(sum((amount * line.tax_rate / 100 for amount, line in zip(net, lines)), ZERO))
    igtf = money((subtotal + tax) * IGTF_PCT / 100) if igtf_applies else ZERO
    total = subtotal + tax + igtf
    cost = sum((line.quantity * line.unit_cost for line in lines), ZERO)
    return {"gross": money(gross), "discount": money(gross) - subtotal, "subtotal": subtotal, "tax": tax, "igtf": igtf,
            "total": total, "total_bs": money(total * rate), "cost": money(cost), "margin": subtotal - money(cost)}


def label(document: SalesDocument) -> str:
    return f"{PREFIX[document.kind]}-{document.number:05d}"


async def next_number(db: AsyncSession, tenant_id: UUID, kind: DocumentKind) -> int:
    # Serializa la numeración por empresa y tipo hasta el commit.
    await db.execute(text("select pg_advisory_xact_lock(hashtext(:key))"), {"key": f"doc:{tenant_id}:{kind.value}"})
    current = await db.scalar(select(func.max(SalesDocument.number)).where(
        SalesDocument.tenant_id == tenant_id, SalesDocument.kind == kind))
    return (current or 0) + 1


async def move_stock(db: AsyncSession, tenant_id: UUID, product: Product, warehouse_id: UUID, quantity: Decimal,
                     unit_cost: Decimal, kind: str, document_id: UUID | None = None, note: str | None = None):
    """Suma `quantity` (negativa para salidas) a la existencia. Las entradas recalculan el costo promedio."""
    statement = insert(Stock).values(product_id=product.id, warehouse_id=warehouse_id, quantity=0)
    await db.execute(statement.on_conflict_do_nothing())
    stock = await db.scalar(select(Stock).where(Stock.product_id == product.id, Stock.warehouse_id == warehouse_id)
                            .with_for_update())
    if stock.quantity + quantity < 0:
        raise DocumentError(f"No hay existencia suficiente de {product.sku} · {product.name}: "
                            f"quedan {stock.quantity.normalize():f} y se piden {(-quantity).normalize():f}.")
    if quantity > 0 and kind in {"entry", "import"}:
        on_hand = await db.scalar(select(func.coalesce(func.sum(Stock.quantity), 0)).where(Stock.product_id == product.id))
        if on_hand + quantity > 0:
            product.unit_cost = (max(on_hand, ZERO) * product.unit_cost + quantity * unit_cost) / (max(on_hand, ZERO) + quantity)
    stock.quantity += quantity
    db.add(StockMove(tenant_id=tenant_id, product_id=product.id, warehouse_id=warehouse_id, quantity=quantity,
                     unit_cost=unit_cost, kind=kind, document_id=document_id, note=note))


async def lines_of(db: AsyncSession, document_id: UUID) -> list[SalesDocumentLine]:
    return list(await db.scalars(select(SalesDocumentLine).where(SalesDocumentLine.document_id == document_id)
                                 .order_by(SalesDocumentLine.position)))


async def dispatched_before(db: AsyncSession, document: SalesDocument) -> bool:
    source_id, depth = document.source_id, 0
    while source_id and depth < 10:
        source = await db.get(SalesDocument, source_id)
        if source is None:
            return False
        if source.kind == DocumentKind.DISPATCH and source.status == DocumentStatus.CONFIRMED:
            return True
        source_id, depth = source.source_id, depth + 1
    return False


async def confirm(db: AsyncSession, document: SalesDocument, check_credit: bool = True):
    if document.status != DocumentStatus.DRAFT:
        raise DocumentError(f"{label(document)} ya está {'confirmado' if document.status == DocumentStatus.CONFIRMED else 'anulado'}.")
    lines = await lines_of(db, document.id)
    if not lines:
        raise DocumentError("El documento no tiene productos.")
    if document.kind == DocumentKind.INVOICE and document.payment_method == PaymentMethod.CREDIT:
        customer = await db.get(Customer, document.customer_id)
        if document.due_date is None and customer.credit_days:
            document.due_date = document.doc_date + timedelta(days=customer.credit_days)
        if check_credit and customer.credit_limit is not None:
            from app.services.receivables import invoices

            owed = sum((row["balance"] for row in await invoices(db, document.tenant_id, document.doc_date, customer.id)), ZERO)
            amount = totals(lines, document.igtf_applies, document.exchange_rate)["total"]
            if owed + amount > customer.credit_limit:
                raise DocumentError(f"{customer.name} supera su límite de crédito de ${customer.credit_limit:,.2f}: debe ${owed:,.2f} "
                                    f"y esta nota suma ${amount:,.2f}. Cobra antes o sube el límite en su ficha.")
    moves_stock = document.kind == DocumentKind.DISPATCH or (
        document.kind == DocumentKind.INVOICE and not await dispatched_before(db, document))
    if moves_stock:
        for line in lines:
            product = await db.get(Product, line.product_id)
            await move_stock(db, document.tenant_id, product, document.warehouse_id, -line.quantity, product.unit_cost,
                             "dispatch", document.id, label(document))
            line.unit_cost = product.unit_cost
    if document.kind == DocumentKind.INVOICE and document.payment_method == PaymentMethod.FINANCED:
        provider = await db.get(FinancingProvider, document.provider_id) if document.provider_id else None
        if provider is None or provider.tenant_id != document.tenant_id:
            raise DocumentError("Elige la financiadora de la venta.")
        customer = await db.get(Customer, document.customer_id)
        products = {item.id: item for item in await db.scalars(select(Product).where(Product.id.in_([line.product_id for line in lines])))}
        # La venta financiada usa precios netos con IVA: es lo que el cliente paga en cuotas.
        sale = await create_financed_sale(db, document.tenant_id, provider, customer.name, label(document), document.doc_date, [{
            "sku": products[line.product_id].sku, "product_name": line.description, "quantity": line.quantity,
            "unit_price": line.unit_price * (1 - line.discount_pct / 100) * (1 + line.tax_rate / 100), "unit_cost": line.unit_cost,
        } for line in lines], document.exchange_rate)
        document.financed_sale_id = sale.id
    document.status = DocumentStatus.CONFIRMED
    if document.kind == DocumentKind.INVOICE and document.payment_method == PaymentMethod.CASH:
        from app.services.receivables import CASH_METHOD, register_payment

        await db.flush()
        total = totals(lines, document.igtf_applies, document.exchange_rate)["total"]
        divisas = document.igtf_applies  # con IGTF el cliente pagó en divisas; si no, en Bs
        await register_payment(db, document.tenant_id, document.customer_id, document.doc_date, document.doc_date,
                               "USD" if divisas else "VES", total if divisas else money(total * document.exchange_rate),
                               document.exchange_rate, CASH_METHOD, label(document), allocations=[(document.id, total)])


async def cancel(db: AsyncSession, document: SalesDocument):
    if document.status == DocumentStatus.CANCELLED:
        raise DocumentError(f"{label(document)} ya está anulado.")
    child = await db.scalar(select(SalesDocument).where(SalesDocument.source_id == document.id,
                                                       SalesDocument.status != DocumentStatus.CANCELLED).limit(1))
    if child is not None:
        raise DocumentError(f"Primero anula {label(child)}, que sale de este documento.")
    if document.kind == DocumentKind.INVOICE:
        from app.services.receivables import release_invoice

        await release_invoice(db, document)
    moves = list(await db.scalars(select(StockMove).where(StockMove.document_id == document.id, StockMove.kind == "dispatch")))
    for move in moves:
        await move_stock(db, document.tenant_id, await db.get(Product, move.product_id), move.warehouse_id, -move.quantity,
                         move.unit_cost, "return", document.id, f"Anulación {label(document)}")
    if document.financed_sale_id:
        await db.execute(delete(FinancedSale).where(FinancedSale.id == document.financed_sale_id))
        document.financed_sale_id = None
    document.status = DocumentStatus.CANCELLED


async def convert(db: AsyncSession, source: SalesDocument, kind: DocumentKind, rate: Decimal, rate_source: str, doc_date) -> SalesDocument:
    if kind not in NEXT[source.kind]:
        raise DocumentError(f"{label(source)} no se puede convertir en ese documento.")
    if source.status == DocumentStatus.CANCELLED:
        raise DocumentError(f"{label(source)} está anulado.")
    # Un documento genera a lo sumo uno vigente de cada tipo: así no se duplican ventas ni salidas de inventario.
    existing = await db.scalar(select(SalesDocument).where(SalesDocument.source_id == source.id, SalesDocument.kind == kind,
                                                          SalesDocument.status != DocumentStatus.CANCELLED).limit(1))
    if existing is not None:
        raise DocumentError(f"{label(source)} ya generó {label(existing)}. Anúlalo primero si necesitas rehacerlo.")
    if source.status == DocumentStatus.DRAFT:
        await confirm(db, source)
    target = SalesDocument(
        tenant_id=source.tenant_id, kind=kind, number=await next_number(db, source.tenant_id, kind), customer_id=source.customer_id,
        warehouse_id=source.warehouse_id, source_id=source.id, doc_date=doc_date, salesperson=source.salesperson,
        rate_source=rate_source, exchange_rate=rate, payment_method=source.payment_method, provider_id=source.provider_id,
        igtf_applies=source.igtf_applies, notes=source.notes)
    db.add(target)
    await db.flush()
    db.add_all(SalesDocumentLine(document_id=target.id, position=line.position, product_id=line.product_id,
                                 description=line.description, quantity=line.quantity, unit_price=line.unit_price,
                                 discount_pct=line.discount_pct, tax_rate=line.tax_rate, unit_cost=line.unit_cost)
               for line in await lines_of(db, source.id))
    return target


if __name__ == "__main__":  # autoprueba de totales
    from types import SimpleNamespace as Line

    lines = [Line(quantity=Decimal(2), unit_price=Decimal(50), discount_pct=Decimal(10), tax_rate=Decimal(16), unit_cost=Decimal(30)),
             Line(quantity=Decimal(1), unit_price=Decimal(20), discount_pct=ZERO, tax_rate=ZERO, unit_cost=Decimal(12))]
    result = totals(lines, True, Decimal("937.3539"))
    assert result["subtotal"] == Decimal("110.00") and result["discount"] == Decimal("10.00") and result["tax"] == Decimal("14.40")
    assert result["igtf"] == Decimal("3.73") and result["total"] == Decimal("128.13") and result["total_bs"] == Decimal("120103.16")
    assert result["margin"] == Decimal("38.00") and totals(lines, False, Decimal(1))["igtf"] == ZERO
    print("ok")
