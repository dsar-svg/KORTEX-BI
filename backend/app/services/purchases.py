"""Compras a proveedores: numeración, totales, confirmación (inventario + deuda/pago) y anulación."""
from datetime import timedelta
from decimal import Decimal, localcontext
from types import SimpleNamespace
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (DocumentStatus, InventoryLayer, PaymentMethod, Product, Purchase, PurchaseLine, StockMove,
                        Supplier, SupplierPayment)
from app.services.documents import (DocumentError, lock_tenant, money, move_stock, refresh_layer_cost, tenant_valuation,
                                    totals)

ZERO = Decimal(0)


def label(purchase: Purchase) -> str:
    return f"COM-{purchase.number:05d}"


def purchase_totals(lines, rate: Decimal) -> dict:
    from app.services.payables import MAX_MONEY

    with localcontext() as ctx:
        ctx.prec = 50
        adapted = [SimpleNamespace(quantity=line.quantity, unit_price=line.unit_price, discount_pct=ZERO,
                                   tax_rate=line.tax_rate, unit_cost=ZERO) for line in lines]
        result = totals(adapted, False, rate)
        if result["total"] >= MAX_MONEY or result["total_bs"] >= MAX_MONEY:
            raise DocumentError("El total de la compra supera el máximo admitido (16 dígitos enteros).")
        return {key: result[key] for key in ("subtotal", "tax", "total", "total_bs")}


async def next_purchase_number(db: AsyncSession, tenant_id: UUID) -> int:
    await db.execute(text("select pg_advisory_xact_lock(hashtext(:key))"), {"key": f"purchase:{tenant_id}"})
    current = await db.scalar(select(func.max(Purchase.number)).where(Purchase.tenant_id == tenant_id))
    return (current or 0) + 1


async def lines_of(db: AsyncSession, purchase_id: UUID) -> list[PurchaseLine]:
    return list(await db.scalars(select(PurchaseLine).where(PurchaseLine.purchase_id == purchase_id)
                                 .order_by(PurchaseLine.position)))


async def confirm_purchase(db: AsyncSession, purchase: Purchase):
    await lock_tenant(db, purchase.tenant_id)
    await db.refresh(purchase)
    if purchase.status != DocumentStatus.DRAFT:
        raise DocumentError(f"{label(purchase)} ya está {'confirmada' if purchase.status == DocumentStatus.CONFIRMED else 'anulada'}.")
    supplier = await db.get(Supplier, purchase.supplier_id)
    if supplier is None or supplier.tenant_id != purchase.tenant_id or not supplier.is_active:
        raise DocumentError("El proveedor no existe o está inactivo.")
    lines = await lines_of(db, purchase.id)
    if not lines:
        raise DocumentError("La compra no tiene productos.")
    purchase_totals(lines, purchase.exchange_rate)  # valida el rango antes de tocar inventario o saldos
    if purchase.payment_method == PaymentMethod.CREDIT and purchase.due_date is None:
        purchase.due_date = purchase.doc_date + timedelta(days=supplier.credit_days)
    for line in lines:
        product = await db.get(Product, line.product_id)
        if product is None or product.tenant_id != purchase.tenant_id:
            raise DocumentError("Algún producto no existe en esta empresa.")
        await move_stock(db, purchase.tenant_id, product, purchase.warehouse_id, line.quantity, line.unit_price,
                         "purchase", note=label(purchase), purchase_id=purchase.id)
    purchase.status = DocumentStatus.CONFIRMED
    if purchase.payment_method == PaymentMethod.CASH:
        from app.services.payables import register_payment
        from app.services.receivables import CASH_METHOD

        await db.flush()
        summary = purchase_totals(lines, purchase.exchange_rate)
        if summary["total"] > 0:
            if purchase.payment_currency == "VES" and summary["total_bs"] <= 0:
                raise DocumentError("El total en Bs redondea a cero; usa USD como moneda de pago de contado.")
            amount = summary["total"] if purchase.payment_currency == "USD" else summary["total_bs"]
            await register_payment(
                db, purchase.tenant_id, purchase.supplier_id, purchase.doc_date, purchase.doc_date,
                purchase.payment_currency, amount, purchase.exchange_rate, CASH_METHOD, label(purchase),
                allocations=[(purchase.id, summary["total"])], source_purchase_id=purchase.id, amount_usd=summary["total"])


async def cancel_purchase(db: AsyncSession, purchase: Purchase):
    await lock_tenant(db, purchase.tenant_id)
    await db.refresh(purchase)
    if purchase.status == DocumentStatus.CANCELLED:
        raise DocumentError(f"{label(purchase)} ya está anulada.")
    valuation = await tenant_valuation(db, purchase.tenant_id)
    from app.services.payables import release_purchase

    await release_purchase(db, purchase)
    moves = list(await db.scalars(select(StockMove).where(StockMove.purchase_id == purchase.id, StockMove.kind == "purchase")))
    intact_layers = {}
    if valuation in {"fifo", "lifo"}:
        for move in moves:
            layers = list(await db.scalars(select(InventoryLayer).where(InventoryLayer.move_id == move.id)))
            if any(layer.remaining < layer.quantity_in for layer in layers):
                product = await db.get(Product, move.product_id)
                raise DocumentError(f"No se puede anular {label(purchase)} porque parte de {product.name} ya salió del inventario "
                                    f"con valuación {valuation.upper()}.")
            intact = next((layer for layer in layers if layer.active and layer.remaining == layer.quantity_in), None)
            if intact is not None:
                intact_layers[move.id] = intact
    touched_products = set()
    for move in moves:
        product = await db.get(Product, move.product_id)
        if move.id in intact_layers:
            intact_layers[move.id].active = False
        await move_stock(db, purchase.tenant_id, product, move.warehouse_id, -move.quantity,
                         move.unit_cost if valuation == "average" else intact_layers[move.id].unit_cost if move.id in intact_layers else None,
                         "return", note=f"Anulación {label(purchase)}", purchase_id=purchase.id,
                         skip_layers=move.id in intact_layers)
        touched_products.add(product.id)
    if valuation in {"fifo", "lifo"}:
        for product_id in touched_products:
            await refresh_layer_cost(db, purchase.tenant_id, await db.get(Product, product_id))
    purchase.status = DocumentStatus.CANCELLED


if __name__ == "__main__":
    lines = [SimpleNamespace(quantity=Decimal(2), unit_price=Decimal("12.50"), tax_rate=Decimal(16)),
             SimpleNamespace(quantity=Decimal(1), unit_price=Decimal(10), tax_rate=Decimal(0))]
    result = purchase_totals(lines, Decimal("937.3539"))
    assert result["subtotal"] == Decimal("35.00") and result["tax"] == Decimal("4.00")
    assert result["total"] == Decimal("39.00") and result["total_bs"] == Decimal("36556.80")
    print("ok")
