import logging
from uuid import UUID
from secrets import token_urlsafe
from xmlrpc.client import Error as XMLRPCError

from cryptography.exceptions import InvalidTag
from cryptography.fernet import InvalidToken
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import ValidationError
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.core.access import require_superadmin
from app.core.db import get_db
from app.core.plans import ADDON_PRICES, ERP_SETUP_TIERS, PLANS, plan_catalog, tenant_plan
from app.core.sales_channels import normalize_source
from app.core.security import encrypt_erp_key, passwords
from app.models import ERPConnection, ERPType, Role, SyncLog, SyncStatus, Tenant, UnifiedInvoice, User, Warehouse
from app.models.accounts import DEMO_TENANT_ID, PasswordReset
from app.schemas.accounts import ConnectorConfig, DemoTenantUpdate, ERPScopeConfig, SalesChannelConfig, TenantCreate, TenantUpdate
from app.services.documents import lock_tenant
from app.services.demo_service import DEMO_COMPANIES, demo_scope, provision_demo, publish_demo_data, validate_demo_scope
from app.services.excel_import import parse_workbook, template
from app.services.sync_scheduler import due_tenants
from app.services.sync_service import connector_adapter, persist_snapshots, sync_lock_key, sync_time
from app.services.notification_service import queue_sync_alerts

router = APIRouter(prefix="/superadmin", tags=["superadmin"], dependencies=[Depends(require_superadmin)])
logger = logging.getLogger(__name__)


def tenant_data(tenant: Tenant):
    return {key: getattr(tenant, key) for key in (
        "extra_users", "extra_entities", "ai_packages", "financing_enabled", "legacy_channels", "single_channel",
        "id", "company_name", "plan_tier", "product_type", "paid_seats", "base_currency", "is_active", "is_demo", *SalesChannelConfig.model_fields,
    )}


def connector_data(connection: ERPConnection):
    return {key: getattr(connection, key) for key in (
        "id", "tenant_id", "erp_type", "url", "db_name", "username", "last_sync_at", "sync_status", "last_error_message",
    )}


@router.get("/pricing")
def pricing():
    return {**plan_catalog(), "addon_prices": ADDON_PRICES, "connected_plans": plan_catalog("connected")["plans"], "setup_tiers": ERP_SETUP_TIERS}


@router.get("/tenants")
async def tenants(db: AsyncSession = Depends(get_db)):
    return [tenant_data(row) for row in await db.scalars(select(Tenant).order_by(Tenant.company_name))]


def demo_data(tenant: Tenant, scope: dict[int, list[str]]):
    return {**tenant_data(tenant), "scope": scope, "data_updated_at": tenant.demo_data_updated_at,
            "companies": [{"id": company, "name": name, "warehouses": warehouses}
                          for company, (name, warehouses) in DEMO_COMPANIES.items()]}


@router.post("/demo")
async def prepare_demo(db: AsyncSession = Depends(get_db)):
    tenant = await provision_demo(db)
    scope = await demo_scope(db)
    await db.commit()
    return demo_data(tenant, scope)


async def get_demo(db: AsyncSession, lock: bool = False):
    tenant = await db.get(Tenant, DEMO_TENANT_ID, with_for_update=lock)
    if tenant is None:
        raise HTTPException(404, "La empresa demo todavía no está preparada.")
    return tenant


@router.get("/demo")
async def demo_details(db: AsyncSession = Depends(get_db)):
    tenant = await get_demo(db)
    return demo_data(tenant, await demo_scope(db))


