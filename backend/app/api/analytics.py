from datetime import date, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.access import business_today, current_user, require_module
from app.core.db import get_db
from app.core.sales_channels import SalesChannel
from app.models import User
from app.services.kpi_service import Analytics

router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.get("/{module}")
async def analytics(
    module: Literal["pulso", "ventas", "finanzas", "inventario"], start: date | None = None, end: date | None = None,
    warehouse: str | None = Query(default=None, max_length=240), channel: SalesChannel | None = None,
    company_id: int | None = Query(default=None, gt=0, le=2147483647),
    user: User = Depends(current_user), db: AsyncSession = Depends(get_db),
):
    end = end or business_today()
    start = start or end - timedelta(days=29)
    if end < start or start.year < 1900 or (end - start).days > 730 or end > business_today():
        raise HTTPException(422, "Selecciona un intervalo válido de hasta 731 días y sin fechas futuras.")
    # La autorización abrió una transacción de lectura. Las métricas comparten la siguiente instantánea.
    await db.commit()
    await db.connection(execution_options={"isolation_level": "REPEATABLE READ"})
    tenant = await require_module(module, user, db)
    if channel is not None and not tenant.has_dual_sales_channels:
        raise HTTPException(422, "La empresa no tiene habilitada la segmentación por canal.")
    service = Analytics(db, user, tenant, start, end, warehouse, channel, company_id)
    handler = {"pulso": service.pulse, "ventas": service.sales, "finanzas": service.finance, "inventario": service.inventory}
    return {"currency": tenant.base_currency, "start": start, "end": end, **await handler[module]()}
