"""One shared monthly allowance, with a daily limit per user."""
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.access import business_today, modules_for
from app.models.accounts import AgentQuery, Role, Tenant, User


async def agent_usage(db: AsyncSession, tenant: Tenant, user: User):
    today = business_today()
    enabled = await db.scalar(select(func.count(User.id)).where(
        User.tenant_id == tenant.id,
        or_(User.role == Role.OWNER_ADMIN,
            (User.role == Role.AREA_MANAGER) & User.allowed_modules.contains(["agente"])),
    ))
    monthly, daily = (await db.execute(select(
        func.count(), func.count().filter(AgentQuery.user_id == user.id, AgentQuery.business_day == today)
    ).where(
        AgentQuery.tenant_id == tenant.id,
        AgentQuery.business_day.between(today.replace(day=1), today),
        or_(AgentQuery.reserved_until.is_(None), AgentQuery.reserved_until > func.now()),
    ))).one()
    limit = 100 if tenant.plan_tier == "brujula" else 200 * enabled + 1000 * tenant.ai_packages
    return dict(monthly_used=monthly, monthly_limit=limit, daily_used=daily,
                daily_limit=100, enabled_users=enabled, packages=tenant.ai_packages, day=today)


@asynccontextmanager
async def count_query(db: AsyncSession, user: User):
    # Serialize only admission, never the provider request.
    tenant = await db.get(Tenant, user.tenant_id, with_for_update=True, populate_existing=True)
    current = await db.get(User, user.id, populate_existing=True)
    if (not tenant or not tenant.is_active or not current or current.tenant_id != tenant.id
            or "agente" not in modules_for(current, tenant)):
        raise HTTPException(403, "Sin acceso al agente.")
    usage = await agent_usage(db, tenant, current)
    if usage["monthly_used"] >= usage["monthly_limit"]:
        raise HTTPException(429, "La empresa agotó sus consultas de IA del mes. El cupo se renueva el día 1.")
    if usage["daily_used"] >= usage["daily_limit"]:
        raise HTTPException(429, "Alcanzaste las 100 consultas de hoy. Puedes volver mañana.")
    # Expire abandoned requests after a crash.
    query = AgentQuery(tenant_id=tenant.id, user_id=current.id, business_day=usage["day"],
                       reserved_until=datetime.now(UTC) + timedelta(minutes=15))
    db.add(query)
    await db.commit()
    try:
        yield
    except BaseException:
        await db.rollback()
        await db.delete(query)
        await db.commit()
        raise
    query.reserved_until = None
    await db.commit()
