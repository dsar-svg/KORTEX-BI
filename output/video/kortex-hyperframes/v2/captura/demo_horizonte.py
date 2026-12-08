# Solo para la base local del video: crea la demo Grupo Horizonte y habilita su usuario con una clave local.
import asyncio, os
from sqlalchemy import select
from app.core.db import Session
from app.core.security import passwords
from app.models import Tenant, User
from app.models.accounts import DEMO_TENANT_ID
from app.services.demo_service import provision_demo

async def main():
    async with Session() as db:
        await provision_demo(db)
        tenant = await db.get(Tenant, DEMO_TENANT_ID)
        tenant.is_active = True
        user = (await db.execute(select(User).where(User.tenant_id == DEMO_TENANT_ID))).scalars().first()
        user.hashed_password = passwords.hash(os.environ["DEMO_PW"])
        user.must_change_password = False
        await db.commit()
        print(tenant.company_name, tenant.plan_tier, user.email)

asyncio.run(main())
