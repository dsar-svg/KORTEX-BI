import asyncio
import json
from datetime import timedelta
from secrets import compare_digest
from typing import Literal
from uuid import uuid4

import httpx
import openai
from fastapi import APIRouter, Depends, Header, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.access import business_today, require_module, require_owner, require_superadmin
from app.core.config import settings
from app.core.db import get_db
from sqlalchemy import func

from app.models import DocumentStatus, InventoryLayer, PlanTier, Product, Role, Stock, Tenant, User
from app.models.accounts import DEMO_TENANT_ID
from app.services.documents import DocumentError, add_layer, lock_tenant, refresh_layer_cost
from app.services.kpi_service import Analytics
from app.services.notification_service import dashboard_url, digest_frequencies, emit_n8n_alert

router = APIRouter(tags=["notificaciones y n8n"])


class Preferences(BaseModel):
    email_digest_frequency: Literal["none", "weekly", "daily"]
    email_alerts_enabled: bool


def describe_preferences(user, tenant):
    available = [] if tenant.is_demo else digest_frequencies(tenant.plan_tier)
    return {
        "allowed_frequencies": available,
        "alerts_available": bool(available),
        "anomaly_alerts_available": not tenant.is_demo and tenant.plan_tier == PlanTier.ESTRATEGA,
        "email_digest_frequency": user.email_digest_frequency if user.email_digest_frequency in available else "none",
        "email_alerts_enabled": user.email_alerts_enabled and bool(available),
    }


@router.get("/settings/notifications")
async def read_preferences(owner: User = Depends(require_owner), db: AsyncSession = Depends(get_db)):
    return describe_preferences(owner, await db.get(Tenant, owner.tenant_id))


@router.put("/settings/notifications")
async def edit_preferences(payload: Preferences, owner: User = Depends(require_owner), db: AsyncSession = Depends(get_db)):
    tenant = await db.get(Tenant, owner.tenant_id)
    allowable = describe_preferences(owner, tenant)["allowed_frequencies"]
    if (payload.email_digest_frequency not in ["none", *allowable]) or (payload.email_alerts_enabled and not allowable):
        raise HTTPException(403, "Notificaciones fuera del alcance de tu plan.")
    owner.email_digest_frequency = payload.email_digest_frequency
    owner.email_alerts_enabled = payload.email_alerts_enabled
    await db.commit()
    return describe_preferences(owner, tenant)


class InventorySettings(BaseModel):
    valuation_method: Literal["average", "fifo", "lifo"]


@router.get("/settings/inventory")
async def read_inventory_settings(owner: User = Depends(require_owner), db: AsyncSession = Depends(get_db)):
    tenant = await require_module("almacen", owner, db)
    return {"valuation_method": tenant.valuation_method}


@router.put("/settings/inventory")
async def edit_inventory_settings(payload: InventorySettings, owner: User = Depends(require_owner), db: AsyncSession = Depends(get_db)):
    tenant = await require_module("almacen", owner, db)
    try:
        await lock_tenant(db, tenant.id)
        await db.refresh(tenant, ["valuation_method"])
        previous = tenant.valuation_method
        target = payload.valuation_method
        if tenant.plan_tier == PlanTier.PULSO and target != "average" and target != previous:
            raise HTTPException(403, "FIFO y LIFO están disponibles desde Brújula.")
        if previous != target:
            if previous == "average" and target in {"fifo", "lifo"}:
                on_hand = dict((await db.execute(select(Stock.product_id, func.sum(Stock.quantity))
                    .join(Product, Product.id == Stock.product_id).where(Product.tenant_id == tenant.id)
                    .group_by(Stock.product_id))).all())
                for product in await db.scalars(select(Product).where(Product.tenant_id == tenant.id)):
                    quantity = on_hand.get(product.id, 0)
                    if quantity > 0:
                        store = await db.scalar(select(Stock.warehouse_id).where(Stock.product_id == product.id, Stock.quantity > 0).limit(1))
                        await add_layer(db, tenant.id, product.id, store, quantity, product.unit_cost, is_baseline=True)
            elif previous in {"fifo", "lifo"} and target == "average":
                products = {p.id: p for p in await db.scalars(select(Product).where(Product.tenant_id == tenant.id))}
                layers = list(await db.scalars(select(InventoryLayer).where(
                    InventoryLayer.tenant_id == tenant.id, InventoryLayer.active.is_(True))))
                for product in products.values():
                    owned_layers = [layer for layer in layers if layer.product_id == product.id]
                    qty = sum((layer.remaining for layer in owned_layers), 0)
                    if qty > 0:
                        product.unit_cost = sum((layer.remaining * layer.unit_cost for layer in owned_layers), 0) / qty
                for layer in layers:
                    layer.active = False
            tenant.valuation_method = target
        await db.commit()
    except DocumentError as error:
        await db.rollback()
        raise HTTPException(422, str(error)) from None
    return {"valuation_method": tenant.valuation_method}


