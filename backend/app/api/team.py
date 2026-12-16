from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.core.access import require_owner
from app.core.db import get_db
from app.core.plans import tenant_plan
from app.core.security import passwords
from app.models import PlanTier, Role, Tenant, UnifiedInvoice, User, WarehouseStock
from app.schemas.accounts import MemberConfig, MemberCreate

router = APIRouter(prefix="/team", tags=["equipo"])


def member_data(user: User):
    return {key: getattr(user, key) for key in (
        "id", "email", "full_name", "role", "erp_salesperson_name", "allowed_modules", "allowed_warehouses",
        "can_view_margins", "company_warehouses",
    )}


async def member_config(payload: MemberConfig, tenant: Tenant, db: AsyncSession, existing: User | None = None):
    fields = payload.model_dump(include=set(MemberConfig.model_fields))
    if tenant.plan_tier == PlanTier.PULSO:
        if existing is None and payload.role != Role.OWNER_ADMIN:
            raise HTTPException(422, "Pulso solo permite crear administradores.")
        if existing is not None and payload.role != existing.role:
            raise HTTPException(422, "Pulso no permite cambiar el rol de una cuenta anterior.")
    if payload.role == Role.OWNER_ADMIN:
        if existing is not None or tenant.plan_tier != PlanTier.PULSO:
            raise HTTPException(422, "No se puede asignar este rol.")
        if payload.allowed_modules or payload.allowed_warehouses or payload.company_warehouses is not None or payload.erp_salesperson_name:
            raise HTTPException(422, "El administrador tiene acceso completo a la empresa.")
        fields["can_view_margins"] = True
        return fields
    requested = set(payload.allowed_modules)
    if not requested <= tenant_plan(tenant).modules:
        raise HTTPException(422, "El plan no incluye todos los módulos seleccionados.")
    if payload.role == Role.SALES_REP:
        if not payload.erp_salesperson_name or not requested <= {"ventas", "clientes", "finanzas"}:
            raise HTTPException(422, "El vendedor requiere un nombre de Odoo y acceso limitado a ventas, clientes y finanzas.")
        fields["can_view_margins"] = False
    company_ids = [item["id"] for item in tenant.erp_companies]
    if company_ids and (payload.company_warehouses is None or
                        not payload.company_warehouses.keys() <= {str(number) for number in company_ids}):
        raise HTTPException(422, "Indica los permisos para las razones sociales de la empresa.")
    if payload.company_warehouses is not None:
        if not company_ids:
            raise HTTPException(422, "La empresa todavía no tiene razones sociales seleccionadas.")
        stock = select(WarehouseStock.erp_company_id, WarehouseStock.warehouse_name).where(
            WarehouseStock.tenant_id == tenant.id, WarehouseStock.erp_company_id.in_(company_ids))
        invoices = select(UnifiedInvoice.erp_company_id, UnifiedInvoice.warehouse_name).where(
            UnifiedInvoice.tenant_id == tenant.id, UnifiedInvoice.erp_company_id.in_(company_ids))
        available = set((await db.execute(stock.union(invoices))).all())
        if any((int(company), name) not in available
               for company, names in payload.company_warehouses.items() for name in names):
            raise HTTPException(422, "Algún almacén no pertenece a la razón social indicada.")
        fields["allowed_warehouses"] = []
    return fields


@router.get("")
async def list_team(owner: User = Depends(require_owner), db: AsyncSession = Depends(get_db)):
    rows = await db.scalars(select(User).where(User.tenant_id == owner.tenant_id).order_by(User.email))
    return [member_data(user) for user in rows]


@router.post("", status_code=201)
async def create_member(payload: MemberCreate, owner: User = Depends(require_owner), db: AsyncSession = Depends(get_db)):
    tenant = await db.get(Tenant, owner.tenant_id, with_for_update=True, populate_existing=True)
    count = await db.scalar(select(func.count()).select_from(User).where(User.tenant_id == owner.tenant_id))
    limit = tenant_plan(tenant).user_limit
    if limit is not None and count >= limit:
        raise HTTPException(409, "La empresa alcanzó el límite de usuarios del plan.")
    user = User(tenant_id=owner.tenant_id, email=payload.email, **await member_config(payload, tenant, db),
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
    tenant = await db.get(Tenant, owner.tenant_id, with_for_update=True, populate_existing=True)
    user = await db.scalar(select(User).where(User.id == member_id, User.tenant_id == owner.tenant_id,
                                             User.role.in_([Role.AREA_MANAGER, Role.SALES_REP])))
    if user is None:
        raise HTTPException(404, "Usuario no encontrado.")
    for key, value in (await member_config(payload, tenant, db, existing=user)).items():
        setattr(user, key, value)
    await db.commit()
    return member_data(user)
