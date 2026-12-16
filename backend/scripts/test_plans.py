"""Run from backend with python -m unittest scripts.test_plans. No database required."""

from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock

from fastapi import HTTPException
from pydantic import ValidationError

from app.api.team import member_config
from app.core.plans import commercial_plan, subscription_options, tenant_plan
from app.models import PlanTier, Role, Tenant, User
from app.schemas.accounts import MemberConfig, MemberCreate


class CommercialPlans(IsolatedAsyncioTestCase):
    def setUp(self):
        self.tenant = Tenant(plan_tier=PlanTier.PULSO, product_type="erp", paid_seats=8,
                             extra_users=0, extra_entities=0, erp_companies=[],
                             has_dual_sales_channels=False, financing_enabled=False)

    def test_estratega(self):
        for seats, monthly, setup in [(8, 440, 1250), (10, 550, 1250), (15, 825, 1500)]:
            plan = commercial_plan(PlanTier.ESTRATEGA, "erp", seats)
            self.assertEqual((plan.monthly_usd, plan.annual_usd, plan.setup_usd, plan.user_limit),
                             (monthly, monthly * 10, setup, seats))
            connected = commercial_plan(PlanTier.ESTRATEGA, "connected", seats)
            self.assertEqual((connected.monthly_usd, connected.setup_usd), (249, 350))
            self.assertFalse(connected.modules & {"almacen", "facturacion"})

    def test_pulso_options(self):
        tenant = self.tenant
        self.assertEqual(tenant_plan(tenant).warehouse_limit, 1)
        self.assertFalse(tenant.permits_financing)
        tenant.extra_users, tenant.extra_entities = 2, 1
        tenant.has_dual_sales_channels = tenant.financing_enabled = True
        plan = tenant_plan(tenant)
        self.assertEqual((plan.user_limit, plan.legal_entity_limit, plan.warehouse_limit), (5, 2, 2))
        for legacy, total in [(False, 221), (True, 191)]:
            tenant.legacy_channels = legacy
            self.assertEqual(plan.monthly_usd + sum(item["monthly_usd"] for item in subscription_options(tenant)), total)

    async def test_new_roles(self):
        db = AsyncMock()
        data = dict(email="test@example.invalid", password="password", full_name="Tester")
        admin = MemberCreate(**data, role=Role.OWNER_ADMIN)
        fields = await member_config(admin, self.tenant, db)
        self.assertTrue(fields["can_view_margins"])
        self.assertEqual(fields["role"], Role.OWNER_ADMIN)
        for role in (Role.AREA_MANAGER, Role.SALES_REP):
            with self.assertRaises(HTTPException) as rejected:
                await member_config(MemberCreate(**data, role=role), self.tenant, db)
            self.assertEqual(rejected.exception.status_code, 422)
        self.tenant.plan_tier = PlanTier.BRUJULA
        with self.assertRaises(HTTPException):
            await member_config(admin, self.tenant, db)
        await member_config(MemberCreate(**data, role=Role.AREA_MANAGER), self.tenant, db)

    async def test_existing_account_cannot_be_promoted(self):
        user = User(role=Role.SALES_REP)
        with self.assertRaises(ValidationError):
            MemberConfig(full_name="Tester", role=Role.OWNER_ADMIN)
        with self.assertRaises(HTTPException):
            await member_config(MemberConfig(full_name="Tester", role=Role.AREA_MANAGER), self.tenant, AsyncMock(), user)
        rep = MemberConfig(full_name="Tester", role=Role.SALES_REP, erp_salesperson_name="Tester",
                           allowed_modules=["ventas"], can_view_margins=True)
        fields = await member_config(rep, self.tenant, AsyncMock(), user)
        self.assertFalse(fields["can_view_margins"])
