"""Documentos de venta: totales en USD y Bs, numeración, existencias y paso de un documento al siguiente."""
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

from sqlalchemy import delete, func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (Customer, DocumentKind, DocumentStatus, FinancedSale, FinancingProvider, InventoryLayer,
                        InventoryLayerConsumption, PaymentMethod, Product, Return, SalesDocument, SalesDocumentLine, Stock,
                        StockMove, Tenant)
from app.services.financing import create_financed_sale

ZERO = Decimal(0)
CENT = Decimal("0.01")
IGTF_PCT = Decimal(3)
PREFIX = {DocumentKind.QUOTE: "COT", DocumentKind.ORDER: "PED", DocumentKind.DISPATCH: "NS", DocumentKind.INVOICE: "NE"}
RETAIL_SERIES = "VD"  # ventas de caja: numeración propia, aparte de las notas de entrega
NEXT = {DocumentKind.QUOTE: {DocumentKind.ORDER},  # la cotización solo se convierte en pedido
        DocumentKind.ORDER: {DocumentKind.DISPATCH, DocumentKind.INVOICE}, DocumentKind.DISPATCH: {DocumentKind.INVOICE},
        DocumentKind.INVOICE: set()}


class DocumentError(ValueError):
    pass


async def lock_tenant(db: AsyncSession, tenant_id: UUID):
    """Un solo cambio de inventario, documentos o cobros a la vez por empresa, hasta el commit.

    shortcut: serializa toda la operación de la empresa; basta para pymes, pasar a bloqueos por documento/producto si hay mucha concurrencia."""
    await db.execute(text("select pg_advisory_xact_lock(hashtext(:key))"), {"key": f"ops:{tenant_id}"})


def money(value: Decimal) -> Decimal:
    return value.quantize(CENT, ROUND_HALF_UP)


def totals(lines, igtf_applies: bool, rate: Decimal, igtf_base: Decimal | None = None,
           cash_rounding: Decimal = ZERO, cash_rounding_bs: Decimal = ZERO) -> dict:
    """Subtotal neto de descuentos, IVA por línea, IGTF y ajuste de redondeo de efectivo sin alterar bases imponibles."""
    gross = sum((line.quantity * line.unit_price for line in lines), ZERO)
    net = [line.quantity * line.unit_price * (1 - line.discount_pct / 100) for line in lines]
    subtotal = money(sum(net, ZERO))
    tax = money(sum((amount * line.tax_rate / 100 for amount, line in zip(net, lines)), ZERO))
    base = subtotal + tax if igtf_base is None else igtf_base
    igtf = money(base * IGTF_PCT / 100) if igtf_applies else ZERO
    untaxed_total = subtotal + tax + igtf
    total = untaxed_total + cash_rounding
    cost = sum((line.quantity * line.unit_cost for line in lines), ZERO)
    return {"gross": money(gross), "discount": money(gross) - subtotal, "subtotal": subtotal, "tax": tax, "igtf": igtf,
            "cash_rounding": cash_rounding, "cash_rounding_bs": cash_rounding_bs,
            "total": total, "total_bs": money(untaxed_total * rate) + cash_rounding_bs, "cost": money(cost), "margin": subtotal - money(cost)}


def doc_totals(document: SalesDocument, lines, igtf_applies: bool | None = None) -> dict:
    return totals(lines, document.igtf_applies if igtf_applies is None else igtf_applies, document.exchange_rate,
                  document.igtf_base, document.cash_rounding or ZERO, document.cash_rounding_bs or ZERO)


def label(document: SalesDocument) -> str:
    return f"{document.series or PREFIX[document.kind]}-{document.number:05d}"


