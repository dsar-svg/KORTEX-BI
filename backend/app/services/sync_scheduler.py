import asyncio
import logging
from datetime import datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import func, select

from app.core.db import Session
from app.core.plans import PLANS
from app.models import ERPConnection, ERPType, SyncLog, Tenant
from app.models.accounts import DEMO_TENANT_ID
from app.services.sync_service import sync_time

logger = logging.getLogger(__name__)
SUPPORTED = (ERPType.ODOO_17,)


def is_due(plan_tier, last_attempt: datetime | None, now: datetime) -> bool:
    """Una empresa vuelve a sincronizar cuando pasó el intervalo de su plan desde el último intento, exitoso o no."""
    return last_attempt is not None and now - last_attempt >= timedelta(minutes=PLANS[plan_tier].sync_minutes)


async def due_tenants(db, now: datetime):
    last_log = (select(SyncLog.connection_id, func.max(SyncLog.occurred_at).label("at"))
                .where(SyncLog.action == "sync").group_by(SyncLog.connection_id).subquery())
    rows = await db.execute(
        select(Tenant.id, Tenant.plan_tier, ERPConnection.last_sync_at, last_log.c.at)
        .join(ERPConnection, ERPConnection.tenant_id == Tenant.id)
        .outerjoin(last_log, last_log.c.connection_id == ERPConnection.id)
        # Solo empresas que soporte ya sincronizó a mano una vez: así quedó validada la razón social.
        .where(Tenant.is_active, Tenant.id != DEMO_TENANT_ID, ERPConnection.erp_type.in_(SUPPORTED),
               ERPConnection.last_sync_at.is_not(None), func.jsonb_array_length(Tenant.erp_companies) > 0))
    return [tenant_id for tenant_id, plan, synced, attempted in rows
            if is_due(plan, max(filter(None, (synced, attempted))), now)]


async def sync_due_tenants():
    from app.api.superadmin import run_connector  # el flujo de sincronización vive en la API de soporte

    async with Session() as db:
        pending = await due_tenants(db, sync_time())
    for tenant_id in pending:
        async with Session() as db:
            try:
                await run_connector(tenant_id, db, sync=True)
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


if __name__ == "__main__":  # autoprueba de la regla de vencimiento
    from app.models import PlanTier
    now = datetime(2026, 12, 8, 12)
    assert not is_due(PlanTier.PULSO, None, now)
    assert not is_due(PlanTier.PULSO, now - timedelta(hours=23), now)
    assert is_due(PlanTier.PULSO, now - timedelta(hours=24), now)
    assert is_due(PlanTier.ESTRATEGA, now - timedelta(minutes=30), now)
    assert not is_due(PlanTier.BRUJULA, now - timedelta(hours=3), now)
    print("ok")
