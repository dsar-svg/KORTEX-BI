from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.access import require_owner
from app.core.db import get_db
from app.services.agent_usage import agent_usage
from app.core.plans import plan_catalog, subscription_options, tenant_plan
from app.models import Tenant, User

router = APIRouter(prefix="/billing", tags=["suscripción"])


@router.get("/subscription")
async def subscription(owner: User = Depends(require_owner), db: AsyncSession = Depends(get_db)):
    tenant = await db.get(Tenant, owner.tenant_id)
    active = tenant_plan(tenant)
    catalog = plan_catalog(tenant.product_type, tenant.paid_seats if tenant.plan_tier == "estratega" else 8)
    for item in catalog["plans"]:
        if item["id"] == active.id:
            item.update(user_limit=active.user_limit, warehouse_limit=active.warehouse_limit,
                        legal_entity_limit=active.legal_entity_limit)
    options = subscription_options(tenant)
    return {"ai_usage": await agent_usage(db, tenant, owner) if "agente" in active.modules else None,
            "active_plan": tenant.plan_tier, "addons": options,
            "monthly_total_usd": active.monthly_usd + sum(item["monthly_usd"] for item in options), **catalog}
