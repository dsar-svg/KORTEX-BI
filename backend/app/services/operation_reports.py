"""Read-only relations for native ERP analytics. The connected snapshots stay untouched."""
from datetime import timedelta
from decimal import Decimal
import json

from sqlalchemy import Date, Integer, Numeric, String, Uuid, func, select, text
from sqlalchemy.orm import aliased

from app.core.access import modules_for
from app.models import (CashAccount, FinancePosition, HistoryEntry, Role, UnifiedInvoice,
                        FinancedInstallment, FinancedSale, Payment, PaymentAllocation, SupplierPayment, SupplierPaymentAllocation,
                        UnifiedInvoiceLine, UnifiedProduct, Warehouse, WarehouseStock)
from app.services import payables, receivables, treasury
from app.services.finance_planning import operations_plan


async def native_source(db, tenant, company_id=None):
    if tenant.product_type != "erp" or tenant.is_demo or company_id is not None:
        return False
    # Legacy installations can still hold an external snapshot. Never add it to native data.
    if tenant.erp_companies:
        return False
    external = await db.scalar(select(FinancePosition.tenant_id).where(
        FinancePosition.tenant_id == tenant.id).limit(1))
    return not external


async def warehouse_names(db, tenant, user):
    names = set(await db.scalars(select(Warehouse.name).where(Warehouse.tenant_id == tenant.id)))
    names.update(await db.scalars(select(HistoryEntry.data["Almacen"].astext).where(
        HistoryEntry.tenant_id == tenant.id, HistoryEntry.kind == "historicas").distinct()))
    if user.role != Role.OWNER_ADMIN:
        names.intersection_update((user.company_warehouses or {}).get("0", [])
                                  if user.company_warehouses is not None else user.allowed_warehouses)
    return sorted(names - {None})


# Include opening notes for current receivables only. A return is a negative movement
# on its own date. Financing conditions never constitute a second invoice.
DOCUMENTS = """
SELECT d.id, d.tenant_id, 0 AS erp_company_id, c.name AS customer_name,
       d.salesperson AS salesperson_name, w.name AS warehouse_name, w.channel AS sales_channel,
       d.doc_date AS invoice_date, coalesce(d.due_date,d.doc_date) AS due_date,
       coalesce(d.opening_ref,coalesce(nullif(d.series,''),'NE') || '-' || lpad(d.number::text,greatest(5,length(d.number::text)),'0')) AS invoice_number,
       coalesce((CAST(:balances AS jsonb)->>CAST(d.id AS text))::numeric,0) AS amount_due,
       CASE WHEN d.opening_ref IS NULL THEN 'sale' ELSE 'opening' END AS external_id, 'KÓRTEX ERP' AS origin
FROM sales_documents d JOIN customers c ON c.id=d.customer_id AND c.tenant_id=d.tenant_id
JOIN warehouses w ON w.id=d.warehouse_id AND w.tenant_id=d.tenant_id
WHERE d.tenant_id=:tenant AND d.kind='invoice' AND d.status='confirmed'
UNION ALL
SELECT r.id,r.tenant_id,0,c.name,d.salesperson,w.name,w.channel,r.doc_date,r.doc_date,
       'NC-' || r.number,0,'adjustment','KÓRTEX ERP'
FROM returns r JOIN sales_documents d ON d.id=r.invoice_id AND d.tenant_id=r.tenant_id
JOIN customers c ON c.id=r.customer_id AND c.tenant_id=r.tenant_id
JOIN warehouses w ON w.id=r.warehouse_id AND w.tenant_id=r.tenant_id
WHERE r.tenant_id=:tenant AND r.status='confirmed' AND d.status='confirmed' AND d.opening_ref IS NULL
UNION ALL
SELECT h.id,h.tenant_id,0,h.data->>'Cliente',h.data->>'Vendedor',h.data->>'Almacen',
       CASE h.data->>'Canal' WHEN 'MAYOR' THEN 'wholesale' ELSE 'retail' END,
       h.sale_date,h.sale_date,h.document,0,
       CASE h.data->>'Estado' WHEN 'VENTA' THEN 'sale' ELSE 'adjustment' END,'Histórico · ' || h.source
FROM history_entries h WHERE h.tenant_id=:tenant AND h.kind='historicas'
"""

