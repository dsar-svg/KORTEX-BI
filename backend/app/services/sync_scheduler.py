import asyncio
import logging
from datetime import datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import func, select

from app.core.db import Session
from app.core.plans import CONNECTED_PLANS, PLANS
from app.models import ERPConnection, ERPType, SyncLog, Tenant
from app.models.accounts import DEMO_TENANT_ID
from app.services.sync_service import sync_time

logger = logging.getLogger(__name__)
SUPPORTED = (ERPType.ODOO_17,)
CARACAS = ZoneInfo("America/Caracas")


def is_due(plan_tier, last_attempt: datetime | None, now: datetime, *, product_type: str) -> bool:
    """Fixed local slots for connected Estratega. Other schedules use elapsed time."""
    if last_attempt is None or last_attempt >= now:
        return False
    plan = (CONNECTED_PLANS if product_type == "connected" else PLANS)[plan_tier]
    if not plan.sync_hours:
        return now - last_attempt >= timedelta(minutes=plan.sync_minutes)

    opening, closing, overnight = plan.sync_hours
    local = now.astimezone(CARACAS)
    minute = local.hour * 60 + local.minute
    if overnight * 60 <= minute < overnight * 60 + plan.sync_minutes:
        start = overnight * 60
    elif opening * 60 <= minute < closing * 60 + 5:
        # Allow the minute poller a short grace period for the closing slot.
        start = minute - (minute - opening * 60) % plan.sync_minutes
    else:
        return False
    slot = local.replace(hour=start // 60, minute=start % 60, second=0, microsecond=0)
    return last_attempt < slot


async def due_tenants(db, now: datetime, tenant_id: UUID | None = None):
    last_log = (select(func.max(SyncLog.occurred_at))
                .where(SyncLog.action == "sync", SyncLog.connection_id == ERPConnection.id)
                .scalar_subquery())
    query = (
        select(Tenant.id, Tenant.plan_tier, Tenant.product_type, ERPConnection.last_sync_at, last_log)
        .join(ERPConnection, ERPConnection.tenant_id == Tenant.id)
        # Solo empresas que soporte ya sincronizó a mano una vez.
        .where(Tenant.is_active, Tenant.id != DEMO_TENANT_ID, ERPConnection.erp_type.in_(SUPPORTED),
               ERPConnection.last_sync_at.is_not(None), func.jsonb_array_length(Tenant.erp_companies) > 0))
    if tenant_id is not None:
        query = query.where(Tenant.id == tenant_id)
    rows = await db.execute(query)
    return [key for key, plan, product, synced, attempted in rows
            if is_due(plan, max(synced, attempted or synced), now, product_type=product)]


async def sync_due_tenants():
    from app.api.superadmin import run_connector  # el flujo de sincronización vive en la API de soporte

    async with Session() as db:
        pending = await due_tenants(db, sync_time())
    for tenant_id in pending:
        async with Session() as db:
            try:
                await run_connector(tenant_id, db, sync=True, automatic=True)
            except HTTPException as error:
                logger.warning("Sincronización automática de %s: %s", tenant_id, error.detail)
            except Exception:
                logger.exception("Sincronización automática de %s falló", tenant_id)


async def sync_worker():
    while True:
        try:
            await sync_due_tenants()
        except Exception:
            logger.exception("Error al revisar sincronizaciones pendientes")
        await asyncio.sleep(60)
