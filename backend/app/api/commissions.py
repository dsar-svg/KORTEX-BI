"""Tabulador y cálculo de comisiones por vendedor."""
from collections import defaultdict
from datetime import date
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, select, text
from sqlalchemy.exc import IntegrityError

from app.api.operations import module_access, owned
from app.models import CommissionPlan, CommissionRule
from app.services import commissions as service
from app.services.documents import lock_tenant

router = APIRouter(prefix="/comisiones", tags=["comisiones"])
access = module_access("facturacion")


async def sensitive(context=Depends(access)):
    user, tenant, db = context
    if tenant.plan_tier == "pulso":
        raise HTTPException(403, "Comisiones está disponible desde Brújula.")
    if not user.can_view_margins:
        raise HTTPException(403, "Las comisiones muestran costos y utilidad: requieren permiso de márgenes.")
    return user, tenant, db


class RuleIn(BaseModel):
    min_margin_pct: Decimal = Field(ge=-999, le=100, max_digits=9, decimal_places=3)
    commission_pct: Decimal = Field(ge=0, le=100, max_digits=9, decimal_places=3)


class PlanIn(BaseModel):
    salesperson: str = Field(min_length=1, max_length=120)
    valid_from: date
    rules: list[RuleIn] = Field(min_length=1, max_length=30)


def values(payload: PlanIn) -> tuple[str, str, list[RuleIn]]:
    name = service.clean_seller(payload.salesperson)
    if not name:
        raise HTTPException(422, "Indica el nombre del vendedor.")
    rules = sorted(payload.rules, key=lambda item: item.min_margin_pct)
    if len({item.min_margin_pct for item in rules}) != len(rules):
        raise HTTPException(422, "Dos tramos no pueden empezar en el mismo margen.")
    return name, service.seller_key(name), rules


def plan_data(plan: CommissionPlan, rules: list[CommissionRule]) -> dict:
    return {"id": plan.id, "salesperson": plan.salesperson, "valid_from": plan.valid_from,
            "rules": [{"id": rule.id, "min_margin_pct": rule.min_margin_pct, "commission_pct": rule.commission_pct}
                      for rule in sorted(rules, key=lambda item: item.min_margin_pct)]}


async def all_plans(db, tenant_id: UUID) -> list[dict]:
    rows = list(await db.execute(select(CommissionPlan, CommissionRule)
                                 .outerjoin(CommissionRule, CommissionRule.plan_id == CommissionPlan.id)
                                 .where(CommissionPlan.tenant_id == tenant_id)
                                 .order_by(CommissionPlan.salesperson_key, CommissionPlan.valid_from.desc(), CommissionRule.min_margin_pct)))
    grouped = defaultdict(list)
    plans = {}
    for plan, rule in rows:
        plans[plan.id] = plan
        if rule is not None:
            grouped[plan.id].append(rule)
    return [plan_data(plan, grouped[plan.id]) for plan in plans.values()]


@router.get("/planes")
async def list_plans(context=Depends(sensitive)):
    _, tenant, db = context
    return await all_plans(db, tenant.id)


@router.post("/planes", status_code=201)
async def create_plan(payload: PlanIn, context=Depends(sensitive)):
    _, tenant, db = context
    name, key, rules = values(payload)
    await lock_tenant(db, tenant.id)
    plan = CommissionPlan(tenant_id=tenant.id, salesperson=name, salesperson_key=key, valid_from=payload.valid_from)
    try:
        db.add(plan)
        await db.flush()
        db.add_all(CommissionRule(plan_id=plan.id, min_margin_pct=rule.min_margin_pct, commission_pct=rule.commission_pct)
                   for rule in rules)
        await db.flush()
        await service.freeze_seller(db, tenant.id, name)
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, f"{name} ya tiene un tabulador con esa fecha de vigencia.") from None
    return plan_data(plan, list(await db.scalars(select(CommissionRule).where(CommissionRule.plan_id == plan.id))))


@router.put("/planes/{plan_id}")
async def update_plan(plan_id: UUID, payload: PlanIn, context=Depends(sensitive)):
    _, tenant, db = context
    await lock_tenant(db, tenant.id)
    plan = await owned(db, CommissionPlan, plan_id, tenant, "Tabulador")
    if await service.plan_in_use(db, plan):
        raise HTTPException(409, "Este tabulador ya tiene ventas calculadas. Crea una nueva vigencia para cambiar sus porcentajes.")
    name, key, rules = values(payload)
    plan.salesperson, plan.salesperson_key, plan.valid_from = name, key, payload.valid_from
    try:
        await db.execute(delete(CommissionRule).where(CommissionRule.plan_id == plan.id))
        await db.flush()
        new_rules = [CommissionRule(plan_id=plan.id, min_margin_pct=rule.min_margin_pct, commission_pct=rule.commission_pct)
                     for rule in rules]
        db.add_all(new_rules)
        await db.flush()
        await service.freeze_seller(db, tenant.id, name)
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, f"{name} ya tiene un tabulador con esa fecha de vigencia.") from None
    return plan_data(plan, new_rules)


@router.get("/calculo")
async def calculation(start: date, end: date, salesperson: str | None = None, context=Depends(sensitive)):
    _, tenant, db = context
    if end < start:
        raise HTTPException(422, "La fecha final no puede ser anterior a la inicial.")
    tenant_id = tenant.id
    await db.rollback()  # la autorización ya terminó; el reporte completo usa una sola instantánea
    await db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"))
    return await service.calculate(db, tenant_id, start, end, service.clean_seller(salesperson) or None)