@router.patch("/demo")
async def update_demo(payload: DemoTenantUpdate, db: AsyncSession = Depends(get_db)):
    validate_demo_scope(payload.scope, payload.plan_tier)
    tenant = await get_demo(db, lock=True)
    limit = PLANS[payload.plan_tier].user_limit
    if limit is not None and await db.scalar(select(func.count()).select_from(User).where(User.tenant_id == tenant.id)) > limit:
        raise HTTPException(409, "La empresa demo excede el límite de usuarios del plan seleccionado.")
    scope = {company: sorted(warehouses) for company, warehouses in payload.scope.items()}
    regenerate = scope != await demo_scope(db) or tenant.has_dual_sales_channels != payload.has_dual_sales_channels
    if tenant.is_active and not payload.is_active:
        await db.execute(update(User).where(User.tenant_id == tenant.id).values(
            credential_version=User.credential_version + 1))
    tenant.plan_tier = payload.plan_tier
    if tenant.plan_tier != "estratega":
        tenant.ai_packages = 0
    tenant.is_active = payload.is_active
    tenant.has_dual_sales_channels = payload.has_dual_sales_channels
    if regenerate:
        await publish_demo_data(db, tenant, scope)
    await db.commit()
    return demo_data(tenant, scope)


@router.post("/demo/refresh")
async def refresh_demo(db: AsyncSession = Depends(get_db)):
    tenant = await get_demo(db, lock=True)
    scope = await demo_scope(db)
    await publish_demo_data(db, tenant, scope)
    await db.commit()
    return demo_data(tenant, scope)


def configure_options(tenant: Tenant, payload: TenantCreate | TenantUpdate):
    if tenant.plan_tier != "estratega":
        if payload.ai_packages:
            raise HTTPException(422, "Los paquetes de IA solo están disponibles en Estratega.")
        tenant.ai_packages = 0
    for field in ("extra_users", "extra_entities", "ai_packages", "single_channel", "financing_enabled", "has_dual_sales_channels"):
        if isinstance(payload, TenantCreate) or field in payload.model_fields_set:
            setattr(tenant, field, getattr(payload, field))
    if tenant.plan_tier == "estratega":
        if payload.extra_users:
            raise HTTPException(422, "En Estratega usa el número de usuarios contratados.")
        tenant.extra_users = 0
    if tenant.plan_tier != "pulso" or tenant.product_type != "erp":
        if payload.financing_enabled:
            raise HTTPException(422, "El complemento de ventas financiadas solo aplica a Pulso ERP.")
        tenant.financing_enabled = False


@router.post("/tenants", status_code=201)
async def create_tenant(payload: TenantCreate, db: AsyncSession = Depends(get_db)):
    tenant = Tenant(product_type=payload.product_type, paid_seats=payload.paid_seats,
                    company_name=payload.company_name, plan_tier=payload.plan_tier, base_currency=payload.base_currency,
                    **payload.model_dump(include=set(SalesChannelConfig.model_fields)))
    configure_options(tenant, payload)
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
    await lock_tenant(db, tenant_id)
    tenant = await db.scalar(select(Tenant).where(Tenant.id == tenant_id).with_for_update())
    if tenant is None:
        raise HTTPException(404, "Empresa no encontrada.")
    if tenant.is_demo:
        raise HTTPException(409, "Edita la empresa en su panel de demostración.")
    product = payload.product_type or tenant.product_type
    seats = payload.paid_seats or tenant.paid_seats
    old_limit = tenant_plan(tenant).warehouse_limit
    tenant.product_type, tenant.paid_seats, tenant.plan_tier = product, seats, payload.plan_tier
    configure_options(tenant, payload)
    plan = tenant_plan(tenant)
    if product == "erp" and plan.warehouse_limit and (not old_limit or plan.warehouse_limit < old_limit):
        count = await db.scalar(select(func.count()).select_from(Warehouse).where(Warehouse.tenant_id == tenant_id))
        if count > plan.warehouse_limit:
            raise HTTPException(409, "La empresa tiene más almacenes de los que admite el plan.")
    if product == "erp" and plan.id == "pulso" and tenant.valuation_method != "average" and not old_limit:
        raise HTTPException(409, "Cambia la valuación a promedio antes de pasar a Pulso.")
    limit = plan.user_limit
    if len(tenant.erp_companies) > plan.legal_entity_limit:
        raise HTTPException(409, "Reduce las razones sociales del conector antes de cambiar el plan.")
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
    tenant.is_active = payload.is_active
    await db.commit()
    return tenant_data(tenant)


