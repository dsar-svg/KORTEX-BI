import asyncio
import logging
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import func, select, text

from app.core.access import business_today, company_scope
from app.core.config import settings
from app.core.db import Session
from app.models import NotificationDelivery, NotificationState, PlanTier, Role, User
from app.models import Tenant, UnifiedInvoice as Invoice, UnifiedInvoiceLine as Line
from app.models import UnifiedProduct as Product, WarehouseStock as Stock
from app.services.customer_service import Customers
from app.services.kpi_service import Analytics, records

logger = logging.getLogger(__name__)
STRATEGY_ALERTS = {"margin_drop", "inactive_customer"}
ALERTS = {
    "critical_stock": ("Quiebre de stock en productos de alta rotación", "critical"),
    "overdue_30": ("Facturas con más de 30 días de vencimiento", "warning"),
    "margin_drop": ("Caída crítica del margen bruto", "critical"),
    "inactive_customer": ("Clientes recurrentes sin compras", "warning"),
    "test": ("Prueba de webhook KÓRTEX", "info"),
}


def digest_frequencies(plan):
    return {PlanTier.PULSO: [], PlanTier.BRUJULA: ["weekly"], PlanTier.ESTRATEGA: ["weekly", "daily"]}[plan]


def dashboard_url():
    configured = settings().kortex_dashboard_url
    return str(configured) if configured else "/dashboard"


async def emit_n8n_alert(tenant: Tenant | None, alert_type: str, payload: dict):
    config = settings()
    webhook = config.n8n_webhook_alerts_url
    if not webhook:
        raise RuntimeError("Webhook n8n sin configurar.")
    title, severity = ALERTS[alert_type]
    data = {"tenant_name": tenant.company_name if tenant else "KÓRTEX",
            "plan_tier": tenant.plan_tier if tenant else None,
            "alert_type": alert_type, "alert_title": title, "severity": severity,
            "dashboard_url": dashboard_url(), **payload}
    headers = {"Idempotency-Key": data["event_id"]}
    secret = config.n8n_webhook_alerts_secret.get_secret_value()
    if secret:
        headers["X-KORTEX-WEBHOOK-KEY"] = secret
    async with httpx.AsyncClient(timeout=45, follow_redirects=False) as client:
        result = await client.post(str(webhook), json=data, headers=headers)
        result.raise_for_status()


async def opted_in_owners(db, tenant_id):
    return list(await db.scalars(select(User).where(
        User.tenant_id == tenant_id, User.role == Role.OWNER_ADMIN, User.email_alerts_enabled,
        ~User.must_change_password,
    ).order_by(User.email)))


async def high_rotation_stockouts(db, service, today):
    Invoice, Line, Product, Stock = service.models
    quantities = select(
        Invoice.erp_company_id, Invoice.warehouse_name, Line.product_id, func.sum(Line.quantity).label("units"),
    ).select_from(Line).join(Invoice, service.line_join).where(
        *service.scope, Invoice.invoice_date.between(today - timedelta(days=29), today),
        Invoice.warehouse_name.is_not(None), Line.product_id.is_not(None),
    ).group_by(Invoice.erp_company_id, Invoice.warehouse_name, Line.product_id).having(func.sum(Line.quantity) > 0).subquery()
    order = [quantities.c.erp_company_id, quantities.c.warehouse_name]
    ranked = select(*quantities.c, func.row_number().over(partition_by=order, order_by=[
        quantities.c.units.desc(), quantities.c.product_id]).label("rank"),
        func.count().over(partition_by=order).label("total")).subquery()
    product_key = Product.sku if service.native else Product.external_id
    available = func.coalesce(Stock.available, 0) if service.native else Stock.available
    return await records(db, select(product_key.label("external_id"), Product.name, Product.sku, ranked.c.warehouse_name, ranked.c.units, available.label("available"))
        .select_from(ranked).outerjoin(Stock, (Stock.product_id == ranked.c.product_id)
            & (Stock.warehouse_name == ranked.c.warehouse_name) & (Stock.erp_company_id == ranked.c.erp_company_id))
        .join(Product, Product.id == ranked.c.product_id).where(
            Stock.tenant_id == service.tenant.id, available <= 0, ranked.c.units >= 5,
            ranked.c.rank <= func.ceil(ranked.c.total * 0.2)).order_by(ranked.c.units.desc()))


