"""Run with TEST_AI_LOCAL=1 against local PostgreSQL. Each case owns a temporary schema."""
import asyncio
import os
import unittest
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import httpx
import openai
from fastapi import HTTPException
from pydantic import SecretStr
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.schema import CreateSchema, DropSchema

from app.ai_agent import analyst
from app.api.billing import subscription
from app.api.superadmin import configure_options
from app.schemas.accounts import TenantUpdate
from app.core.access import business_today, modules_for
from app.core.config import settings
from app.models.accounts import AgentQuery, Role, Tenant, User
from app.models.base import Base
from app.services.agent_usage import agent_usage, count_query


def member(tenant, role=Role.OWNER_ADMIN, modules=None):
    return User(id=uuid4(), tenant_id=tenant.id, role=role, allowed_modules=modules or [],
                email=f"{uuid4()}@example.test", hashed_password="-", full_name="Test")


class Permissions(unittest.TestCase):
    def test_downgrade_removes_packages(self):
        tenant = Tenant(plan_tier="brujula", ai_packages=3)
        configure_options(tenant, TenantUpdate(plan_tier="brujula", is_active=True))
        self.assertEqual(tenant.ai_packages, 0)
        with self.assertRaises(HTTPException) as error:
            configure_options(tenant, TenantUpdate(plan_tier="brujula", ai_packages=1, is_active=True))
        self.assertEqual(error.exception.status_code, 422)

    def test_modules(self):
        for product in ("erp", "connected"):
            tenant = Tenant(id=uuid4(), plan_tier="pulso", product_type=product, paid_seats=8,
                            extra_users=0, extra_entities=0)
            self.assertNotIn("agente", modules_for(member(tenant), tenant))
            for tier in ("brujula", "estratega"):
                tenant.plan_tier = tier
                self.assertIn("agente", modules_for(member(tenant), tenant))
                self.assertNotIn("agente", modules_for(member(tenant, Role.SALES_REP, ["agente"]), tenant))
                self.assertNotIn("agente", modules_for(member(tenant, Role.AREA_MANAGER), tenant))