LINES = """
WITH raw AS (
    SELECT d.id AS invoice_id,d.tenant_id,p.sku AS product_id,l.quantity,l.unit_cost,
           l.quantity*l.unit_price*(1-l.discount_pct/100) AS net,l.position AS pos
    FROM sales_documents d JOIN sales_document_lines l ON l.document_id=d.id
    JOIN products p ON p.id=l.product_id AND p.tenant_id=d.tenant_id
    WHERE d.tenant_id=:tenant AND d.kind='invoice' AND d.status='confirmed' AND d.opening_ref IS NULL
    UNION ALL
    SELECT r.id,r.tenant_id,p.sku,-l.quantity,l.unit_cost,
           -l.quantity*l.unit_price*(1-l.discount_pct/100),l.position
    FROM returns r JOIN return_lines l ON l.return_id=r.id
    JOIN products p ON p.id=l.product_id AND p.tenant_id=r.tenant_id
    WHERE r.tenant_id=:tenant AND r.status='confirmed'
    UNION ALL
    SELECT h.id,h.tenant_id,x->>'SKU',sgn*(x->>'Cantidad')::numeric,(x->>'Costo')::numeric/rate,
           sgn*((x->>'Cantidad')::numeric*(x->>'Precio')::numeric-(x->>'Descuento')::numeric)/rate,ord
    FROM history_entries h
    CROSS JOIN LATERAL jsonb_array_elements(h.data->'lines') WITH ORDINALITY AS lines(x,ord)
    CROSS JOIN LATERAL (SELECT CASE WHEN h.data->>'Moneda'='VES' THEN (h.data->>'Tasa')::numeric ELSE 1 END AS rate,
                               CASE WHEN h.data->>'Estado'='VENTA' THEN 1 ELSE -1 END AS sgn) conv
    WHERE h.tenant_id=:tenant AND h.kind='historicas'
), ranked AS (
    SELECT *,row_number() OVER (PARTITION BY invoice_id ORDER BY pos,product_id) AS rn,
           sum(net) OVER (PARTITION BY invoice_id) AS doc_net,
           sum(quantity*unit_cost) OVER (PARTITION BY invoice_id) AS doc_cost
    FROM raw
), adjusted AS (
    SELECT *,net + CASE WHEN rn=1 THEN round(doc_net,2)-doc_net ELSE 0 END AS subtotal,
           quantity*unit_cost + CASE WHEN rn=1 THEN round(doc_cost,2)-doc_cost ELSE 0 END AS cost
    FROM ranked
)
SELECT invoice_id,tenant_id,product_id,quantity,unit_cost,subtotal,subtotal-cost AS line_margin FROM adjusted
"""

PRODUCTS = """
SELECT sku AS id,tenant_id,sku,name,category,unit_cost AS cost_price,price AS sale_price FROM products
WHERE tenant_id=:tenant AND sku <> 'SALDO-INICIAL'
UNION ALL
SELECT DISTINCT x->>'SKU',h.tenant_id,x->>'SKU',x->>'SKU','Histórico',0,0
FROM history_entries h CROSS JOIN LATERAL jsonb_array_elements(h.data->'lines') AS x
WHERE h.tenant_id=:tenant AND h.kind='historicas'
AND NOT EXISTS (SELECT 1 FROM products p WHERE p.tenant_id=h.tenant_id AND p.sku=x->>'SKU')
"""

STOCK = """
SELECT p.sku AS product_id,p.tenant_id,0 AS erp_company_id,w.name AS warehouse_name,s.quantity AS available,
       coalesce(layers.value,s.quantity*p.unit_cost) AS valuation
FROM stock s JOIN products p ON p.id=s.product_id JOIN warehouses w ON w.id=s.warehouse_id AND w.tenant_id=p.tenant_id
JOIN tenants t ON t.id=p.tenant_id
LEFT JOIN LATERAL (
    SELECT sum(l.remaining*l.unit_cost) AS value FROM inventory_layers l
    WHERE t.valuation_method <> 'average' AND l.tenant_id=p.tenant_id AND l.product_id=p.id
          AND l.warehouse_id=w.id AND l.active AND l.remaining>0
) layers ON true
WHERE p.tenant_id=:tenant AND p.is_active AND p.sku <> 'SALDO-INICIAL'
AND (CAST(:channel AS text) IS NULL OR w.channel=CAST(:channel AS text))
"""


def relations(tenant, channel, balances):
    def relation(model, sql, query_name, params, **columns):
        query = text(sql).bindparams(tenant=tenant.id, **params).columns(**columns).cte(query_name)
        return aliased(model, query, adapt_on_names=True)

    invoices = relation(UnifiedInvoice, DOCUMENTS, "op_documents", {"balances": json.dumps(balances)},
                        id=Uuid, tenant_id=Uuid, erp_company_id=Integer, customer_name=String,
                        salesperson_name=String, warehouse_name=String, sales_channel=String,
                        invoice_date=Date, due_date=Date, invoice_number=String, amount_due=Numeric, external_id=String, origin=String)
    lines = relation(UnifiedInvoiceLine, LINES, "op_lines", {}, invoice_id=Uuid, tenant_id=Uuid,
                     product_id=String, quantity=Numeric, unit_cost=Numeric, subtotal=Numeric, line_margin=Numeric)
    products = relation(UnifiedProduct, PRODUCTS, "op_products", {}, id=String, tenant_id=Uuid, sku=String,
                        name=String, category=String, cost_price=Numeric, sale_price=Numeric)
    stock = relation(WarehouseStock, STOCK, "op_stock", {"channel": channel}, product_id=String,
                     tenant_id=Uuid, erp_company_id=Integer, warehouse_name=String, available=Numeric, valuation=Numeric)
    return invoices, lines, products, stock


