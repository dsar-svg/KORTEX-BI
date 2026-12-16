from datetime import timedelta

from sqlalchemy import case, distinct, func, select

from app.services.kpi_service import Analytics, records


class Customers(Analytics):
    def profile(self):
        Invoice, Line, Product, _ = self.models
        last_date = func.max(Invoice.invoice_date)
        if self.native:
            last_date = func.coalesce(last_date.filter(Invoice.external_id == "sale"), last_date)
        count_year = func.count(self.ticket).filter(Invoice.invoice_date >= self.end - timedelta(days=365))
        age = (self.end - last_date).label("days_since_last_purchase")
        return select(
            Invoice.customer_name,
            last_date.label("last_purchase_date"), age,
            case((age <= 30, "active"),
                 ((age > 60) & (count_year >= 2), "at_risk"), else_="cooling").label("status"),
            case((func.count(distinct(Invoice.sales_channel)) == 1, func.min(Invoice.sales_channel))).label("sales_channel"),
            case((func.count(distinct(Invoice.salesperson_name)) == 1, func.min(Invoice.salesperson_name))).label("salesperson_name"),
        ).where(*(self.scope if self.native else self.sales_scope), Invoice.invoice_date <= self.end).group_by(Invoice.customer_name).subquery()

    def customer_rows(self, name: str | None = None):
        Invoice, Line, Product, _ = self.models
        profile = self.profile()
        sales = select(
            Invoice.customer_name, func.sum(Line.subtotal).label("total_purchased"),
            func.count(distinct(self.ticket)).label("invoice_count"), func.sum(Line.line_margin).label("total_margin"),
        ).select_from(Invoice).outerjoin(Line, self.line_join).where(*self.sales_period).group_by(Invoice.customer_name).subquery()
        balance = select(Invoice.customer_name, func.sum(Invoice.amount_due).label("open_balance")).where(
            *self.scope, Invoice.invoice_date <= self.end, Invoice.amount_due > 0,
        ).group_by(Invoice.customer_name).subquery()
        columns = [
            *profile.c, func.coalesce(sales.c.total_purchased, 0).label("total_purchased"),
            func.coalesce(sales.c.invoice_count, 0).label("invoice_count"),
            func.coalesce(balance.c.open_balance, 0).label("open_balance"),
        ]
        if self.margins:
            columns += [func.coalesce(sales.c.total_margin, 0).label("total_margin"),
                        (100 * sales.c.total_margin / func.nullif(sales.c.total_purchased, 0)).label("margin_pct")]
        criteria = [profile.c.customer_name == name] if name is not None else [
            (sales.c.invoice_count.is_not(None)) | (profile.c.status == "at_risk") | (balance.c.open_balance > 0)
        ]
        return select(*columns).select_from(profile).outerjoin(sales, sales.c.customer_name == profile.c.customer_name
            ).outerjoin(balance, balance.c.customer_name == profile.c.customer_name).where(*criteria).subquery()

    async def listing(self, search, state, sort, offset, limit):
        source = self.customer_rows()
        summary = (await records(self.db, select(
            func.count().filter(source.c.invoice_count > 0).label("active_customers"),
            func.coalesce(func.sum(source.c.total_purchased), 0).label("sales"),
            func.count().filter(source.c.status == "at_risk").label("churn_risk_count"),
        )))[0]
        top = select(source.c.total_purchased).where(source.c.invoice_count > 0).order_by(source.c.total_purchased.desc()).limit(10).subquery()
        top_sales = await self.db.scalar(select(func.coalesce(func.sum(top.c.total_purchased), 0)))
        total = summary.pop("sales")
        summary["average_per_customer"] = total / summary["active_customers"] if summary["active_customers"] else 0
        summary["top10_concentration_pct"] = top_sales * 100 / total if total > 0 else 0
        query = select(source)
        if search:
            query = query.where(source.c.customer_name.icontains(search, autoescape=True))
        if state == "pending":
            query = query.where(source.c.open_balance > 0)
        elif state != "all":
            query = query.where(source.c.status == state)
        total_rows = await self.db.scalar(select(func.count()).select_from(query.subquery()))
        ranking = source.c.total_margin if sort == "margin" and self.margins else source.c.total_purchased
        rows = await records(self.db, query.order_by(ranking.desc(), source.c.customer_name).offset(offset).limit(limit))
        return {"metrics": summary, "customers": rows, "total": total_rows}

    async def detail(self, name):
        Invoice, Line, Product, _ = self.models
        customer = (await records(self.db, select(self.customer_rows(name))))
        if not customer:
            return None
        month = func.to_char(func.date_trunc("month", Invoice.invoice_date), "YYYY-MM")
        scope = [*self.sales_period, Invoice.customer_name == name]
        trend = await records(self.db, select(month.label("period"), func.coalesce(func.sum(Line.subtotal), 0).label("sales"))
                              .select_from(Invoice).outerjoin(Line, self.line_join).where(*scope).group_by(month).order_by(month))
        products = await records(self.db, select(Product.name.label("product"), Product.sku,
                                func.sum(Line.quantity).label("units"), func.sum(Line.subtotal).label("sales"))
            .select_from(Invoice).join(Line, self.line_join).join(Product, self.product_join).where(*scope)
            .group_by(Product.sku, Product.name).order_by(func.sum(Line.quantity).desc(), Product.name).limit(5))
        return {"customer": customer[0], "trend": trend, "products": products}
