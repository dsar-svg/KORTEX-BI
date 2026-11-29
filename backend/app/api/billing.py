from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.access import require_owner
from app.core.db import get_db
from app.core.plans import plan_catalog
from app.models import Tenant, User

router = APIRouter(prefix="/billing", tags=["suscripción"])


@router.get("/subscription")
async def subscription(owner: User = Depends(require_owner), db: AsyncSession = Depends(get_db)):
    tenant = await db.get(Tenant, owner.tenant_id)
    return {"active_plan": tenant.plan_tier, **plan_catalog()}