async def require_n8n(key: str | None = Header(default=None, alias="X-N8N-API-KEY")):
    configured = settings().n8n_internal_api_key.get_secret_value()
    if not configured:
        raise HTTPException(503, "Integración n8n sin configurar.")
    if not key or not compare_digest(key.encode("utf-8"), configured.encode("utf-8")):
        raise HTTPException(401, "Clave de integración inválida.")


async def executive_analysis(metrics, currency, start, end):
    key = settings().openai_api_key.get_secret_value()
    if not key:
        return None
    try:
        async with openai.AsyncOpenAI(api_key=key, timeout=7, max_retries=0) as client:
            completion = await client.chat.completions.create(
                model=settings().openai_model, max_completion_tokens=230,
                messages=[{"role": "system", "content": (
                    "Escribe un párrafo ejecutivo de máximo 60 palabras en español usando solo los indicadores numéricos recibidos. "
                    "Indica una acción concreta. No inventes causas ni valores ni infieras datos cuando un indicador es nulo."
                )}, {"role": "user", "content": json.dumps({
                    "currency": currency, "start": str(start), "end": str(end), "metrics": metrics,
                })}],
            )
        return (completion.choices[0].message.content or "").strip()[:850] or None
    except openai.OpenAIError:
        return None


@router.get("/integrations/n8n/pending-digests", dependencies=[Depends(require_n8n)])
async def pending_digests(response: Response, frequency: Literal["weekly", "daily"], db: AsyncSession = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    await db.connection(execution_options={"isolation_level": "REPEATABLE READ"})
    today = business_today()
    end = today - timedelta(days=today.weekday() + 1 if frequency == "weekly" else 1)
    start = end - timedelta(days=6) if frequency == "weekly" else end
    plans = [plan for plan in PlanTier if frequency in digest_frequencies(plan)]
    rows = (await db.execute(select(Tenant, User).join(User, User.tenant_id == Tenant.id).where(
        Tenant.is_active, Tenant.id != DEMO_TENANT_ID, Tenant.plan_tier.in_(plans), User.role == Role.OWNER_ADMIN,
        User.email_digest_frequency == frequency, ~User.must_change_password,
    ).order_by(Tenant.id, User.email))).all()
    groups = {}
    for tenant, owner in rows:
        groups.setdefault(tenant.id, (tenant, []))[1].append(owner)
    result = []
    for tenant, recipients in groups.values():
        # Los destinatarios sin permiso financiero reciben su propio envío sin costos ni márgenes.
        for margins in {owner.can_view_margins for owner in recipients}:
            audience = [owner for owner in recipients if owner.can_view_margins == margins]
            service = await Analytics.for_report(db, audience[0], tenant, start, end, None, None, None, "pulso")
            values = (await service.pulse())["metrics"]
            indicators = {name: float(values[key]) if values.get(key) is not None else None for name, key in (
                ("net_sales", "sales"), ("gross_margin_pct", "margin_rate"),
                ("overdue_receivables", "overdue"), ("immobilized_capital", "immobilized"),
            )}
            result.append({"digest_key": f"{tenant.id}:{frequency}:{end}:{int(margins)}",
                           "tenant_name": tenant.company_name, "plan_tier": tenant.plan_tier, "frequency": frequency,
                           "recipient_emails": [owner.email for owner in audience], "currency": service.currency,
                           "start": str(start), "end": str(end), "kpis": indicators, "dashboard_url": dashboard_url()})
    await db.commit()
    parallel = asyncio.Semaphore(4)

    async def enrich(digest):
        if digest["plan_tier"] == PlanTier.ESTRATEGA:
            async with parallel:
                digest["executive_analysis"] = await executive_analysis(digest["kpis"], digest["currency"], start, end)

    await asyncio.gather(*(enrich(digest) for digest in result))
    return result


@router.post("/superadmin/n8n/test-webhook", dependencies=[Depends(require_superadmin)])
async def test_webhook():
    if not settings().n8n_webhook_alerts_url:
        raise HTTPException(503, "Configura N8N_WEBHOOK_ALERTS_URL.")
    try:
        await emit_n8n_alert(None, "test", {
            "event_id": str(uuid4()), "test": True, "recipient_emails": [],
            "metrics_summary": {"message": "El webhook recibió una prueba desde SuperAdmin."},
        })
    except httpx.HTTPError:
        raise HTTPException(502, "El webhook de n8n no confirmó la recepción.") from None
    return {"message": "n8n recibió el payload de prueba."}