async def next_number(db: AsyncSession, tenant_id: UUID, kind: DocumentKind, series: str = "") -> int:
    # Serializa la numeración por empresa y tipo hasta el commit.
    await db.execute(text("select pg_advisory_xact_lock(hashtext(:key))"), {"key": f"doc:{tenant_id}:{kind.value}"})
    current = await db.scalar(select(func.max(SalesDocument.number)).where(
        SalesDocument.tenant_id == tenant_id, SalesDocument.kind == kind, SalesDocument.series == series))
    return (current or 0) + 1


async def tenant_valuation(db: AsyncSession, tenant_id: UUID) -> str:
    """Método de valuación vigente, leído después de adquirir el bloqueo de la empresa."""
    return await db.scalar(select(Tenant.valuation_method).where(Tenant.id == tenant_id)) or "average"


async def add_layer(db: AsyncSession, tenant_id: UUID, product_id: UUID, warehouse_id: UUID, quantity: Decimal,
                    unit_cost: Decimal, purchase_id: UUID | None = None, is_baseline: bool = False,
                    move_id: UUID | None = None, return_id: UUID | None = None) -> InventoryLayer:
    current = await db.scalar(select(func.max(InventoryLayer.seq)).where(
        InventoryLayer.tenant_id == tenant_id, InventoryLayer.product_id == product_id))
    layer = InventoryLayer(tenant_id=tenant_id, product_id=product_id, warehouse_id=warehouse_id,
                           purchase_id=purchase_id, move_id=move_id, return_id=return_id, quantity_in=quantity, remaining=quantity,
                           unit_cost=unit_cost, seq=(current or 0) + 1, is_baseline=is_baseline, active=True)
    db.add(layer)
    await db.flush()
    return layer


async def refresh_layer_cost(db: AsyncSession, tenant_id: UUID, product: Product):
    remaining_value = await db.scalar(select(func.coalesce(func.sum(InventoryLayer.remaining * InventoryLayer.unit_cost), 0))
                                      .where(InventoryLayer.tenant_id == tenant_id, InventoryLayer.product_id == product.id,
                                             InventoryLayer.active.is_(True)))
    remaining_qty = await db.scalar(select(func.coalesce(func.sum(InventoryLayer.remaining), 0))
                                    .where(InventoryLayer.tenant_id == tenant_id, InventoryLayer.product_id == product.id,
                                           InventoryLayer.active.is_(True)))
    if remaining_qty > 0:
        product.unit_cost = remaining_value / remaining_qty


async def consume_layers(db: AsyncSession, tenant_id: UUID, product: Product, needed: Decimal, method: str,
                         move_id: UUID) -> Decimal:
    """Descuenta `needed` de las capas activas (FIFO: menor seq; LIFO: mayor seq) y devuelve el costo unitario efectivo."""
    layers = list(await db.scalars(select(InventoryLayer).where(
        InventoryLayer.tenant_id == tenant_id, InventoryLayer.product_id == product.id,
        InventoryLayer.active.is_(True), InventoryLayer.remaining > 0)
        .order_by(InventoryLayer.seq.asc() if method == "fifo" else InventoryLayer.seq.desc()).with_for_update()))
    left = needed
    total_value = ZERO
    for layer in layers:
        if left <= 0:
            break
        take = min(left, layer.remaining)
        layer.remaining -= take
        total_value += take * layer.unit_cost
        left -= take
        db.add(InventoryLayerConsumption(layer_id=layer.id, move_id=move_id, quantity=take, unit_cost=layer.unit_cost))
    if left > 0:
        raise DocumentError(f"No hay capas de costo suficientes de {product.sku} · {product.name}.")
    await refresh_layer_cost(db, tenant_id, product)
    return total_value / needed


