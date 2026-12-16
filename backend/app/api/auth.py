from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select, union, update
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.core.access import authenticated_user, company_scope, current_user, modules_for, report_predicates
from app.core.config import settings
from app.core.db import get_db
from app.core.plans import PLANS, tenant_plan
from app.core.security import DUMMY_PASSWORD_HASH, issue_token, passwords
from app.models import Role, Tenant, UnifiedInvoice, User, WarehouseStock
from app.schemas.accounts import ChangePassword, Login
from app.services.sync_service import tenant_sync_status
from app.services.operation_reports import native_source, warehouse_names

router = APIRouter(prefix="/auth", tags=["auth"])


@router.get("/demo")
def demo():
    return {"enabled": settings().demo_enabled}


@router.post("/login")
async def login(payload: Login, db: AsyncSession = Depends(get_db)):
    user = await db.scalar(select(User).where(User.email == payload.email))
    valid = await run_in_threadpool(passwords.verify, payload.password, user.hashed_password if user else DUMMY_PASSWORD_HASH)
    if not valid or user is None:
        raise HTTPException(401, "Correo o contraseña incorrectos.")
    if user.tenant_id:
        tenant = await db.get(Tenant, user.tenant_id)
        if tenant is None or not tenant.is_active:
            raise HTTPException(403, "Empresa suspendida.")
    return {"access_token": issue_token(user.id, user.credential_version), "token_type": "bearer"}


@router.post("/change-password")
async def change_password(payload: ChangePassword, user: User = Depends(authenticated_user),
                          db: AsyncSession = Depends(get_db)):
    if payload.current_password == payload.new_password:
        raise HTTPException(422, "La nueva contraseña debe ser distinta.")
    if not await run_in_threadpool(passwords.verify, payload.current_password, user.hashed_password):
        raise HTTPException(401, "La contraseña actual es incorrecta.")
    version = user.credential_version + 1
    changed = await db.scalar(update(User).where(User.id == user.id, User.credential_version == version - 1).values(
        hashed_password=await run_in_threadpool(passwords.hash, payload.new_password),
        must_change_password=False, credential_version=version,
    ).returning(User.id))
    if changed is None:
        raise HTTPException(409, "La credencial cambió. Inicia sesión de nuevo.")
    await db.commit()
    return {"access_token": issue_token(changed, version), "token_type": "bearer"}


@router.get("/me")
async def me(user: User = Depends(authenticated_user), db: AsyncSession = Depends(get_db)):
    response = {
        "id": user.id, "email": user.email, "full_name": user.full_name,
        "role": user.role, "can_view_margins": user.can_view_margins, "modules": [], "warehouses": [],
        "tenant": None, "sync": None, "companies": [], "must_change_password": user.must_change_password,
    }
    if user.must_change_password:
        return response
    if user.tenant_id:
        tenant = await db.get(Tenant, user.tenant_id)
        response["tenant"] = {"id": tenant.id, "company_name": tenant.company_name, "plan_tier": tenant.plan_tier, "product_type": tenant.product_type,
                              "permits_financing": tenant.permits_financing, "single_channel": tenant.single_channel,
                              "warehouse_limit": tenant_plan(tenant).warehouse_limit,
                              "has_dual_sales_channels": tenant.has_dual_sales_channels,
                              "is_demo": tenant.is_demo,
                              "plan_name": PLANS[tenant.plan_tier].name,
                              "base_currency": tenant.base_currency}
        response["modules"] = sorted(modules_for(user, tenant))
        ids = company_scope(tenant, user)
        invoices = select(UnifiedInvoice.erp_company_id, UnifiedInvoice.warehouse_name).where(
            *report_predicates(UnifiedInvoice, user, ids), UnifiedInvoice.warehouse_name.is_not(None))
        inventory = select(WarehouseStock.erp_company_id, WarehouseStock.warehouse_name).where(
            *report_predicates(WarehouseStock, user, ids))
        warehouse_query = union(invoices, inventory) if user.role == Role.OWNER_ADMIN or "inventario" in response["modules"] else invoices.distinct()
        warehouses = (await db.execute(warehouse_query)).all()
        if await native_source(db, tenant):
            response["native_reports"] = True
            response["warehouses"] = await warehouse_names(db, tenant, user)
        else:
            response["warehouses"] = sorted({name for _, name in warehouses})
            if tenant.product_type == "erp" and not tenant.is_demo and user.role == Role.OWNER_ADMIN:
                response["operation_warehouses"] = await warehouse_names(db, tenant, user)
        response["companies"] = [{"id": item["id"], "name": item["name"],
                                  "warehouses": sorted(name for cid, name in warehouses if cid == item["id"])}
                                 for item in tenant.erp_companies if item["id"] in ids]
        response["sync"] = await tenant_sync_status(db, tenant)
    return response


@router.get("/sync")
async def sync_status(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    tenant = await db.get(Tenant, user.tenant_id) if user.tenant_id else None
    return await tenant_sync_status(db, tenant) if tenant is not None else None