async def strategic_anomalies(db, tenant, owner, today):
    start = today - timedelta(days=30)
    recent = await Analytics.for_report(db, owner, tenant, start, today - timedelta(days=1), None, None, None, "ventas")
    prior = await Analytics.for_report(db, owner, tenant, start - timedelta(days=30), start - timedelta(days=1), None, None, None, "ventas")
    margin_drop = {}
    for company_id in (company_scope(tenant, owner) if owner.can_view_margins else []):
        results = []
        for service in (prior, recent):
            Invoice, Line = service.models[:2]
            values = (await records(db, select(
                func.count(func.distinct(service.ticket)).label("invoices"), func.sum(Line.subtotal).label("sales"),
                func.sum(Line.line_margin).label("margin"),
            ).select_from(Line).join(Invoice, service.line_join).where(*service.sales_period, Invoice.erp_company_id == company_id)))[0]
            results.append(values)
        if all(item["invoices"] >= 5 and item["sales"] and item["sales"] > 0 for item in results):
            before, now = (float(100 * (period["margin"] or 0) / period["sales"]) for period in results)
            if before > 0 and before - now >= 10:
                name = next((row["name"] for row in tenant.erp_companies if row["id"] == company_id), tenant.company_name)
                margin_drop[str(company_id)] = {"company_name": name, "previous_pct": round(before, 2), "current_pct": round(now, 2)}
    profile = (await Customers.for_report(db, owner, tenant, start, today, None, None, None, "clientes")).profile()
    risks = await records(db, select(profile.c.customer_name, profile.c.last_purchase_date, profile.c.days_since_last_purchase)
                          .where(profile.c.status == "at_risk").order_by(profile.c.days_since_last_purchase))
    return {"margin_drop": margin_drop, "inactive_customer": {
        row["customer_name"]: {**row, "last_purchase_date": row["last_purchase_date"].isoformat()} for row in risks}}


async def queue_sync_alerts(db, tenant, previous_sync, daily: bool = False):
    if not settings().n8n_webhook_alerts_url or tenant.plan_tier == PlanTier.PULSO:
        return
    await db.execute(text("select pg_advisory_xact_lock(hashtext(:key))"), {"key": f"alerts:{tenant.id}"})
    owners = await opted_in_owners(db, tenant.id)
    if not owners:
        return
    today = business_today()
    day = previous_sync.astimezone(ZoneInfo("America/Caracas")).date() if previous_sync else today
    service = await Analytics.for_report(db, owners[0], tenant, today - timedelta(days=29), today, None, None, None, "pulso")
    stock = await high_rotation_stockouts(db, service, today)
    Invoice = service.models[0]
    overdue_filter = (Invoice.due_date < today - timedelta(days=30) if daily
                      else Invoice.due_date.between(min(day, today) - timedelta(days=31), today - timedelta(days=31)))
    overdue = await records(db, select(Invoice.id, Invoice.external_id, Invoice.invoice_number, Invoice.customer_name,
                                       Invoice.due_date, Invoice.amount_due).where(
        *service.scope, Invoice.amount_due > 0, overdue_filter,
    ).order_by(Invoice.amount_due.desc()))
    events = {
        "critical_stock": {f'{row["external_id"]}:{row["warehouse_name"]}': {
            "sku": row["sku"], "product": row["name"], "warehouse": row["warehouse_name"],
            "units_30d": float(row["units"]), "available": float(row["available"]),
        } for row in stock},
        "overdue_30": {(f'op:{row["id"]}' if service.native else f'{row["external_id"]}:{row["due_date"]}'): {
            "invoice_number": row["invoice_number"], "customer_name": row["customer_name"],
            "amount_due": float(row["amount_due"]), "days_overdue": (today - row["due_date"]).days,
        } for row in overdue},
    }
    if tenant.plan_tier == PlanTier.ESTRATEGA:
        analyst = next((owner for owner in owners if owner.can_view_margins), owners[0])
        events.update(await strategic_anomalies(db, tenant, analyst, today))
    state = await db.get(NotificationState, tenant.id)
    before = state.active_keys if state else {}
    company_ids = sorted(service.company_ids)
    if before.get("companies") != company_ids:
        before = {}
    for kind, rows in events.items():
        previous = set(before.get(kind, []))
        added = [entry for key, entry in rows.items() if key not in previous]
        if added:
            db.add(NotificationDelivery(tenant_id=tenant.id, alert_type=kind,
                                        summary={"count": len(added), "items": added[:10], "currency": service.currency,
                                                 "company_ids": company_ids}))
    active = {"companies": company_ids, **{kind: list(rows) for kind, rows in events.items()}}
    if "native_checked_day" in before:
        active["native_checked_day"] = before["native_checked_day"]
    if state:
        state.active_keys = active
    else:
        db.add(NotificationState(tenant_id=tenant.id, active_keys=active))


