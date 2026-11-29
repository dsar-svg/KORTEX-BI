from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.adapters.base import Snapshot
from app.adapters.odoo17 import Odoo17Adapter
from app.adapters.profit_plus import ProfitPlusAdapter
from app.core.access import business_today
from app.core.sales_channels import SalesChannel, SalesChannelRule, normalize_source
from app.core.security import decrypt_erp_key
from app.models import (
    ERPConnection, ERPType, FinancePayable, FinancePosition, InvoiceSettlement, InvoiceStatus, Tenant,
    UnifiedInvoice, UnifiedInvoiceLine, UnifiedProduct, WarehouseStock,
)


def connector_adapter(connection: ERPConnection, tenant: Tenant):
    if connection.erp_type == ERPType.PROFIT_PLUS:
        return ProfitPlusAdapter()
    mapping = {}
    if tenant.has_dual_sales_channels:
        mapping = {normalize_source(value): channel for channel, values in (
            (SalesChannel.WHOLESALE, tenant.wholesale_erp_values), (SalesChannel.RETAIL, tenant.retail_erp_values),
        ) for value in values}
    return Odoo17Adapter(
        connection.url, connection.db_name, connection.username,
        decrypt_erp_key(connection.encrypted_api_key, connection.tenant_id),
        sales_channel_rule=SalesChannelRule(tenant.sales_channel_rule), sales_channel_mapping=mapping,
    )


async def upsert(db: AsyncSession, model, rows: list[dict]) -> dict[str, UUID]:
    ids = {}
    for offset in range(0, len(rows), 500):
        statement = insert(model).values(rows[offset:offset + 500])
        patch = {key: statement.excluded[key] for key in rows[0] if key not in {"id", "tenant_id", "external_id"}}
        result = await db.execute(statement.on_conflict_do_update(
            index_elements=["tenant_id", "external_id"], set_=patch,
        ).returning(model.external_id, model.id))
        ids.update(result.tuples().all())
    return ids


async def bulk_insert(db: AsyncSession, model, rows: list[dict]):
    for offset in range(0, len(rows), 1000):
        await db.execute(insert(model), rows[offset:offset + 1000])


async def persist_snapshot(db: AsyncSession, tenant: Tenant, snapshot: Snapshot):
    if snapshot.currency != tenant.base_currency:
        raise ValueError("La moneda base de Odoo no coincide con la moneda de la empresa.")
    tenant_id, today = tenant.id, business_today()
    product_ids = await upsert(db, UnifiedProduct, [
        dict(id=uuid4(), tenant_id=tenant_id, external_id=item.external_id, sku=item.sku, name=item.name,
             category=item.category, cost_price=item.cost_price, sale_price=item.sale_price,
             current_stock=sum(item.stock.values()), last_sale_date=None)
        for item in snapshot.products
    ])
    invoice_ids = await upsert(db, UnifiedInvoice, [
        dict(id=uuid4(), tenant_id=tenant_id, external_id=item.external_id, invoice_number=item.invoice_number,
             customer_name=item.customer_name, salesperson_name=item.salesperson_name,
             warehouse_name=item.warehouse_name, invoice_date=item.invoice_date, due_date=item.due_date,
             sales_channel=item.sales_channel if tenant.has_dual_sales_channels else None,
             total_amount=item.total_amount, amount_due=item.amount_due,
             total_margin=sum(line.line_margin for line in item.lines),
             status=InvoiceStatus.PAID if item.amount_due <= 0 else (
                 InvoiceStatus.OVERDUE if item.due_date < today else InvoiceStatus.OPEN))
        for item in snapshot.invoices
    ])
    await db.execute(delete(UnifiedInvoiceLine).where(UnifiedInvoiceLine.tenant_id == tenant_id))
    await db.execute(delete(WarehouseStock).where(WarehouseStock.tenant_id == tenant_id))
    await db.execute(delete(UnifiedInvoice).where(
        UnifiedInvoice.tenant_id == tenant_id, ~UnifiedInvoice.id.in_(invoice_ids.values())))
    await db.execute(delete(UnifiedProduct).where(
        UnifiedProduct.tenant_id == tenant_id, ~UnifiedProduct.id.in_(product_ids.values())))
    await bulk_insert(db, WarehouseStock, [
        dict(tenant_id=tenant_id, product_id=product_ids[item.external_id], warehouse_name=warehouse, available=available)
        for item in snapshot.products for warehouse, available in item.stock.items()
    ])
    await bulk_insert(db, UnifiedInvoiceLine, [
        dict(id=uuid4(), tenant_id=tenant_id, invoice_id=invoice_ids[item.external_id],
             product_id=product_ids.get(line.product_external_id), quantity=line.quantity, unit_price=line.unit_price,
             unit_cost=line.unit_cost, subtotal=line.subtotal, line_margin=line.line_margin)
        for item in snapshot.invoices for line in item.lines
    ])
    last_sale = select(UnifiedInvoiceLine.product_id, func.max(UnifiedInvoice.invoice_date).label("day")).join(
        UnifiedInvoice, (UnifiedInvoice.id == UnifiedInvoiceLine.invoice_id)
        & (UnifiedInvoice.tenant_id == UnifiedInvoiceLine.tenant_id),
    ).where(UnifiedInvoiceLine.tenant_id == tenant_id).group_by(UnifiedInvoiceLine.product_id).subquery()
    await db.execute(update(UnifiedProduct).where(
        UnifiedProduct.tenant_id == tenant_id, UnifiedProduct.id == last_sale.c.product_id,
    ).values(last_sale_date=last_sale.c.day))
    await db.execute(delete(InvoiceSettlement).where(InvoiceSettlement.tenant_id == tenant_id))
    await db.execute(delete(FinancePayable).where(FinancePayable.tenant_id == tenant_id))
    finance = snapshot.finance
    await db.merge(FinancePosition(
        tenant_id=tenant_id, cash_balance=finance.cash_balance if finance else None,
        payables_available=finance is not None and finance.payables is not None,
    ))
    if finance:
        await bulk_insert(db, FinancePayable, [
            dict(tenant_id=tenant_id, due_date=day, amount_due=balance)
            for day, balance in (finance.payables or {}).items()
        ])
        await bulk_insert(db, InvoiceSettlement, [
            dict(tenant_id=tenant_id, invoice_id=invoice_ids[external_id], paid_date=day)
            for external_id, day in finance.settled_invoices.items() if external_id in invoice_ids
        ])


def sync_time() -> datetime:
    return datetime.now(timezone.utc)