@router.get("/tenants/{tenant_id}/users")
async def tenant_users(tenant_id: UUID, db: AsyncSession = Depends(get_db)):
    rows = await db.execute(select(User.id, User.email, User.full_name, User.role).where(
        User.tenant_id == tenant_id).order_by(User.full_name, User.email))
    return [dict(row) for row in rows.mappings()]


@router.post("/tenants/{tenant_id}/users/{user_id}/reset-password")
async def reset_tenant_password(tenant_id: UUID, user_id: UUID, response: Response,
                                actor: User = Depends(require_superadmin), db: AsyncSession = Depends(get_db)):
    user = await db.scalar(select(User).where(User.id == user_id, User.tenant_id == tenant_id).with_for_update())
    if user is None:
        raise HTTPException(404, "Usuario no encontrado en esta empresa.")
    temporary = token_urlsafe(24)
    user.hashed_password = await run_in_threadpool(passwords.hash, temporary)
    user.credential_version += 1
    user.must_change_password = True
    db.add(PasswordReset(actor_id=actor.id, user_id=user.id, tenant_id=tenant_id))
    await db.commit()
    response.headers["Cache-Control"] = "no-store"
    return {"temporary_password": temporary}


@router.get("/connectors")
async def connectors(db: AsyncSession = Depends(get_db)):
    return [connector_data(row) for row in await db.scalars(select(ERPConnection))]


async def connection_for(db: AsyncSession, tenant_id: UUID, lock: bool = False):
    query = select(ERPConnection).where(ERPConnection.tenant_id == tenant_id)
    if lock:
        query = query.with_for_update()
    return await db.scalar(query)


async def scope_context(db: AsyncSession, tenant_id: UUID, lock: bool = False):
    query = select(Tenant).where(Tenant.id == tenant_id)
    tenant = await db.scalar(query.with_for_update() if lock else query)
    connection = await connection_for(db, tenant_id, lock)
    if tenant is None or connection is None or connection.erp_type != ERPType.ODOO_17:
        raise HTTPException(404, "Configura primero la conexión con Odoo 17.")
    return tenant, connection


async def odoo_request(connection, tenant, method, *args):
    try:
        adapter = connector_adapter(connection, tenant)
        return await run_in_threadpool(getattr(adapter, method), *args)
    except (InvalidTag, InvalidToken, XMLRPCError, OSError, ValueError, KeyError):
        raise HTTPException(502, "No se pudo consultar la configuración de Odoo 17.") from None


@router.get("/connectors/{tenant_id}/scope")
async def erp_scope(tenant_id: UUID, db: AsyncSession = Depends(get_db)):
    tenant, connection = await scope_context(db, tenant_id)
    companies = await odoo_request(connection, tenant, "discover_companies")
    employees = await odoo_request(connection, tenant, "find_partners", "", tenant.excluded_partner_ids) if tenant.excluded_partner_ids else []
    return {"companies": companies, "selected_ids": [item["id"] for item in tenant.erp_companies],
            "employees": employees, "exclude_intercompany": tenant.exclude_intercompany,
            "limit": tenant_plan(tenant).legal_entity_limit}


@router.get("/connectors/{tenant_id}/partners")
async def erp_partners(tenant_id: UUID, q: str = Query(min_length=2, max_length=100), db: AsyncSession = Depends(get_db)):
    tenant, connection = await scope_context(db, tenant_id)
    return await odoo_request(connection, tenant, "find_partners", q)


async def validate_erp_scope(tenant, connection, payload):
    companies = await odoo_request(connection, tenant, "discover_companies")
    requested = set(payload.company_ids)
    if len(requested) != len(payload.company_ids) or len(requested) > tenant_plan(tenant).legal_entity_limit:
        raise HTTPException(422, "La selección excede el límite de razones sociales del plan o incluye duplicados.")
    selected = [item for item in companies if item["id"] in requested]
    if len(selected) != len(requested):
        raise HTTPException(422, "Hay razones sociales que la cuenta de Odoo no puede consultar.")
    if any(item["currency"] != tenant.base_currency for item in selected):
        raise HTTPException(422, "Las razones sociales seleccionadas deben compartir la moneda base configurada en KÓRTEX.")
    group = {item["partner_id"] for item in companies if item["partner_id"]} if payload.exclude_intercompany else set()
    if group:
        group = set(await odoo_request(connection, tenant, "group_partner_ids", sorted(group)))
    employees = sorted(set(payload.employee_partner_ids))
    if employees:
        available = await odoo_request(connection, tenant, "find_partners", "", employees)
        if {row["id"] for row in available} != set(employees):
            raise HTTPException(422, "Hay contactos que la cuenta de Odoo no puede consultar.")
    return selected, employees, sorted(group)


