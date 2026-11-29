from uuid import UUID
from xmlrpc.client import Error as XMLRPCError

from cryptography.exceptions import InvalidTag
from cryptography.fernet import InvalidToken
from fastapi import APIRouter, Depends, HTTPException
from pydantic import ValidationError
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.core.access import require_superadmin
from app.core.db import get_db
from app.core.plans import ERP_SETUP_TIERS, PLANS, plan_catalog
from app.core.sales_channels import normalize_source
from app.core.security import encrypt_erp_key, passwords
from app.models import ERPConnection, ERPType, Role, SyncLog, SyncStatus, Tenant, UnifiedInvoice, User
from app.schemas.accounts import ConnectorConfig, SalesChannelConfig, TenantCreate, TenantUpdate
from app.services.sync_service import connector_adapter, persist_snapshot, sync_time

router = APIRouter(prefix="/superadmin", tags=["superadmin"], dependencies=[Depends(require_superadmin)])


def tenant_data(tenant: Tenant):
    return {key: getattr(tenant, key) for key in (
        "id", "company_name", "plan_tier", "base_currency", "is_active", *SalesChannelConfig.model_fields,
    )}


def connector_data(connection: ERPConnection):
    return {key: getattr(connection, key) for key in (
        "id", "tenant_id", "erp_type", "url", "db_name", "username", "last_sync_at", "sync_status", "last_error_message",
    )}


@router.get("/pricing")
def pricing():
    return {**plan_catalog(), "setup_tiers": ERP_SETUP_TIERS}


@router.get("/tenants")
async def tenants(db: AsyncSession = Depends(get_db)):
    return [tenant_data(row) for row in await db.scalars(select(Tenant).order_by(Tenant.company_name))]


@router.post("/tenants", status_code=201)
async def create_tenant(payload: TenantCreate, db: AsyncSession = Depends(get_db)):
    tenant = Tenant(company_name=payload.company_name, plan_tier=payload.plan_tier, base_currency=payload.base_currency,
                    **payload.model_dump(include=set(SalesChannelConfig.model_fields)))
    db.add(tenant)
    await db.flush()
    db.add(User(tenant_id=tenant.id, role=Role.OWNER_ADMIN, email=payload.owner_email, full_name=payload.owner_name,
                hashed_password=await run_in_threadpool(passwords.hash, payload.owner_password), can_view_margins=True))
    try:
        await db.commit()
    except IntegrityError:
        raise HTTPException(409, "El correo ya está registrado.") from None
    return tenant_data(tenant)


@router.patch("/tenants/{tenant_id}")
async def update_tenant(tenant_id: UUID, payload: TenantUpdate, db: AsyncSession = Depends(get_db)):
    tenant = await db.scalar(select(Tenant).where(Tenant.id == tenant_id).with_for_update())
    if tenant is None:
        raise HTTPException(404, "Empresa no encontrada.")
    limit = PLANS[payload.plan_tier].user_limit
    if limit is not None and await db.scalar(select(func.count()).select_from(User).where(User.tenant_id == tenant_id)) > limit:
        raise HTTPException(409, "La empresa excede el límite de usuarios del plan seleccionado.")
    fields = set(SalesChannelConfig.model_fields)
    previous = {field: getattr(tenant, field) for field in fields}
    changes = payload.model_dump(include=fields, exclude_unset=True)
    try:
        config = SalesChannelConfig.model_validate({**previous, **changes})
    except ValidationError:
        raise HTTPException(422, "Un valor del ERP no puede pertenecer a ambos canales.") from None
    rule_changed = config.sales_channel_rule != tenant.sales_channel_rule or any(
        set(map(normalize_source, getattr(config, field))) != set(map(normalize_source, previous[field]))
        for field in ("wholesale_erp_values", "retail_erp_values")
    )
    for key, value in changes.items():
        setattr(tenant, key, value)
    if rule_changed:
        await db.execute(update(UnifiedInvoice).where(UnifiedInvoice.tenant_id == tenant_id,
                                                      UnifiedInvoice.sales_channel.is_not(None)).values(sales_channel=None))
    tenant.plan_tier, tenant.is_active = payload.plan_tier, payload.is_active
    await db.commit()
    return tenant_data(tenant)


@router.get("/connectors")
async def connectors(db: AsyncSession = Depends(get_db)):
    return [connector_data(row) for row in await db.scalars(select(ERPConnection))]


