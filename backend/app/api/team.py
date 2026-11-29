from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.core.access import require_owner
from app.core.db import get_db
from app.core.plans import PLANS
from app.core.security import passwords
from app.models import Role, Tenant, User
from app.schemas.accounts import MemberConfig, MemberCreate

router = APIRouter(prefix="/team", tags=["equipo"])


def member_data(user: User):
    return {key: getattr(user, key) for key in (
        "id", "email", "full_name", "role", "erp_salesperson_name", "allowed_modules", "allowed_warehouses",
        "can_view_margins",
    )}


def member_config(payload: MemberConfig, tenant: Tenant):
    fields = payload.model_dump(include=set(MemberConfig.model_fields))
    requested = set(payload.allowed_modules)
    if not requested <= PLANS[tenant.plan_tier].modules:
        raise HTTPException(422, "El plan no incluye todos los módulos seleccionados.")
    if payload.role == Role.SALES_REP:
        if not payload.erp_salesperson_name or not requested <= {"ventas", "finanzas"}:
            raise HTTPException(422, "El vendedor requiere un nombre de Odoo y acceso limitado a ventas y finanzas.")
        fields["can_view_margins"] = False
    return fields


@router.get("")
async def list_team(owner: User = Depends(require_owner), db: AsyncSession = Depends(get_db)):
    rows = await db.scalars(select(User).where(User.tenant_id == owner.tenant_id).order_by(User.email))
    return [member_data(user) for user in rows]


@router.post("", status_code=201)
async def create_member(payload: MemberCreate, owner: User = Depends(require_owner), db: AsyncSession = Depends(get_db)):
    tenant = await db.scalar(select(Tenant).where(Tenant.id == owner.tenant_id).with_for_update())
    count = await db.scalar(select(func.count()).select_from(User).where(User.tenant_id == owner.tenant_id))
    limit = PLANS[tenant.plan_tier].user_limit
    if limit is not None and count >= limit:
        raise HTTPException(409, "La empresa alcanzó el límite de usuarios del plan.")
    user = User(tenant_id=owner.tenant_id, email=payload.email, **member_config(payload, tenant),
                hashed_password=await run_in_threadpool(passwords.hash, payload.password))
    db.add(user)
    try:
        await db.commit()
    except IntegrityError:
        raise HTTPException(409, "El correo ya está registrado.") from None
    return member_data(user)


@router.patch("/{member_id}")
async def edit_member(member_id: UUID, payload: MemberConfig,
                      owner: User = Depends(require_owner), db: AsyncSession = Depends(get_db)):
    user = await db.scalar(select(User).where(User.id == member_id, User.tenant_id == owner.tenant_id,
                                             User.role.in_([Role.AREA_MANAGER, Role.SALES_REP])))
    if user is None:
        raise HTTPException(404, "Usuario no encontrado.")
    tenant = await db.get(Tenant, owner.tenant_id)
    for key, value in member_config(payload, tenant).items():
        setattr(user, key, value)
    await db.commit()
    return member_data(user)