@router.post("/connectors/{tenant_id}/scope/preview")
async def preview_erp_scope(tenant_id: UUID, payload: ERPScopeConfig, db: AsyncSession = Depends(get_db)):
    tenant, connection = await scope_context(db, tenant_id)
    _, employees, group = await validate_erp_scope(tenant, connection, payload)
    preview = await odoo_request(connection, tenant, "preview_sales", payload.company_ids, employees, group)
    return {**preview, "currency": tenant.base_currency}


@router.put("/connectors/{tenant_id}/scope")
async def save_erp_scope(tenant_id: UUID, payload: ERPScopeConfig, db: AsyncSession = Depends(get_db)):
    tenant, connection = await scope_context(db, tenant_id, lock=True)
    selected, employees, group = await validate_erp_scope(tenant, connection, payload)
    allowed = {str(item["id"]) for item in selected}
    previous = {str(item["id"]) for item in tenant.erp_companies}
    removed = previous - allowed
    if removed:
        members = await db.scalars(select(User).where(User.tenant_id == tenant.id, User.company_warehouses.is_not(None)))
        for member in members:
            member.company_warehouses = {key: values for key, values in member.company_warehouses.items() if key in allowed}
    tenant.erp_companies = [{"id": item["id"], "name": item["name"]} for item in selected]
    tenant.excluded_partner_ids, tenant.intercompany_partner_ids = employees, group
    tenant.exclude_intercompany = payload.exclude_intercompany
    if previous != allowed:
        connection.sync_status = None
    requires_sync = connection.last_sync_at is None or connection.sync_status is None
    await db.commit()
    return {"selected_ids": payload.company_ids, "requires_sync": requires_sync}


@router.put("/connectors/{tenant_id}")
async def configure(tenant_id: UUID, payload: ConnectorConfig, db: AsyncSession = Depends(get_db)):
    tenant = await db.scalar(select(Tenant).where(Tenant.id == tenant_id).with_for_update())
    if tenant is None:
        raise HTTPException(404, "Empresa no encontrada.")
    if tenant.is_demo:
        raise HTTPException(409, "La empresa demo usa datos ficticios y no admite conexiones ERP.")
    if payload.url.username is not None or payload.url.query is not None or payload.url.fragment is not None:
        raise HTTPException(422, "La URL debe contener solo el servidor y su ruta base.")
    connection = await connection_for(db, tenant_id, lock=True)
    if connection is None:
        connection = ERPConnection(tenant_id=tenant_id)
        db.add(connection)
    config = payload.model_dump(exclude={"api_key"}, mode="json")
    config["url"] = config["url"].rstrip("/")
    if tenant.erp_companies and any(getattr(connection, key) != config[key] for key in ("erp_type", "url", "db_name")):
        raise HTTPException(409, "Cambiar la base de Odoo requiere una migración de la configuración por soporte.")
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