async def move_stock(db: AsyncSession, tenant_id: UUID, product: Product, warehouse_id: UUID, quantity: Decimal,
                     unit_cost: Decimal | None, kind: str, document_id: UUID | None = None, note: str | None = None,
                     purchase_id: UUID | None = None, skip_layers: bool = False) -> Decimal:
    """Suma `quantity` (negativa para salidas) a la existencia y devuelve el costo unitario efectivo del movimiento.
    En FIFO/LIFO las entradas crean capas y las salidas las consumen; en Promedio se usa el costo promedio ponderado."""
    await lock_tenant(db, tenant_id)
    quantum = Decimal("0.0001")
    if quantity != quantity.quantize(quantum) or (unit_cost is not None and unit_cost != unit_cost.quantize(quantum)):
        raise DocumentError("Las cantidades y los costos admiten hasta 4 decimales.")
    valuation = await tenant_valuation(db, tenant_id)
    fresh = db.info.setdefault("cost_refreshed", set())
    if product.id is not None and product.id not in fresh and product in db and product not in db.new:
        await db.refresh(product, ["unit_cost"])
    if product.id is not None:
        fresh.add(product.id)
    if unit_cost is None:
        unit_cost = product.unit_cost
    statement = insert(Stock).values(product_id=product.id, warehouse_id=warehouse_id, quantity=0)
    await db.execute(statement.on_conflict_do_nothing())
    stock = await db.scalar(select(Stock).where(Stock.product_id == product.id, Stock.warehouse_id == warehouse_id)
                            .with_for_update())
    if stock.quantity + quantity < 0:
        raise DocumentError(f"No hay existencia suficiente de {product.sku} · {product.name}: "
                            f"quedan {stock.quantity.normalize():f} y se piden {(-quantity).normalize():f}.")
    effective = unit_cost
    on_hand = await db.scalar(select(func.coalesce(func.sum(Stock.quantity), 0)).where(Stock.product_id == product.id)) if quantity > 0 else ZERO
    stock.quantity += quantity
    move = StockMove(tenant_id=tenant_id, product_id=product.id, warehouse_id=warehouse_id, quantity=quantity,
                     unit_cost=unit_cost, kind=kind, document_id=document_id, purchase_id=purchase_id, note=note)
    db.add(move)
    if quantity > 0 and kind in {"entry", "import", "purchase"}:
        if valuation in {"fifo", "lifo"} and not skip_layers:
            await db.flush()
            await add_layer(db, tenant_id, product.id, warehouse_id, quantity, unit_cost, purchase_id=purchase_id, move_id=move.id)
            await refresh_layer_cost(db, tenant_id, product)
        elif on_hand + quantity > 0:
            product.unit_cost = (max(on_hand, ZERO) * product.unit_cost + quantity * unit_cost) / (max(on_hand, ZERO) + quantity)
    elif quantity > 0 and kind == "adjustment" and valuation in {"fifo", "lifo"} and not skip_layers:
        await db.flush()
        await add_layer(db, tenant_id, product.id, warehouse_id, quantity, unit_cost, move_id=move.id)
        await refresh_layer_cost(db, tenant_id, product)
    if quantity < 0 and valuation in {"fifo", "lifo"} and not skip_layers:
        await db.flush()
        effective = await consume_layers(db, tenant_id, product, -quantity, valuation, move.id)
        move.unit_cost = effective
    return effective


async def lines_of(db: AsyncSession, document_id: UUID) -> list[SalesDocumentLine]:
    return list(await db.scalars(select(SalesDocumentLine).where(SalesDocumentLine.document_id == document_id)
                                 .order_by(SalesDocumentLine.position)))


async def confirmed_dispatch(db: AsyncSession, document: SalesDocument) -> SalesDocument | None:
    """La nota de salida confirmada de la que viene esta nota, si la hay: con ella ya salió la mercancía."""
    source_id, depth = document.source_id, 0
    while source_id and depth < 10:
        source = await db.get(SalesDocument, source_id)
        if source is None:
            return None
        if source.kind == DocumentKind.DISPATCH and source.status == DocumentStatus.CONFIRMED:
            return source
        source_id, depth = source.source_id, depth + 1
    return None


