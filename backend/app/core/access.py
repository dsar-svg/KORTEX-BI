from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import InvalidTokenError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.plans import PLANS
from app.core.security import token_subject
from app.models import Role, Tenant, User

bearer = HTTPBearer(auto_error=False)


def business_today():
    return datetime.now(ZoneInfo("America/Caracas")).date()


async def current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer), db: AsyncSession = Depends(get_db),
) -> User:
    failure = HTTPException(401, "Sesión inválida o expirada.", headers={"WWW-Authenticate": "Bearer"})
    if credentials is None:
        raise failure
    try:
        user = await db.get(User, token_subject(credentials.credentials))
    except (InvalidTokenError, ValueError):
        raise failure from None
    if user is None:
        raise failure
    if user.tenant_id:
        tenant = await db.get(Tenant, user.tenant_id)
        if tenant is None or not tenant.is_active:
            raise HTTPException(403, "Empresa suspendida.")
    return user


async def require_superadmin(user: User = Depends(current_user)) -> User:
    if user.role != Role.SUPERADMIN:
        raise HTTPException(403, "Acceso exclusivo de soporte.")
    return user


async def require_owner(user: User = Depends(current_user)) -> User:
    if user.role != Role.OWNER_ADMIN:
        raise HTTPException(403, "Acceso exclusivo de la dirección de la empresa.")
    return user


def modules_for(user: User, tenant: Tenant) -> frozenset[str]:
    available = PLANS[tenant.plan_tier].modules
    if user.role == Role.OWNER_ADMIN:
        return available | {"equipo", "suscripcion"}
    if user.role == Role.SALES_REP:
        return available & {"ventas", "finanzas"} & set(user.allowed_modules)
    return available & set(user.allowed_modules)


async def require_module(module: str, user: User, db: AsyncSession) -> Tenant:
    tenant = await db.get(Tenant, user.tenant_id, populate_existing=True) if user.tenant_id else None
    if tenant is None or not tenant.is_active or module not in modules_for(user, tenant):
        raise HTTPException(403, "Módulo fuera de tu plan o permisos.")
    return tenant


def warehouse_predicates(column, user: User, warehouse: str | None = None):
    predicates = []
    if user.role != Role.OWNER_ADMIN:
        predicates.append(column.in_(user.allowed_warehouses))
    if warehouse is not None:
        if user.role != Role.OWNER_ADMIN and warehouse not in user.allowed_warehouses:
            raise HTTPException(403, "Almacén fuera de tus permisos.")
        predicates.append(column == warehouse)
    return predicates


def invoice_predicates(table, user: User, warehouse: str | None = None):
    predicates = [table.tenant_id == user.tenant_id, *warehouse_predicates(table.warehouse_name, user, warehouse)]
    if user.role == Role.SALES_REP:
        predicates.append(table.salesperson_name == user.erp_salesperson_name)
    return predicates