async def run_connector(tenant_id: UUID, db: AsyncSession, sync: bool, *, automatic: bool = False):
    if sync and not await db.scalar(select(func.pg_try_advisory_xact_lock(sync_lock_key(tenant_id)))):
        raise HTTPException(409, "Ya hay una sincronización en curso. Intenta de nuevo en unos segundos.")
    tenant = await db.scalar(select(Tenant).where(Tenant.id == tenant_id).with_for_update())
    connection = await connection_for(db, tenant_id, lock=True)
    if tenant is None or connection is None:
        raise HTTPException(404, "Configura primero la conexión ERP.")
    if not tenant.is_active:
        raise HTTPException(409, "Empresa suspendida.")
    if connection.erp_type == ERPType.EXCEL:
        raise HTTPException(409, "Esta empresa carga sus datos por Excel. Sube el archivo actualizado.")
    if connection.erp_type != ERPType.ODOO_17:
        raise HTTPException(501, "El conector Profit Plus aún no está disponible.")
    # A queued job may have missed its slot or another worker may have completed it.
    if automatic and not await due_tenants(db, sync_time(), tenant_id):
        return None
    code, message = 200, "Autenticación y acceso a facturas verificados."
    try:
        adapter = connector_adapter(connection, tenant)
        if sync:
            company_ids = [item["id"] for item in tenant.erp_companies]
            if not company_ids and connection.last_sync_at is None:
                raise HTTPException(409, "Selecciona la razón social de Odoo antes de sincronizar.")
            snapshots = await run_in_threadpool(adapter.fetch_snapshots, company_ids)
            async with db.begin_nested():
                await persist_snapshots(db, tenant, snapshots)
            try:
                async with db.begin_nested():
                    await queue_sync_alerts(db, tenant, connection.last_sync_at)
            except SQLAlchemyError:
                logger.exception("No se pudieron preparar las alertas para %s", tenant.id)
            connection.last_sync_at = sync_time()
            products = sum(len(snapshot.products) for _, snapshot in snapshots)
            invoices = sum(len(snapshot.invoices) for _, snapshot in snapshots)
            message = f"Sincronización completada. {products} productos y {invoices} facturas."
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


XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MAX_EXCEL_BYTES = 20 * 1024 * 1024


@router.get("/excel-template")
def excel_template():
    return Response(template(), media_type=XLSX, headers={"Content-Disposition": 'attachment; filename="plantilla-kortex.xlsx"'})


@router.post("/connectors/{tenant_id}/import-excel")
async def import_excel(tenant_id: UUID, request: Request, db: AsyncSession = Depends(get_db)):
    if int(request.headers.get("content-length") or 0) > MAX_EXCEL_BYTES:
        raise HTTPException(413, "El archivo supera 20 MB.")
    content = await request.body()
    if not content or len(content) > MAX_EXCEL_BYTES:
        raise HTTPException(422, "Adjunta un archivo .xlsx de hasta 20 MB.")
    if not await db.scalar(select(func.pg_try_advisory_xact_lock(sync_lock_key(tenant_id)))):
        raise HTTPException(409, "Ya hay una sincronización en curso. Intenta de nuevo en unos segundos.")
    tenant = await db.scalar(select(Tenant).where(Tenant.id == tenant_id).with_for_update())
    if tenant is None:
        raise HTTPException(404, "Empresa no encontrada.")
    if tenant.is_demo or not tenant.is_active:
        raise HTTPException(409, "La empresa demo o suspendida no admite cargas.")
    connection = await connection_for(db, tenant_id, lock=True)
    if connection is not None and connection.erp_type != ERPType.EXCEL:
        raise HTTPException(409, "Esta empresa ya sincroniza desde su ERP.")
    try:
        snapshot = await run_in_threadpool(parse_workbook, content, tenant.base_currency)
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    if connection is None:
        connection = ERPConnection(tenant_id=tenant_id, erp_type=ERPType.EXCEL, url="", db_name="", username="", encrypted_api_key="")
        db.add(connection)
        await db.flush()
    if not tenant.erp_companies:
        tenant.erp_companies = [{"id": 1, "name": tenant.company_name}]
    async with db.begin_nested():
        await persist_snapshots(db, tenant, [(tenant.erp_companies[0]["id"], snapshot)])
    try:
        async with db.begin_nested():
            await queue_sync_alerts(db, tenant, connection.last_sync_at)
    except SQLAlchemyError:
        logger.exception("No se pudieron preparar las alertas para %s", tenant.id)
    connection.last_sync_at, connection.sync_status, connection.last_error_message = sync_time(), SyncStatus.HEALTHY, None
    message = f"Excel cargado. {len(snapshot.products)} productos y {len(snapshot.invoices)} facturas."
    db.add(SyncLog(connection_id=connection.id, action="sync", succeeded=True, message=message))
    await db.commit()
    return {"message": message, **connector_data(connection)}