async def split_order(db: AsyncSession, document: SalesDocument, adding: DocumentKind | None = None):
    """El pedido del que viene el documento se cumple por nota de salida o por entrega directa, nunca por ambas.
    Con `adding`, se valida también el hijo que se va a crear del pedido."""
    order, depth = document, 0
    while order is not None and order.kind != DocumentKind.ORDER and depth < 10:
        order, depth = (await db.get(SalesDocument, order.source_id) if order.source_id else None), depth + 1
    if order is None or order.kind != DocumentKind.ORDER:
        return
    live = list(await db.scalars(select(SalesDocument).where(SalesDocument.source_id == order.id,
                                                            SalesDocument.status != DocumentStatus.CANCELLED)))
    kinds = {item.kind for item in live} | ({adding} if adding else set())
    if {DocumentKind.DISPATCH, DocumentKind.INVOICE} <= kinds:
        shown = ", ".join(label(item) for item in live if item.kind in {DocumentKind.DISPATCH, DocumentKind.INVOICE})
        raise DocumentError(f"{label(order)} se cumple por nota de salida o por entrega directa, no por ambas ({shown}). "
                            "Anula la que sobra antes de seguir.")


async def dispatched_before(db: AsyncSession, document: SalesDocument) -> bool:
    return await confirmed_dispatch(db, document) is not None


async def check_matches_dispatch(db: AsyncSession, document: SalesDocument, warehouse_id: UUID, lines: list[tuple[UUID, Decimal]]):
    """Una entrega que viene de una salida confirmada lleva exactamente lo que salió y del mismo almacén."""
    dispatch = await confirmed_dispatch(db, document)
    if dispatch is None:
        return
    shipped = sorted((line.product_id, line.quantity.normalize()) for line in await lines_of(db, dispatch.id))
    if warehouse_id != dispatch.warehouse_id or shipped != sorted((product, Decimal(quantity).normalize()) for product, quantity in lines):
        raise DocumentError(f"Esta nota viene de {label(dispatch)}: debe llevar los mismos productos, cantidades y almacén. "
                            "Para cambiarlos, anula y rehaz la nota de salida.")