@unittest.skipUnless(os.getenv("TEST_AI_LOCAL") == "1", "Local PostgreSQL only")
class AgentUsage(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        url = make_url(settings().database_url)
        self.assertIn(url.host, ("localhost", "127.0.0.1", "::1"))
        self.assertFalse(url.query)
        schema = "ai_test_" + uuid4().hex
        engine = create_async_engine(url, connect_args={"server_settings": {"search_path": schema}})
        self.addAsyncCleanup(engine.dispose)
        async with engine.begin() as conn:
            await conn.execute(CreateSchema(schema))
            await conn.run_sync(Base.metadata.create_all, tables=[
                Tenant.__table__, User.__table__, AgentQuery.__table__])

        async def cleanup():
            async with engine.begin() as conn:
                await conn.execute(DropSchema(schema, cascade=True))
        self.addAsyncCleanup(cleanup)
        self.session = async_sessionmaker(engine, expire_on_commit=False)
        self.db = self.session()
        self.addAsyncCleanup(self.db.close)
        self.tenant = Tenant(id=uuid4(), company_name="Test", plan_tier="brujula")
        self.user = member(self.tenant)
        self.db.add_all([self.tenant, self.user])
        await self.db.commit()

    def query(self, **kwargs):
        return AgentQuery(tenant_id=self.tenant.id, user_id=self.user.id,
                          business_day=kwargs.pop("day", business_today()), **kwargs)

    async def test_tenant_isolation_and_user_removal(self):
        second = Tenant(id=uuid4(), company_name="Other", plan_tier="estratega")
        owner = member(second)
        manager = member(self.tenant, Role.AREA_MANAGER, ["agente"])
        self.db.add_all([second, owner, manager])
        await self.db.commit()
        async with count_query(self.db, manager):
            pass
        await self.db.delete(manager)
        await self.db.commit()
        own = await agent_usage(self.db, self.tenant, self.user)
        other = await agent_usage(self.db, second, owner)
        self.assertEqual((own["monthly_used"], own["daily_used"], own["monthly_limit"]), (1, 0, 100))
        self.assertEqual((other["monthly_used"], other["monthly_limit"]), (0, 200))

    async def test_tool_rounds_count_once(self):
        first, last, tool = MagicMock(), MagicMock(), MagicMock()
        tool.function.name = "run_business_sql"
        tool.function.arguments = '{"sql_query":"SELECT 1"}'
        first.choices[0].message.tool_calls = [tool]
        last.choices[0].message.tool_calls = []
        last.choices[0].message.content = '{"markdown":"Una venta"}'
        with (patch.object(analyst, "settings") as config,
              patch.object(analyst.openai, "AsyncOpenAI") as client,
              patch.object(analyst, "resolve_source", new=AsyncMock(return_value=False)),
              patch.object(analyst, "execute_safe_readonly_sql", return_value=[{"count": 1}]) as sql):
            config.return_value.openai_api_key = SecretStr("mock")
            client.return_value.__aenter__.return_value.chat.completions.create = AsyncMock(side_effect=[first, last])
            result = await analyst.chat(analyst.ChatRequest(message="Ventas"), self.user, self.db)
            self.assertEqual(result.markdown, "Una venta")
            self.assertEqual(sql.await_args.args[1], str(self.tenant.id))
            self.assertEqual((await agent_usage(self.db, self.tenant, self.user))["monthly_used"], 1)

    async def test_last_slot(self):
        self.db.add_all([self.query() for _ in range(99)])
        self.db.add(self.query(day=business_today().replace(day=1) - timedelta(days=1)))
        self.db.add(self.query(reserved_until=datetime.now(UTC) - timedelta(minutes=1)))
        await self.db.commit()

        async def ask():
            async with self.session() as db:
                try:
                    async with count_query(db, self.user):
                        await asyncio.sleep(0.1)
                        return 200
                except HTTPException as exc:
                    return exc.status_code
        self.assertEqual(sorted(await asyncio.gather(ask(), ask())), [200, 429])
        self.assertEqual((await agent_usage(self.db, self.tenant, self.user))["monthly_used"], 100)

    async def test_pool_and_daily_limit(self):
        self.tenant.plan_tier = "estratega"
        self.tenant.ai_packages = 2
        other = member(self.tenant, Role.AREA_MANAGER, ["agente"])
        self.db.add_all([other, member(self.tenant, Role.AREA_MANAGER)])
        self.db.add_all([self.query() for _ in range(100)])
        await self.db.commit()
        result = await subscription(self.user, self.db)
        self.assertEqual(result["ai_usage"]["monthly_limit"], 2400)
        self.assertIn(dict(id="ai_packages", quantity=2, monthly_usd=40), result["addons"])
        async with count_query(self.db, other):
            pass
        with self.assertRaises(HTTPException) as error:
            async with count_query(self.db, self.user):
                self.fail("Daily limit bypassed")
        self.assertEqual(error.exception.status_code, 429)
        self.assertIn("hoy", error.exception.detail)

    async def test_provider_failure_and_retry(self):
        request = analyst.ChatRequest(message="Ventas")
        response = httpx.Response(429, request=httpx.Request("POST", "https://example.test"))
        with (patch.object(analyst, "settings") as config, patch.object(analyst.openai, "AsyncOpenAI") as client,
              patch.object(analyst, "resolve_source", new=AsyncMock(return_value=False))):
            config.return_value.openai_api_key = SecretStr("mock")
            create = AsyncMock(side_effect=openai.RateLimitError("busy", response=response, body=None))
            client.return_value.__aenter__.return_value.chat.completions.create = create
            with self.assertRaises(HTTPException) as error:
                await analyst.chat(request, self.user, self.db)
            self.assertEqual(error.exception.status_code, 429)
            self.assertIn("minuto", error.exception.detail)
            self.assertEqual((await agent_usage(self.db, self.tenant, self.user))["monthly_used"], 0)
            create.side_effect = None
            create.return_value = MagicMock()
            create.return_value.choices[0].message.tool_calls = []
            self.assertEqual(await analyst.chat(request, self.user, self.db), analyst.NO_DATA)
            self.assertEqual((await agent_usage(self.db, self.tenant, self.user))["monthly_used"], 1)