async def connection_for(db: AsyncSession, tenant_id: UUID, lock: bool = False):
    query = select(ERPConnection).where(ERPConnection.tenant_id == tenant_id)
    if lock:
        query = query.with_for_update()
    return await db.scalar(query)


@router.put("/connectors/{tenant_id}")
async def configure(tenant_id: UUID, payload: ConnectorConfig, db: AsyncSession = Depends(get_db)):
    tenant = await db.scalar(select(Tenant).where(Tenant.id == tenant_id).with_for_update())
    if tenant is None:
        raise HTTPException(404, "Empresa no encontrada.")
    if payload.url.username is not None or payload.url.query is not None or payload.url.fragment is not None:
        raise HTTPException(422, "La URL debe contener solo el servidor y su ruta base.")
    connection = await connection_for(db, tenant_id, lock=True)
    if connection is None:
        connection = ERPConnection(tenant_id=tenant_id)
        db.add(connection)
    config = payload.model_dump(exclude={"api_key"}, mode="json")
    config["url"] = config["url"].rstrip("/")
    if any(getattr(connection, key) != value for key, value in config.items()) and payload.api_key is None:
        raise HTTPException(422, "Introduce la clave API para guardar nuevos datos de conexión.")
    for key, value in config.items():
        setattr(connection, key, value)
    if payload.api_key:
        try:
            connection.encrypted_api_key = encrypt_erp_key(payload.api_key.get_secret_value(), tenant.id)
        except ValueError:
            raise HTTPException(503, "La clave de cifrado ERP requiere configuración.") from None
        connection.sync_status, connection.last_error_message = None, None
    await db.commit()
    return connector_data(connection)


@router.get("/connectors/{tenant_id}/logs")
async def connector_logs(tenant_id: UUID, db: AsyncSession = Depends(get_db)):
    rows = await db.scalars(select(SyncLog).join(ERPConnection).where(ERPConnection.tenant_id == tenant_id)
                           .order_by(SyncLog.occurred_at.desc()).limit(30))
    return [{key: getattr(row, key) for key in ("id", "occurred_at", "action", "succeeded", "message")} for row in rows]


async def run_connector(tenant_id: UUID, db: AsyncSession, sync: bool):
    tenant = await db.scalar(select(Tenant).where(Tenant.id == tenant_id).with_for_update())
    connection = await connection_for(db, tenant_id, lock=True)
    if tenant is None or connection is None:
        raise HTTPException(404, "Configura primero la conexión ERP.")
    if not tenant.is_active:
        raise HTTPException(409, "Empresa suspendida.")
    if connection.erp_type != ERPType.ODOO_17:
        raise HTTPException(501, "El conector Profit Plus aún no está disponible.")
    code, message = 200, "Autenticación y acceso a facturas verificados."
    try:
        adapter = connector_adapter(connection, tenant)
        if sync:
            snapshot = await run_in_threadpool(adapter.fetch_snapshot)
            async with db.begin_nested():
                await persist_snapshot(db, tenant, snapshot)
            connection.last_sync_at = sync_time()
            message = f"Sincronización completada. {len(snapshot.products)} productos y {len(snapshot.invoices)} facturas."
        else:
            await run_in_threadpool(adapter.test_connection)
    except (InvalidTag, InvalidToken, XMLRPCError, OSError, ValueError, KeyError):
        code, message = 502, "No se pudo validar la conexión o importar los datos de Odoo 17."
    if code != 200:
        connection.sync_status, connection.last_error_message = SyncStatus.ERROR, message
    elif sync:
        connection.sync_status, connection.last_error_message = SyncStatus.HEALTHY, None
    db.add(SyncLog(connection_id=connection.id, action="sync" if sync else "test",
                   succeeded=code == 200, message=message))
    await db.commit()
    if code != 200:
        raise HTTPException(code, message)
    return {"message": message, **connector_data(connection)}


@router.post("/connectors/{tenant_id}/test-connection")
async def test_connection(tenant_id: UUID, db: AsyncSession = Depends(get_db)):
    return await run_connector(tenant_id, db, sync=False)


@router.post("/connectors/{tenant_id}/sync-now")
async def sync_now(tenant_id: UUID, db: AsyncSession = Depends(get_db)):
    return await run_connector(tenant_id, db, sync=True)