async def confirm(db: AsyncSession, document: SalesDocument, check_credit: bool = True):
    await lock_tenant(db, document.tenant_id)
    await db.refresh(document)
    if document.status != DocumentStatus.DRAFT:
        raise DocumentError(f"{label(document)} ya está {'confirmado' if document.status == DocumentStatus.CONFIRMED else 'anulado'}.")
    if document.kind == DocumentKind.INVOICE:
        from app.core.access import business_today

        if document.doc_date > business_today():
            raise DocumentError("La nota de entrega no puede confirmarse con una fecha futura. Guárdala como borrador hasta ese día.")
    lines = await lines_of(db, document.id)
    if not lines:
        raise DocumentError("El documento no tiene productos.")
    if document.payment_method == PaymentMethod.FINANCED:
        tenant = await db.get(Tenant, document.tenant_id, populate_existing=True)
        if not tenant.permits_financing:
            raise DocumentError("Activa Ventas financiadas antes de confirmar la venta.")
        document.igtf_applies = False  # la financiadora cobra las cuotas; el total financiado no lleva IGTF
    if document.kind == DocumentKind.INVOICE and document.payment_method == PaymentMethod.CREDIT:
        customer = await db.get(Customer, document.customer_id)
        if document.due_date is None and customer.credit_days:
            document.due_date = document.doc_date + timedelta(days=customer.credit_days)
        if check_credit and customer.credit_limit is not None:
            from app.services.receivables import invoices

            owed = sum((row["balance"] for row in await invoices(db, document.tenant_id, document.doc_date, customer.id)), ZERO)
            amount = doc_totals(document, lines)["total"]
            if owed + amount > customer.credit_limit:
                raise DocumentError(f"{customer.name} supera su límite de crédito de ${customer.credit_limit:,.2f}: debe ${owed:,.2f} "
                                    f"y esta nota suma ${amount:,.2f}. Cobra antes o sube el límite en su ficha.")
    if document.kind in {DocumentKind.DISPATCH, DocumentKind.INVOICE}:
        await split_order(db, document)  # también cubre entregas que vienen de una salida de un pedido duplicado
    if document.kind == DocumentKind.INVOICE:
        await check_matches_dispatch(db, document, document.warehouse_id, [(line.product_id, line.quantity) for line in lines])
    moves_stock = document.kind == DocumentKind.DISPATCH or (
        document.kind == DocumentKind.INVOICE and not await dispatched_before(db, document))
    if moves_stock:
        for line in lines:
            product = await db.get(Product, line.product_id)
            line.unit_cost = await move_stock(db, document.tenant_id, product, document.warehouse_id, -line.quantity, None,
                                              "dispatch", document.id, label(document))
    if document.kind == DocumentKind.INVOICE and document.payment_method == PaymentMethod.FINANCED:
        provider = await db.get(FinancingProvider, document.provider_id) if document.provider_id else None
        if provider is None or provider.tenant_id != document.tenant_id:
            raise DocumentError("Elige la financiadora de la venta.")
        customer = await db.get(Customer, document.customer_id)
        products = {item.id: item for item in await db.scalars(select(Product).where(Product.id.in_([line.product_id for line in lines])))}
        # La venta financiada usa precios netos con IVA: es lo que el cliente paga en cuotas.
        terms = document.financing_terms or {}  # lo que aprobó la financiadora; sin datos, las condiciones de la financiadora
        try:
            sale = await create_financed_sale(db, document.tenant_id, provider, customer.name, label(document), document.doc_date, [{
            "sku": products[line.product_id].sku, "product_name": line.description, "quantity": line.quantity,
            "unit_price": line.unit_price * (1 - line.discount_pct / 100) * (1 + line.tax_rate / 100), "unit_cost": line.unit_cost,
        } for line in lines], document.exchange_rate, count=terms.get("installments"), total=totals(lines, False, document.exchange_rate)["total"],
                down=None if terms.get("down_payment") is None else Decimal(str(terms["down_payment"])),
                level=terms.get("level"), provider_ref=terms.get("provider_ref"))
        except ValueError as error:
            raise DocumentError(str(error)) from None
        document.financed_sale_id = sale.id
    document.status = DocumentStatus.CONFIRMED
    document.confirmed_at = datetime.now(UTC)
    if document.kind == DocumentKind.INVOICE:
        from app.services.commissions import freeze_invoice

        await freeze_invoice(db, document)
    if document.kind == DocumentKind.INVOICE and document.payment_method == PaymentMethod.CASH:
        from app.services.receivables import CASH_METHOD, register_payment

        await db.flush()
        total = doc_totals(document, lines)["total"]
        divisas = document.igtf_applies  # con IGTF el cliente pagó en divisas; si no, en Bs
        await register_payment(db, document.tenant_id, document.customer_id, document.doc_date, document.doc_date,
                               "USD" if divisas else "VES", total if divisas else money(total * document.exchange_rate),
                               document.exchange_rate, CASH_METHOD, label(document), allocations=[(document.id, total)],
                               source_document_id=document.id)