async def send_one_alert():
    async with Session.begin() as db:
        now = datetime.now(timezone.utc)
        entry = await db.scalar(select(NotificationDelivery).where(
            NotificationDelivery.delivered_at.is_(None), NotificationDelivery.next_attempt_at <= now,
            NotificationDelivery.attempts < 8,
        ).order_by(NotificationDelivery.next_attempt_at).limit(1).with_for_update(skip_locked=True))
        if entry is None:
            return False
        tenant = await db.get(Tenant, entry.tenant_id)
        if (tenant is None or not tenant.is_active or tenant.plan_tier == PlanTier.PULSO or
                (entry.alert_type in STRATEGY_ALERTS and tenant.plan_tier != PlanTier.ESTRATEGA)):
            entry.delivered_at = now
            return True
        owners = await opted_in_owners(db, entry.tenant_id)
        recipients = [user.email for user in owners
                      if sorted(company_scope(tenant, user)) == entry.summary["company_ids"]
                      and (entry.alert_type != "margin_drop" or user.can_view_margins)]
        if recipients:
            try:
                await emit_n8n_alert(tenant, entry.alert_type, {
                    "event_id": str(entry.id), "recipient_emails": recipients, "metrics_summary": entry.summary,
                })
            except (httpx.HTTPError, RuntimeError):
                entry.attempts += 1
                entry.next_attempt_at = now + timedelta(seconds=min(30 * 2 ** (entry.attempts - 1), 1800))
                logger.warning("Webhook n8n no entregado para el evento %s, intento %s", entry.id, entry.attempts)
                return True
        entry.delivered_at = now
        return True


last_native_day = None


async def queue_daily_native_alerts(today):
    """Una pasada diaria por empresa (aislada y con bloqueo) para empresas sin ERP externo."""
    from app.services.operation_reports import native_source

    if not settings().n8n_webhook_alerts_url:
        return True
    failed = False
    async with Session() as db:
        tenant_ids = list(await db.scalars(select(Tenant.id).where(
            Tenant.is_active.is_(True), Tenant.plan_tier.in_([PlanTier.BRUJULA, PlanTier.ESTRATEGA]))))
    for tenant_id in tenant_ids:
        try:
            async with Session.begin() as db:
                await db.connection(execution_options={"isolation_level": "REPEATABLE READ"})
                tenant = await db.get(Tenant, tenant_id)
                if tenant is None or not await native_source(db, tenant):
                    continue
                await db.execute(text("select pg_advisory_xact_lock(hashtext(:key))"), {"key": f"alerts:{tenant.id}"})
                state = await db.get(NotificationState, tenant.id)
                if state and state.active_keys.get("native_checked_day") == today.isoformat():
                    continue
                await queue_sync_alerts(db, tenant, None, daily=True)
                state = await db.get(NotificationState, tenant.id)
                if state is None:
                    db.add(NotificationState(tenant_id=tenant.id, active_keys={"native_checked_day": today.isoformat()}))
                else:
                    state.active_keys = {**state.active_keys, "native_checked_day": today.isoformat()}
        except Exception:
            failed = True
            logger.exception("Error en la pasada diaria de alertas para la empresa %s", tenant_id)
    return not failed


async def alert_worker():
    global last_native_day
    while True:
        try:
            now_ve = datetime.now(ZoneInfo("America/Caracas"))
            today = now_ve.date()
            if now_ve.hour >= 7 and last_native_day != today:
                if await queue_daily_native_alerts(today):
                    last_native_day = today
        except Exception:
            logger.exception("Error en el barrido diario de alertas")
        try:
            for _ in range(20):
                if not await send_one_alert():
                    break
        except Exception:
            logger.exception("Error al procesar la cola de alertas n8n")
        await asyncio.sleep(5)
