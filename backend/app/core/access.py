from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import Depends, HTTPException
from sqlalchemy import and_, false, or_
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import InvalidTokenError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.plans import tenant_plan
from app.core.security import token_subject
from app.models import Role, Tenant, User

bearer = HTTPBearer(auto_error=False)


def business_today():
    return datetime.now(ZoneInfo("America/Caracas")).date()


async def authenticated_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer), db: AsyncSession = Depends(get_db),
) -> User:
    failure = HTTPException(401, "Sesión inválida o expirada.", headers={"WWW-Authenticate": "Bearer"})
    if credentials is None:
        raise failure
    try:
        user_id, version = token_subject(credentials.credentials)
        user = await db.get(User, user_id)
    except (InvalidTokenError, ValueError):
        raise failure from None
    if user is None or user.credential_version != version:
        raise failure
    if user.tenant_id:
        tenant = await db.get(Tenant, user.tenant_id)
        if tenant is None or not tenant.is_active:
            raise HTTPException(403, "Empresa suspendida.")
    return user


async def current_user(user: User = Depends(authenticated_user)) -> User:
    if user.must_change_password:
        raise HTTPException(403, "Debes cambiar tu contraseña temporal.")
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
    available = tenant_plan(tenant).modules
    if user.role == Role.OWNER_ADMIN:
        return available | {"equipo", "suscripcion", "configuracion"}
    if user.role == Role.SALES_REP:
        return available & {"ventas", "finanzas", "clientes"} & set(user.allowed_modules)
    return available & set(user.allowed_modules)


async def require_module(module: str, user: User, db: AsyncSession) -> Tenant:
    tenant = await db.get(Tenant, user.tenant_id, populate_existing=True) if user.tenant_id else None
    if tenant is None or not tenant.is_active or module not in modules_for(user, tenant):
        raise HTTPException(403, "Módulo fuera de tu plan o permisos.")
    return tenant


def company_scope(tenant: Tenant, user: User, company_id: int | None = None) -> list[int]:
    ids = [item["id"] for item in tenant.erp_companies] or [0]
    if user.role != Role.OWNER_ADMIN:
        scopes = user.company_warehouses
        ids = [item for item in ids if str(item) in scopes] if scopes is not None else [item for item in ids if item == 0]
    if company_id is not None:
        if company_id not in ids:
            raise HTTPException(403, "Razón social fuera de tus permisos.")
        return [company_id]
    return ids


def scoped_warehouses(user: User, company_ids: list[int]) -> dict[str, list[str]]:
    explicit = user.company_warehouses
    return {str(item): explicit.get(str(item), []) if explicit is not None else user.allowed_warehouses for item in company_ids}


def report_predicates(table, user: User, company_ids: list[int], warehouse: str | None = None):
    filters = [table.tenant_id == user.tenant_id, table.erp_company_id.in_(company_ids)]
    if user.role != Role.OWNER_ADMIN:
        scopes = scoped_warehouses(user, company_ids)
        pairs = [and_(table.erp_company_id == int(key), table.warehouse_name.in_(names))
                 for key, names in scopes.items() if names]
        if warehouse is not None and not any(warehouse in names for names in scopes.values()):
            raise HTTPException(403, "Almacén fuera de tus permisos.")
        filters.append(or_(*pairs) if pairs else false())
    if warehouse is not None:
        filters.append(table.warehouse_name == warehouse)
    if hasattr(table, "salesperson_name") and user.role == Role.SALES_REP:
        filters.append(table.salesperson_name == user.erp_salesperson_name)
    return filters
