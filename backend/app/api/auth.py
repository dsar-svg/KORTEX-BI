from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select, union
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.core.access import current_user, invoice_predicates, modules_for, warehouse_predicates
from app.core.config import settings
from app.core.db import get_db
from app.core.plans import PLANS
from app.core.security import DUMMY_PASSWORD_HASH, issue_token, passwords
from app.models import ERPConnection, Role, Tenant, UnifiedInvoice, User, WarehouseStock
from app.schemas.accounts import Login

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
    return {"access_token": issue_token(user.id), "token_type": "bearer"}


@router.get("/me")
async def me(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    response = {
        "id": user.id, "email": user.email, "full_name": user.full_name,
        "role": user.role, "can_view_margins": user.can_view_margins, "modules": [], "warehouses": [],
        "tenant": None, "sync": None,
    }
    if user.tenant_id:
        tenant = await db.get(Tenant, user.tenant_id)
        response["tenant"] = {"id": tenant.id, "company_name": tenant.company_name, "plan_tier": tenant.plan_tier,
                              "has_dual_sales_channels": tenant.has_dual_sales_channels,
                              "plan_name": PLANS[tenant.plan_tier].name,
                              "base_currency": tenant.base_currency}
        response["modules"] = sorted(modules_for(user, tenant))
        invoices = select(UnifiedInvoice.warehouse_name).where(
            *invoice_predicates(UnifiedInvoice, user), UnifiedInvoice.warehouse_name.is_not(None))
        inventory = select(WarehouseStock.warehouse_name).where(
            WarehouseStock.tenant_id == tenant.id, *warehouse_predicates(WarehouseStock.warehouse_name, user))
        warehouse_query = union(invoices, inventory) if user.role == Role.OWNER_ADMIN or "inventario" in response["modules"] else invoices.distinct()
        response["warehouses"] = sorted((await db.scalars(warehouse_query)).all())
        sync = (await db.execute(select(ERPConnection.sync_status, ERPConnection.last_sync_at).where(
            ERPConnection.tenant_id == tenant.id))).first()
        if sync is not None:
            response["sync"] = {"status": sync.sync_status, "last_sync_at": sync.last_sync_at}
    return response