async def cancel(db: AsyncSession, document: SalesDocument):
    await lock_tenant(db, document.tenant_id)
    await db.refresh(document)
    if document.status == DocumentStatus.CANCELLED:
        raise DocumentError(f"{label(document)} ya está anulado.")
    child = await db.scalar(select(SalesDocument).where(SalesDocument.source_id == document.id,
                                                       SalesDocument.status != DocumentStatus.CANCELLED).limit(1))
    if child is not None:
        raise DocumentError(f"Primero anula {label(child)}, que sale de este documento.")
    if document.financed_sale_id:
        from app.models import FinancedInstallment

        paid = await db.scalar(select(func.count()).select_from(FinancedInstallment).where(
            FinancedInstallment.sale_id == document.financed_sale_id, FinancedInstallment.paid_date.is_not(None)))
        if paid:  # no se borran cobros sin dejar rastro: primero se deshacen, a la vista, en Ventas financiadas
            raise DocumentError(f"{label(document)} tiene {paid} {'cuota cobrada' if paid == 1 else 'cuotas cobradas'} (incluida la inicial, si se cobró). "
                                "Deshaz esos cobros en Ventas financiadas y luego anula la nota.")
    if document.kind == DocumentKind.INVOICE:
        active_return = await db.scalar(select(Return).where(
            Return.invoice_id == document.id, Return.status != DocumentStatus.CANCELLED).limit(1))
        if active_return is not None:
            raise DocumentError(f"Primero anula la devolución NC-{active_return.number:05d}.")
        from app.models import ReturnAllocation

        received_credit = await db.scalar(select(ReturnAllocation).where(ReturnAllocation.document_id == document.id).limit(1))
        if received_credit is not None:
            raise DocumentError("Esta nota tiene crédito aplicado desde otra devolución. Quita esa aplicación primero.")
        from app.services.receivables import release_invoice

        await release_invoice(db, document)
    moves = list(await db.scalars(select(StockMove).where(StockMove.document_id == document.id, StockMove.kind == "dispatch")))
    if moves:
        valuation = await tenant_valuation(db, document.tenant_id)
        for move in moves:
            if valuation in {"fifo", "lifo"}:
                slices = list(await db.scalars(select(InventoryLayerConsumption).join(
                    InventoryLayer, InventoryLayer.id == InventoryLayerConsumption.layer_id)
                    .where(InventoryLayerConsumption.move_id == move.id).order_by(InventoryLayer.seq.asc())))
                if slices:
                    for item in slices:
                        layer = await db.get(InventoryLayer, item.layer_id)
                        if layer.active:
                            layer.remaining += item.quantity
                        else:
                            await add_layer(db, document.tenant_id, move.product_id, layer.warehouse_id,
                                            item.quantity, item.unit_cost)
                else:
                    await add_layer(db, document.tenant_id, move.product_id, move.warehouse_id,
                                    -move.quantity, move.unit_cost)
            product = await db.get(Product, move.product_id)
            await move_stock(db, document.tenant_id, product, move.warehouse_id, -move.quantity,
                             move.unit_cost, "return", document.id, f"Anulación {label(document)}", skip_layers=True)
            if valuation in {"fifo", "lifo"}:
                await refresh_layer_cost(db, document.tenant_id, product)
    if document.financed_sale_id:
        await db.execute(delete(FinancedSale).where(FinancedSale.id == document.financed_sale_id))
        document.financed_sale_id = None
    from app.core.access import business_today

    document.cancellation_date = business_today()
    document.cancelled_at = datetime.now(UTC)
    document.status = DocumentStatus.CANCELLED


async def convert(db: AsyncSession, source: SalesDocument, kind: DocumentKind, rate: Decimal, rate_source: str, doc_date) -> SalesDocument:
    await lock_tenant(db, source.tenant_id)
    await db.refresh(source)
    if kind not in NEXT[source.kind]:
        raise DocumentError(f"{label(source)} no se puede convertir en ese documento.")
    # un pedido se despacha por nota de salida o se entrega directo, nunca ambos (también desde una salida de ese pedido)
    await split_order(db, source, kind if source.kind == DocumentKind.ORDER else None)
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
        financing_terms=source.financing_terms, igtf_applies=source.igtf_applies, igtf_base=source.igtf_base, notes=source.notes)
    db.add(target)
    await db.flush()
    db.add_all(SalesDocumentLine(document_id=target.id, position=line.position, product_id=line.product_id,
                                 description=line.description, quantity=line.quantity, unit_price=line.unit_price,
                                 discount_pct=line.discount_pct, tax_rate=line.tax_rate, unit_cost=line.unit_cost,
                                 source_line_id=line.id)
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
