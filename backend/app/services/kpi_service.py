from datetime import date, timedelta
from decimal import Decimal

import pandas as pd
from fastapi import HTTPException
from sqlalchemy import and_, case, distinct, func, inspect, literal, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.access import business_today, company_scope, modules_for, report_predicates
from app.core.sales_channels import SalesChannel
from app.models import FinancePayable, FinancePosition, InvoiceSettlement, PlanTier, Role, Tenant, VendorSettlement
from app.models import UnifiedInvoice as Invoice, UnifiedInvoiceLine as Line
from app.models import UnifiedProduct as Product, User, WarehouseStock as Stock
from app.services.finance_planning import collection_timing
from app.services import operation_reports


async def records(db, query):
    return [dict(row) for row in (await db.execute(query)).mappings()]


CONNECTED = (Invoice, Line, Product, Stock)


class Analytics:
    @classmethod
    async def for_report(cls, db, user, tenant, start, end, warehouse, channel, company_id, module, source="auto"):
        native = await operation_reports.native_source(db, tenant, company_id)
        if source == "operations" and not native:
            if (tenant.product_type != "erp" or tenant.is_demo or company_id is not None
                    or user.role != Role.OWNER_ADMIN):
                raise HTTPException(403, "Operación no está disponible en este alcance.")
            native = True
        balances = {}
        if native and module in {"pulso", "finanzas", "clientes"}:
            balances = await operation_reports.open_balances(db, tenant.id, business_today())
        models = operation_reports.relations(tenant, channel, balances) if native else CONNECTED
        return cls(db, user, tenant, start, end, warehouse, channel, company_id, models=models)

    async def available(self):
        from app.services.sync_service import has_snapshot
        return self.native or await has_snapshot(self.db, self.tenant.id, self.company_ids)

    def __init__(self, db: AsyncSession, user: User, tenant: Tenant, start: date, end: date,
                 warehouse: str | None, channel: SalesChannel | None = None, company_id: int | None = None, *, models=CONNECTED):
        self.models = models
        self.native = models is not CONNECTED
        self.currency = "USD" if self.native else tenant.base_currency
        Invoice, Line, Product, Stock = models
        self.db, self.user, self.tenant = db, user, tenant
        self.warehouse, self.today = warehouse, business_today()
        self.start, self.end = start, end
        self.channel = channel
        self.company_ids = [0] if self.native and user.role == Role.OWNER_ADMIN else company_scope(tenant, user, company_id)
        accessible = report_predicates(Invoice, user, self.company_ids, warehouse)
        excluded_ids = [] if self.native else tenant.sales_exclusion_ids
        exclusions = [
            or_(column.is_(None), column.not_in(excluded_ids))
            for column in (Invoice.erp_partner_id, Invoice.erp_commercial_partner_id, Invoice.erp_salesperson_partner_id)
        ] if excluded_ids else []
        self.base_scope = [*accessible, *exclusions]
        self.ticket = Invoice.id
        self.cost = Line.unit_cost * Line.quantity
        if self.native:
            self.base_scope.append(Invoice.external_id != "opening")
            self.ticket = case((Invoice.external_id == "sale", Invoice.id))
            self.cost = Line.subtotal - Line.line_margin
        channel_filter = [Invoice.sales_channel == channel] if channel is not None else []
        self.scope = [*accessible, *channel_filter]
        self.sales_scope = [*self.base_scope, *channel_filter]
        self.period = [*self.scope, Invoice.invoice_date.between(start, end)]
        self.sales_period = [*self.sales_scope, Invoice.invoice_date.between(start, end)]
        self.margins = user.can_view_margins
        self.advanced = tenant.plan_tier != PlanTier.PULSO
        self.line_join = and_(Line.invoice_id == Invoice.id, Line.tenant_id == Invoice.tenant_id)
        self.product_join = and_(Line.product_id == Product.id, Line.tenant_id == Product.tenant_id)

    async def revenue(self):
        Invoice, Line, Product, Stock = self.models
        columns = [Invoice.invoice_date.label("day"), func.coalesce(func.sum(Line.subtotal), 0).label("sales")]
        if self.margins:
            columns.append(func.coalesce(func.sum(self.cost), 0).label("costs"))
        daily = await records(self.db, select(*columns).select_from(Invoice).outerjoin(Line, self.line_join)
                              .where(*self.sales_period).group_by(Invoice.invoice_date).order_by(Invoice.invoice_date))
        totals = {"sales": sum(row["sales"] for row in daily)}
        if self.margins:
            totals.update(costs=sum(row["costs"] for row in daily))
        trend = []
        if daily:
            frame = pd.DataFrame(daily)
            frame["period"] = pd.to_datetime(frame.pop("day")).dt.to_period("D" if (self.end - self.start).days < 31 else "W-SUN" if (self.end - self.start).days <= 90 else "M").dt.start_time.dt.strftime("%d/%m")
            trend = frame.groupby("period", sort=False, as_index=False).sum().to_dict("records")
        invoice_columns = [func.count(self.ticket).label("count")]
        if self.margins and not self.native:
            invoice_columns.append(func.coalesce(func.sum(Invoice.total_margin), 0).label("profit"))
        invoice_totals = (await records(self.db, select(*invoice_columns).where(*self.sales_period)))[0]
        totals["average_ticket"] = totals["sales"] / invoice_totals["count"] if invoice_totals["count"] else 0
        if self.margins:
            totals["profit"] = totals["sales"] - totals["costs"] if self.native else invoice_totals["profit"]
            totals["margin_rate"] = 100 * totals["profit"] / totals["sales"] if totals["sales"] else 0
        days = (self.end - self.start).days + 1
        previous = await self.db.scalar(select(func.coalesce(func.sum(Line.subtotal), 0)).select_from(Line)
                                        .join(Invoice, self.line_join).where(
            *self.sales_scope, Invoice.invoice_date.between(self.start - timedelta(days=days), self.start - timedelta(days=1))))
        totals["sales_change"] = 100 * (totals["sales"] - previous) / previous if previous else None
        return totals, trend

    async def product_groups(self, grouped_by, label, limit, include_stock=False):
        Invoice, Line, Product, Stock = self.models
        fields = [grouped_by.label(label), func.sum(Line.subtotal).label("sales"), func.sum(Line.quantity).label("units")]
        groupings = [grouped_by]
        if label == "product":
            fields.append(Product.sku)
            groupings.extend((Product.id, Product.sku))
        if include_stock:
            stock = select(func.coalesce(func.sum(Stock.available), 0)).where(
                Stock.product_id == Product.id, *report_predicates(Stock, self.user, self.company_ids, self.warehouse),
            ).correlate(Product).scalar_subquery()
            fields.append(stock.label("available"))
        margin = func.sum(Line.line_margin)
        if self.margins:
            fields.append(margin.label("margin"))
            if label == "product":
                fields.append((100 * margin / func.nullif(func.sum(Line.subtotal), 0)).label("margin_rate"))
        order = margin if self.margins and label == "product" else func.sum(Line.subtotal)
        return await records(self.db, select(*fields).select_from(Line).join(Invoice, self.line_join)
                             .join(Product, self.product_join).where(*self.sales_period).group_by(*groupings)
                             .order_by(order.desc(), grouped_by).limit(limit))

    async def customer_groups(self, column, label, limit=10):
        Invoice, Line, Product, Stock = self.models
        sales = func.coalesce(func.sum(Line.subtotal), 0)
        fields = [column.label(label), sales.label("sales"), func.count(distinct(self.ticket)).label("invoices")]
        if label == "customer" and self.margins:
            fields.append((100 * func.sum(Line.line_margin) / func.nullif(sales, 0)).label("margin_rate"))
        return await records(self.db, select(*fields).select_from(Invoice).outerjoin(Line, self.line_join)
            .where(*self.sales_period, column.is_not(None)).group_by(column).order_by(sales.desc(), column).limit(limit))

    async def overdue_rows(self, minimum_days: int = 0):
        Invoice, Line, Product, Stock = self.models
        return await records(self.db, select(Invoice.invoice_number, Invoice.customer_name, Invoice.amount_due,
                                             Invoice.due_date, (self.today - Invoice.due_date).label("days_overdue"))
                             .where(*self.scope, Invoice.amount_due > 0,
                                             Invoice.due_date < self.today - timedelta(days=minimum_days), Invoice.invoice_date <= self.end)
                             .order_by(Invoice.amount_due.desc()).limit(50))

    async def overdue_customers(self):
        Invoice, Line, Product, Stock = self.models
        balance = func.sum(Invoice.amount_due)
        return await records(self.db, select(
            Invoice.customer_name, func.count().label("invoices"), balance.label("amount_due"),
            func.max(self.today - Invoice.due_date).label("days_overdue"),
            func.string_agg(distinct(Invoice.salesperson_name), literal(", ")).label("salesperson"),
        ).where(*self.scope, Invoice.amount_due > 0, Invoice.due_date < self.today, Invoice.invoice_date <= self.end)
            .group_by(Invoice.customer_name).order_by(balance.desc(), Invoice.customer_name).limit(50))

    async def finance(self):
        Invoice, Line, Product, Stock = self.models
        sales_rep = self.user.role == Role.SALES_REP
        unpaid = await records(self.db, select(Invoice.amount_due, Invoice.due_date).where(
            *self.scope, Invoice.amount_due > 0, Invoice.invoice_date <= self.end,
            *([Invoice.due_date < self.today] if sales_rep else []),
        ))
        buckets = {"Por vencer": Decimal(0), "1–30 días": Decimal(0), "31–60 días": Decimal(0),
                   "61–90 días": Decimal(0), "+90 días": Decimal(0)}
        projection = {}
        for row in unpaid:
            days = (self.today - row["due_date"]).days
            key = "Por vencer" if days <= 0 else ("1–30 días" if days <= 30 else (
                "31–60 días" if days <= 60 else ("61–90 días" if days <= 90 else "+90 días")))
            buckets[key] += row["amount_due"]
            if -30 <= days <= 0:
                week = -days // 7
                projection[week] = projection.get(week, 0) + row["amount_due"]
        overdue = sum(value for key, value in buckets.items() if key not in {"Por vencer", "1–30 días"})
        late = [(self.today - row["due_date"]).days for row in unpaid if row["due_date"] < self.today]
        metrics = {"overdue": overdue, "receivable": sum(buckets.values()),
                   "average_overdue_days": sum(late) / len(late) if late else None}
        company_position = self.user.role == Role.OWNER_ADMIN and self.warehouse is None and self.channel is None
        if self.native:
            return await operation_reports.finance(self, metrics, buckets, projection, company_position)
        positions = list(await self.db.scalars(select(FinancePosition).where(
            FinancePosition.tenant_id == self.tenant.id,
            FinancePosition.erp_company_id.in_(self.company_ids),
        ))) if company_position else []
        if company_position:
            metrics["available_liquidity"] = (sum(position.cash_balance for position in positions)
                if len(positions) == len(self.company_ids) and all(position.cash_balance is not None for position in positions)
                else None)
        if not sales_rep:
            metrics["average_collection_days"] = await self.db.scalar(select(
                func.avg(InvoiceSettlement.paid_date - Invoice.invoice_date)).select_from(Invoice)
                .join(InvoiceSettlement, (InvoiceSettlement.invoice_id == Invoice.id)
                      & (InvoiceSettlement.tenant_id == Invoice.tenant_id))
                .where(*self.period, InvoiceSettlement.paid_date <= self.today))
            if self.advanced:
                metrics.update(await collection_timing(self.db, self.period, self.today))
                if self.margins and "inventario" in modules_for(self.user, self.tenant):
                    metrics["inventory_days"] = (await self.inventory())["metrics"]["inventory_days"]
                if company_position:
                    metrics["average_vendor_payment_days"] = await self.db.scalar(select(
                        func.avg(VendorSettlement.paid_date - VendorSettlement.invoice_date),
                    ).where(VendorSettlement.tenant_id == self.tenant.id,
                            VendorSettlement.erp_company_id.in_(self.company_ids),
                            VendorSettlement.invoice_date.between(self.start, self.end),
                            VendorSettlement.paid_date <= self.today))
        outflows = None
        if positions and len(positions) == len(self.company_ids) and all(position.payables_available for position in positions):
            outflows = {}
            due = await records(self.db, select(FinancePayable.due_date, FinancePayable.amount_due).where(
                FinancePayable.tenant_id == self.tenant.id, FinancePayable.erp_company_id.in_(self.company_ids),
                FinancePayable.due_date.between(self.today, self.today + timedelta(days=30)),
            ))
            for row in due:
                week = (row["due_date"] - self.today).days // 7
                outflows[week] = outflows.get(week, 0) + row["amount_due"]
        if sales_rep:
            buckets.pop("Por vencer")
        return {"metrics": metrics, "aging": [{"period": k, "amount": v} for k, v in buckets.items()],
                "cashflow": [{"period": f"Semana {week + 1}", "amount": projection.get(week, 0),
                              **({"outflow": outflows.get(week, 0)} if outflows is not None else {})} for week in range(5)]
                if not sales_rep else [], "overdue_invoices": await self.overdue_rows(),
                "overdue_customers": await self.overdue_customers(),
                **({"overdue_30_invoices": await self.overdue_rows(30)} if sales_rep else {})}

    async def inventory(self):
        Invoice, Line, Product, Stock = self.models
        values = [Stock.product_id, func.sum(Stock.available).label("available")]
        if self.native and self.margins:
            values.append(func.sum(inspect(Stock).selectable.c.valuation).label("valuation"))
        stock = select(*values).where(
            *report_predicates(Stock, self.user, self.company_ids, self.warehouse),
        ).group_by(Stock.product_id).subquery()
        last = func.max(Invoice.invoice_date)
        if self.native:
            last = last.filter(Invoice.external_id == "sale")
        fields = [Line.product_id, last.label("last_sale"),
                  func.sum(Line.quantity).filter(Invoice.invoice_date >= self.start).label("quantity_sold")]
        if self.margins:
            fields.append(func.sum(self.cost).filter(Invoice.invoice_date >= self.start).label("cogs"))
        history = select(*fields).select_from(Line).join(Invoice, self.line_join).where(
            *self.scope, Invoice.invoice_date <= self.end).group_by(Line.product_id).subquery()
        columns = [Product.sku, Product.name, Product.category, stock.c.available, history.c.last_sale, history.c.quantity_sold]
        if self.margins:
            columns.extend([Product.cost_price, history.c.cogs])
            if self.native:
                columns.append(stock.c.valuation)
        rows = await records(self.db, select(*columns).select_from(Product).join(
            stock, stock.c.product_id == Product.id).outerjoin(history, history.c.product_id == Product.id)
            .where(Product.tenant_id == self.tenant.id).order_by(Product.sku))
        alerts, reorder, shortages = [], [], []
        aging = {"0–30 días": Decimal(0), "31–60 días": Decimal(0), "61–90 días": Decimal(0), "+90 días": Decimal(0),
                 "Sin ventas": Decimal(0)}
        immobilized, inventory_value, cogs, stockouts = Decimal(0), Decimal(0), Decimal(0), 0
        days_in_period = (self.end - self.start).days + 1
        for row in rows:
            available = row["available"]
            age = (self.end - row["last_sale"]).days if row["last_sale"] else None
            bucket = "Sin ventas" if age is None else ("0–30 días" if age <= 30 else (
                "31–60 días" if age <= 60 else ("61–90 días" if age <= 90 else "+90 días")))
            base = {key: row[key] for key in ("sku", "name", "category", "available")}
            value = max(available, 0) * row["cost_price"] if self.margins else max(available, 0)
            if self.native and self.margins:
                row["valuation"] = value = max(0, row["valuation"])
            aging[bucket] += value
            if self.margins:
                inventory_value += value
                cogs += row["cogs"] or 0
            if age is not None and age > 60 and available > 0:
                if self.margins:
                    immobilized += value
                alerts.append({**base, "days_without_sales": age, **({"value": value} if self.margins else {})})
            stockouts += available <= 0
            if available <= 0:
                shortages.append(base)
            expected = (row["quantity_sold"] or 0) * 30 / days_in_period
            if expected > max(available, 0):
                reorder.append({**base, "suggested": int((expected - max(available, 0)).to_integral_value(rounding="ROUND_CEILING"))})
        metrics = {"stockouts": stockouts}
        if self.margins:
            if self.native:
                metrics["inventory_value"] = inventory_value
            annualized_cogs = cogs * 365 / days_in_period
            turns = annualized_cogs / inventory_value if inventory_value else None
            metrics.update(immobilized=immobilized, stock_turnover=turns, inventory_days=365 / turns if turns and turns > 0 else None)
        return {"metrics": metrics,
                **({"stock_values": [{k: r[k] for k in ("sku", "name", "category", "available", "valuation")}
                                     for r in rows]} if self.native and self.margins else {}),
                "stock_alerts": sorted(alerts, key=lambda row: row["days_without_sales"], reverse=True)[:50],
                "stock_aging": [{"period": k, "amount": v} for k, v in aging.items()],
                "reorder": sorted(reorder, key=lambda row: row["suggested"], reverse=True)[:30],
                "shortages": shortages[:50]}

    async def channel_comparison(self):
        Invoice, Line, Product, Stock = self.models
        columns = [Invoice.sales_channel.label("channel"), func.coalesce(func.sum(Line.subtotal), 0).label("sales"),
                   func.count(distinct(self.ticket)).label("invoices")]
        if self.margins:
            columns.append(func.coalesce(func.sum(Line.line_margin), 0).label("margin"))
        groups = await records(self.db, select(*columns).select_from(Invoice).outerjoin(Line, self.line_join)
                               .where(*self.base_scope, Invoice.invoice_date.between(self.start, self.end))
                               .group_by(Invoice.sales_channel))
        by_channel = {row["channel"]: row for row in groups}
        empty = {"sales": 0, "invoices": 0, **({"margin": 0} if self.margins else {})}
        return {
            "channels": [by_channel.get(channel, {"channel": channel, **empty}) for channel in SalesChannel],
            "unclassified_invoices": by_channel.get(None, empty)["invoices"],
        }

    async def sales_origins(self):
        Invoice, Line, _, _ = self.models
        origin = inspect(Invoice).selectable.c.origin
        fields = [origin, func.count(distinct(self.ticket)).label("invoices"),
                  func.sum(Line.subtotal).label("sales")]
        if self.margins:
            fields.extend([func.sum(self.cost).label("costs"), func.sum(Line.line_margin).label("profit")])
        return await records(self.db, select(*fields).select_from(Invoice).join(Line, self.line_join)
                             .where(*self.sales_period).group_by(origin).order_by(origin))

    async def sales(self):
        Invoice, Line, Product, Stock = self.models
        metrics, trend = await self.revenue()
        customers = await self.customer_groups(Invoice.customer_name, "customer")
        total, cumulative = metrics["sales"], Decimal(0)
        for index, customer in enumerate(customers, start=1):
            cumulative += customer["sales"]
            customer.update(rank=index, sales_share=100 * cumulative / total if total > 0 else None)
        return {"metrics": metrics, "trend": trend,
                "categories": await self.product_groups(Product.category, "category", 15),
                "products": await self.product_groups(Product.name, "product", 10),
                "customers": customers,
                **({"origins": await self.sales_origins()} if self.native else {}),
                "salespeople": await self.customer_groups(Invoice.salesperson_name, "salesperson") if self.advanced else [],
                "warehouses": await self.customer_groups(Invoice.warehouse_name, "warehouse") if self.advanced else [],
                **({"channel_comparison": await self.channel_comparison()} if self.tenant.has_dual_sales_channels else {}),
                }

    async def pulse(self):
        Invoice, Line, Product, Stock = self.models
        metrics, trend = await self.revenue()
        has_inventory = "inventario" in modules_for(self.user, self.tenant)
        metrics["overdue"] = await self.db.scalar(select(func.coalesce(func.sum(Invoice.amount_due), 0)).where(
            *self.scope, Invoice.invoice_date <= self.end, Invoice.amount_due > 0,
            Invoice.due_date < self.today - timedelta(days=30),
        ))
        data = {"metrics": metrics, "trend": trend,
                "categories": await self.product_groups(Product.category, "category", 8),
                "products": await self.product_groups(Product.name, "product", 10, include_stock=has_inventory),
                "overdue_invoices": (await self.overdue_rows())[:5],
                "overdue_30_invoices": await self.overdue_rows(30)}
        if self.advanced:
            weekly = await self.db.scalar(select(func.coalesce(func.sum(Line.subtotal), 0)).select_from(Line)
                                          .join(Invoice, self.line_join).where(
                *self.sales_scope, Invoice.invoice_date.between(self.end - timedelta(days=6), self.end)))
            data["weekly_summary"] = {"sales": weekly, "period_end": self.end}
            if has_inventory:
                stock = await self.inventory()
                data["shortages"] = stock["shortages"][:5]
                data["stock_alerts"] = stock["stock_alerts"]
                if self.margins:
                    metrics["immobilized"] = stock["metrics"]["immobilized"]
        return data
