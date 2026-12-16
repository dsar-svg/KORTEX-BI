from datetime import date, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.core.access import business_today, company_scope, current_user, require_module, require_owner
from app.core.db import get_db
from app.core.sales_channels import SalesChannel
from app.models import PlanTier, User
from app.services.customer_service import Customers
from app.services.excel_reports import export_analytics
from app.services.finance_planning import cash_plan, has_operations, operations_plan
from app.services.kpi_service import Analytics

router = APIRouter(prefix="/analytics", tags=["analytics"])
Module = Literal["pulso", "ventas", "finanzas", "inventario"]
CustomerStatus = Literal["all", "active", "cooling", "at_risk", "pending"]
CustomerSort = Literal["volume", "margin"]


async def customer_scope(
    start: date | None = None, end: date | None = None,
    warehouse: str | None = Query(default=None, max_length=240),
    company_id: int | None = Query(default=None, gt=0, le=2147483647),
    sales_channel: Literal["all", "mayor", "detal"] | None = None,
    channel: SalesChannel | None = None,
    source: Literal["auto", "operations"] = "auto",
    user: User = Depends(current_user), db: AsyncSession = Depends(get_db),
):
    end = end or business_today()
    start = start or end - timedelta(days=29)
    if end < start or start.year < 1900 or (end - start).days > 730 or end > business_today():
        raise HTTPException(422, "Selecciona un intervalo válido de hasta 731 días y sin fechas futuras.")
    if sales_channel is not None:
        alias = {"all": None, "mayor": SalesChannel.WHOLESALE, "detal": SalesChannel.RETAIL}[sales_channel]
        if channel is not None and channel != alias:
            raise HTTPException(422, "Selecciona un solo canal de venta.")
        channel = alias
    await db.commit()
    await db.connection(execution_options={"isolation_level": "REPEATABLE READ"})
    tenant = await require_module("clientes", user, db)
    if channel is not None and not tenant.has_dual_sales_channels:
        raise HTTPException(422, "La empresa no tiene habilitada la segmentación por canal.")
    return await Customers.for_report(db, user, tenant, start, end, warehouse, channel, company_id, "clientes", source)


@router.get("/clientes")
async def customers(
    search: str = Query(default="", max_length=160),
    status: CustomerStatus = "all", sort: CustomerSort = "volume",
    offset: int = Query(default=0, ge=0), limit: int = Query(default=30, ge=1, le=100),
    service: Customers = Depends(customer_scope),
):
    snapshot = await service.available()
    listing = await service.listing(search.strip(), status, sort, offset, limit) if snapshot else {
        "metrics": {}, "customers": [], "total": 0,
    }
    return {"currency": service.currency, "source": "operations" if service.native else "connected", "start": service.start, "end": service.end,
            "has_snapshot": snapshot, **listing}


@router.get("/clientes/export.xlsx")
async def export_customers(search: str = Query(default="", max_length=160), status: CustomerStatus = "all",
                           sort: CustomerSort = "volume", service: Customers = Depends(customer_scope)):
    snapshot = await service.available()
    data = await service.listing(search.strip(), status, sort, 0, 20001) if snapshot else {"metrics": {}, "customers": [], "total": 0}
    if data["total"] > 20000:
        raise HTTPException(413, "Acota la búsqueda a un máximo de 20.000 clientes por archivo.")
    await service.db.commit()
    return await run_in_threadpool(export_analytics, "clientes", service, data)


@router.get("/clientes/{customer_name:path}")
async def customer_detail(customer_name: str, service: Customers = Depends(customer_scope)):
    if not 1 <= len(customer_name) <= 320:
        raise HTTPException(422, "Nombre de cliente no válido.")
    detail = await service.detail(customer_name)
    if detail is None:
        raise HTTPException(404, "Cliente fuera del alcance seleccionado.")
    return {"currency": service.currency, "source": "operations" if service.native else "connected", **detail}


async def analytics_scope(
    module: Module, start: date | None = None, end: date | None = None,
    warehouse: str | None = Query(default=None, max_length=240), channel: SalesChannel | None = None,
    company_id: int | None = Query(default=None, gt=0, le=2147483647),
    source: Literal["auto", "operations"] = "auto",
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
    return await Analytics.for_report(db, user, tenant, start, end, warehouse, channel, company_id, module, source)


async def analytics_data(module: Module, service: Analytics):
    handler = {"pulso": service.pulse, "ventas": service.sales, "finanzas": service.finance, "inventario": service.inventory}
    snapshot = await service.available()
    data = await handler[module]() if snapshot else {"metrics": {}}
    return {"currency": service.currency, "source": "operations" if service.native else "connected", "start": service.start, "end": service.end, "has_snapshot": snapshot, **data}


@router.get("/finanzas/planificador")
async def cash_planner(
    source: Literal["auto", "operations", "erp"] | None = None,
    days: int = Query(default=30, ge=30, le=90),
    delay: int = Query(default=0, ge=0, le=30),
    company_id: int | None = Query(default=None, gt=0, le=2147483647),
    owner: User = Depends(require_owner), db: AsyncSession = Depends(get_db),
):
    await db.commit()
    await db.connection(execution_options={"isolation_level": "REPEATABLE READ"})
    tenant = await require_module("finanzas", owner, db)
    if tenant.plan_tier == PlanTier.PULSO:
        raise HTTPException(403, "La proyección de caja está disponible desde el Plan Brújula.")
    if tenant.plan_tier == PlanTier.BRUJULA and (days != 30 or delay):
        raise HTTPException(403, "Los horizontes de 60 y 90 días y los escenarios de atraso están disponibles en Estratega.")
    companies = company_scope(tenant, owner, company_id)
    if source is None:
        source = "erp" if company_id is not None else "auto"
    if tenant.product_type == "connected":
        if source == "operations":
            raise HTTPException(403, "La proyección de Operación requiere KÓRTEX ERP.")
        source = "erp"
    if source == "operations" and not owner.can_view_margins:
        raise HTTPException(403, "La caja de Operación requiere permiso para ver márgenes.")
    if source == "operations" or (source == "auto" and owner.can_view_margins
                                  and await has_operations(db, tenant.id)):
        return await operations_plan(db, tenant.id, business_today(), days, delay)
    if len(companies) != 1:
        raise HTTPException(422, "Selecciona una razón social para proyectar la caja.")
    return await cash_plan(db, tenant, companies[0], business_today(), days, delay)


@router.get("/{module}/export.xlsx")
async def export_module(module: Module, section: Literal["all", "ranking", "overdue_customers", "overdue_invoices"] = "all",
                        service: Analytics = Depends(analytics_scope)):
    if section != "all" and section not in {"ventas": {"ranking"}, "finanzas": {"overdue_customers", "overdue_invoices"}}.get(module, set()):
        raise HTTPException(422, "La sección no corresponde al módulo seleccionado.")
    data = await analytics_data(module, service)
    await service.db.commit()
    return await run_in_threadpool(export_analytics, module, service, data, section)


@router.get("/{module}")
async def analytics(module: Module, service: Analytics = Depends(analytics_scope)):
    return await analytics_data(module, service)