async def open_balances(db, tenant_id, today):
    rows = await receivables.invoices(db, tenant_id, today)
    return {str(r["id"]): str(r["balance"]) for r in rows}


async def payment_days(service):
    invoice = service.models[0]
    receipts = (select(invoice.id, invoice.invoice_date, invoice.amount_due, Payment.paid_date,
                       func.sum(PaymentAllocation.amount_usd).label("amount"))
                .select_from(invoice).join(PaymentAllocation, PaymentAllocation.document_id == invoice.id)
                .join(Payment, Payment.id == PaymentAllocation.payment_id)
                .where(*service.sales_period, Payment.tenant_id == service.tenant.id,
                       ~Payment.is_cancelled, Payment.paid_date <= service.today)
                .group_by(invoice.id, invoice.invoice_date, invoice.amount_due, Payment.paid_date)
                .order_by(invoice.id, Payment.paid_date))
    previous, settled, intervals = {}, {}, []
    weighted = amount = Decimal(0)
    for doc, issued, balance, paid, value in await service.db.execute(receipts):
        days = max(0, (paid - issued).days)
        if doc in previous:
            intervals.append((paid - previous[doc]).days)
        previous[doc] = paid
        if not balance:
            settled[doc] = days
        weighted += days * value
        amount += value
    data = {"average_collection_days": sum(settled.values()) / len(settled) if settled else None}
    if service.advanced:
        data.update(average_installment_gap=sum(intervals) / len(intervals) if intervals else None,
                    installment_interval_count=len(intervals), weighted_receipt_days=weighted / amount if amount else None)
    return data


async def company_finance(service, metrics, data):
    db, tenant_id, today = service.db, service.tenant.id, service.today
    purchases, _ = await payables.payables_snapshot(db, tenant_id, today, open_only=False)
    due = [r for r in purchases if r["balance"] > 0 and r["doc_date"] <= today]
    metrics["payable"] = sum(r["balance"] for r in due)
    metrics["overdue_payable"] = sum(r["balance"] for r in due if r["due_date"] < today)
    data["payables"] = [{k: row[k] for k in ("supplier", "number", "due_date", "balance")} for row in due]
    if service.advanced:
        paid_dates = dict((await db.execute(select(SupplierPaymentAllocation.purchase_id,
            func.max(SupplierPayment.paid_date)).join(SupplierPayment, SupplierPayment.id == SupplierPaymentAllocation.payment_id)
            .where(SupplierPayment.tenant_id == tenant_id, ~SupplierPayment.is_cancelled, SupplierPayment.paid_date <= today)
            .group_by(SupplierPaymentAllocation.purchase_id))).all())
        periods = [(paid_dates[r["id"]] - r["doc_date"]).days for r in purchases if r["balance"] <= 0
                   and service.start <= r["doc_date"] <= service.end and r["id"] in paid_dates]
        metrics["average_vendor_payment_days"] = sum(periods) / len(periods) if periods else None
    plan = await operations_plan(db, tenant_id, today, 30, 0)
    metrics["available_liquidity"] = plan["opening_balance"]
    metrics["financed_receivable"] = await db.scalar(select(func.coalesce(func.sum(FinancedInstallment.amount_usd), 0))
        .join(FinancedSale, FinancedSale.id == FinancedInstallment.sale_id)
        .where(FinancedSale.tenant_id == tenant_id, FinancedSale.sale_date <= today, FinancedInstallment.paid_date.is_(None)))
    data["cashflow"] = [{"period": f"Semana {i}", "amount": w["receipts"], "outflow": w["payments"]}
                        for i, w in enumerate(plan["weeks"], 1)]
    data["cash_accounts"] = []
    for account in await db.scalars(select(CashAccount).where(CashAccount.tenant_id == tenant_id).order_by(CashAccount.name)):
        before = await treasury.account_totals(db, account, service.start - timedelta(days=1))
        after = await treasury.account_totals(db, account, service.end)
        income, outflow = (after[k] - before[k] for k in ("income", "outflow"))
        if account.is_active or income or outflow:
            data["cash_accounts"].append({"account": account.name, "currency": account.currency,
                "opening": before["closing"], "income": income, "outflow": outflow,
                "net": income - outflow, "closing": after["closing"]})


async def finance(service, metrics, buckets, projection, company_position):
    rep = service.user.role == Role.SALES_REP
    if rep:
        buckets.pop("Por vencer")
    else:
        metrics.update(await payment_days(service))
        if service.advanced and service.margins and "inventario" in modules_for(service.user, service.tenant):
            metrics["inventory_days"] = (await service.inventory())["metrics"]["inventory_days"]
    data = {"metrics": metrics, "aging": [{"period": k, "amount": v} for k, v in buckets.items()],
            "cashflow": [{"period": f"Semana {i + 1}", "amount": projection.get(i, 0)} for i in range(5)] if not rep else [],
            "overdue_invoices": await service.overdue_rows(), "overdue_customers": await service.overdue_customers()}
    if rep:
        data["overdue_30_invoices"] = await service.overdue_rows(30)
    if company_position and service.margins:
        await company_finance(service, metrics, data)
    return data
