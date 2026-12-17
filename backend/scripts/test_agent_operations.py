"""Agent and automated summaries on native Operación + history data.

Requiere TEST_HISTORY_LOCAL=1 y TEST_AI_LOCAL=1 sobre PostgreSQL local; usa esquemas desechables.
"""
import os
import unittest
from contextlib import asynccontextmanager
from datetime import timedelta
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.schema import DropSchema

from app.ai_agent import analyst, tools
from app.api import n8n_hooks
from app.models import NotificationDelivery, NotificationState, PlanTier, Product, Role
from app.services import notification_service
from app.services.kpi_service import Analytics
from scripts import test_history as history
from scripts.test_operation_reports import Reports

CUT = history.CUT
READY = os.getenv("TEST_HISTORY_LOCAL") == "1" and os.getenv("TEST_AI_LOCAL") == "1"


@unittest.skipUnless(READY, "Local PostgreSQL only (TEST_HISTORY_LOCAL=1 and TEST_AI_LOCAL=1)")
class AgentOperations(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        url = history.make_url(history.settings().database_url)
        self.assertIn(url.host, ("localhost", "127.0.0.1", "::1"))
        self.assertFalse(url.query)
        engine = history.create_async_engine(url)
        self.addAsyncCleanup(engine.dispose)
        self.schema = "ai_ops_" + uuid4().hex
        async def drop_schema():
            async with engine.begin() as cleanup_conn:
                await cleanup_conn.execute(DropSchema(self.schema, cascade=True))
        self.addAsyncCleanup(drop_schema)
        conn = await engine.connect()
        self.addAsyncCleanup(conn.close)
        await conn.execute(history.CreateSchema(self.schema))
        await conn.execute(history.text(f"SET LOCAL search_path TO {self.schema}"))
        await conn.run_sync(history.Base.metadata.create_all)
        await conn.commit()
        await conn.execute(history.text(f"SET search_path TO {self.schema}, pg_catalog"))
        from sqlalchemy.pool import NullPool

        self._ro_engine = history.create_async_engine(url, poolclass=NullPool)
        self.addAsyncCleanup(self._ro_engine.dispose)
        self.db = AsyncSession(bind=conn, expire_on_commit=False)
        self.addAsyncCleanup(self.db.close)
        self.tenant = history.Tenant(id=uuid4(), company_name="Test", plan_tier="estratega")
        self.db.add(self.tenant)
        await self.db.flush()
        self.user = history.User(tenant_id=self.tenant.id, email=f"{uuid4()}@example.test", full_name="A",
                                 hashed_password="-", role=Role.OWNER_ADMIN, can_view_margins=True)
        self.db.add_all([self.user, history.FinancingProvider(tenant_id=self.tenant.id, name="Cashea")])
        await self.db.flush()
        self.ctx = (self.user, self.tenant, self.db)

    async def upload(self, kind, file, token=None):
        request = AsyncMock()
        request.body.return_value = file
        with patch("app.api.migration.business_today", return_value=CUT):
            return await history.history_upload(kind, request, "Treinta", CUT, token, self.ctx)

    async def load(self, kind, file):
        preview = await self.upload(kind, file)
        self.assertEqual(preview["errors"], [])
        return await self.upload(kind, file, preview["token"])

    async def seed(self):
        await Reports.seed(self)

    async def agent_sql(self, query, user=None, **kwargs):
        await self.db.flush()
        await (await self.db.connection()).commit()
        target = user or self.user
        session = self.db

        @asynccontextmanager
        async def fake_session():
            yield session

        with (patch.object(tools, "Session", fake_session),
              patch.object(tools, "engine", self._ro_engine)):
            return await tools.execute_safe_readonly_sql(
                query, str(self.tenant.id), target, _schema=self.schema, **kwargs)

    async def test_agent_matches_reports_and_masks(self):
        await self.seed()
        report = await Analytics.for_report(self.db, self.user, self.tenant, CUT.replace(day=1), CUT, None, None, None, "ventas")
        expected = await report.sales()
        rows = await self.agent_sql(
            "SELECT i.origin, SUM(l.subtotal) AS sales, SUM(l.line_margin) AS profit FROM unified_invoice_lines l "
            "JOIN unified_invoices i ON i.id = l.invoice_id GROUP BY i.origin ORDER BY sales DESC")
        by_origin = {r["origin"]: r for r in rows}
        self.assertEqual(sum(r["sales"] for r in rows), expected["metrics"]["sales"])
        self.assertEqual(sum(r["profit"] for r in rows), expected["metrics"]["profit"])
        self.assertEqual(by_origin["KÓRTEX ERP"]["sales"], Decimal(45))
        self.assertEqual(by_origin["Histórico · treinta"]["sales"], Decimal(100))

        from app.models import SalesDocumentLine

        sale_doc = await self.db.scalar(history.select(history.SalesDocument))
        self.db.add(SalesDocumentLine(document_id=sale_doc.id, position=2, product_id=(await self.db.scalar(history.select(Product))).id,
                                      description="Segunda línea", quantity=1, unit_price=5, unit_cost=2, discount_pct=0, tax_rate=0))
        ticket = await self.agent_sql(
            "SELECT SUM(total_amount) / NULLIF(COUNT(*) FILTER (WHERE external_id = 'sale'), 0) AS avg_ticket FROM unified_invoices")
        expected = await report.sales()
        self.assertEqual(ticket[0]["avg_ticket"], expected["metrics"]["average_ticket"])
        receivables = await self.agent_sql("SELECT SUM(amount_due) AS due FROM unified_receivables")
        finance = await (await Analytics.for_report(
            self.db, self.user, self.tenant, CUT.replace(day=1), CUT, None, None, None, "finanzas")).finance()
        self.assertEqual(receivables[0]["due"], finance["metrics"]["receivable"])

        manager = self.user
        manager.role = Role.AREA_MANAGER
        manager.allowed_modules = ["ventas", "agente"]
        manager.allowed_warehouses = ["Principal"]
        manager.can_view_margins = False
        await self.db.flush()
        masked = await self.agent_sql(
            "SELECT SUM(l.subtotal) AS sales, SUM(l.line_margin) AS profit, MAX(p.cost_price) AS cost "
            "FROM unified_invoice_lines l JOIN unified_products p ON p.sku = l.product_id", user=manager)
        self.assertEqual(masked[0]["sales"], Decimal(100))
        self.assertIsNone(masked[0]["profit"])
        self.assertIsNone(masked[0]["cost"])
        blocked = await self.agent_sql("SELECT COUNT(*) AS n FROM unified_receivables", user=manager)
        self.assertEqual(blocked[0]["n"], 0)

    async def test_native_digests_and_alerts(self):
        await self.seed()
        self.tenant.plan_tier = PlanTier.ESTRATEGA
        self.tenant.base_currency = "VES"
        self.user.email_digest_frequency = "weekly"
        self.user.email_alerts_enabled = True
        await self.db.flush()

        response = MagicMock()
        monday = CUT + timedelta(days=5)
        with (patch.object(n8n_hooks, "business_today", return_value=monday),
              patch.object(n8n_hooks, "executive_analysis", new=AsyncMock(return_value="Resumen")) as ai):
            digests = await n8n_hooks.pending_digests(response, "weekly", self.db)
        self.assertEqual(len(digests), 1)
        digest = digests[0]
        self.assertEqual(digest["currency"], "USD")
        self.assertEqual(digest["kpis"]["net_sales"], 45.0)
        ai.assert_awaited_once()

        @asynccontextmanager
        async def begin_session():
            yield self.db

        deliveries = []
        with (patch.object(notification_service, "settings") as cfg,
              patch.object(notification_service, "business_today", return_value=CUT),
              patch.object(notification_service, "Session") as session_cls):
            session_cls.begin = begin_session
            cfg.return_value.n8n_webhook_alerts_url = "https://n8n.example.test/hook"
            await notification_service.queue_sync_alerts(self.db, self.tenant, None, daily=True)
            state = await self.db.get(NotificationState, self.tenant.id)
            self.assertIsNotNone(state)
            self.assertEqual(state.active_keys["companies"], [0])
            from sqlalchemy import select

            deliveries = list(await self.db.scalars(select(NotificationDelivery).where(
                NotificationDelivery.tenant_id == self.tenant.id)))
            self.assertTrue(all(item.summary["currency"] == "USD" for item in deliveries))
            sent = []
            async def capture(tenant, kind, payload):
                sent.append((kind, payload))
            with patch.object(notification_service, "emit_n8n_alert", side_effect=capture):
                for _ in range(len(deliveries)):
                    await notification_service.send_one_alert()
            margin_payloads = [p for k, p in sent if k == "margin_drop"]
            self.assertTrue(all(self.user.email in p["recipient_emails"] for p in margin_payloads))

    async def test_daily_sweep_is_idempotent(self):
        await self.seed()
        sale = await self.db.scalar(history.select(history.SalesDocument))
        sale.due_date = CUT - timedelta(days=45)
        self.tenant.plan_tier = PlanTier.BRUJULA
        self.user.email_alerts_enabled = True
        await self.db.flush()
        tenant_id = self.tenant.id
        from sqlalchemy import func, select

        @asynccontextmanager
        async def begin_session():
            yield self.db

        @asynccontextmanager
        async def read_session():
            yield self.db

        with (patch.object(notification_service, "settings") as cfg,
              patch.object(notification_service, "business_today", return_value=CUT),
              patch.object(notification_service, "Session") as session_cls):
            session_cls.side_effect = read_session
            session_cls.begin = begin_session
            cfg.return_value.n8n_webhook_alerts_url = "https://n8n.example.test/hook"
            await notification_service.queue_daily_native_alerts(CUT)
            count = await self.db.scalar(select(func.count()).select_from(NotificationDelivery))
            self.assertGreater(count, 0)
            await notification_service.queue_daily_native_alerts(CUT)
            self.assertEqual(await self.db.scalar(select(func.count()).select_from(NotificationDelivery)), count)
        self.assertEqual(tenant_id, self.tenant.id)

    async def test_rejects_foreign_source_and_injection(self):
        await self.seed()
        self.tenant.product_type = "connected"
        await self.db.flush()
        with self.assertRaises(ValueError):
            await self.agent_sql("SELECT COUNT(*) FROM unified_invoices", source="operations")
        with self.assertRaises(ValueError):
            await self.agent_sql("SELECT * FROM sales_documents")

    async def test_chat_response_accepts_answer_alias(self):
        parsed = analyst.ChatResponse.model_validate_json(
            '{"answer": "**Total $399.58**", "explanation": "Detalle", "recommendations": "Revisar"}')
        self.assertEqual(parsed.markdown, "**Total $399.58**\n\nDetalle\n\nRevisar")
        for bad in ('{"otra": 1}', '{"answer": "   "}', '{"markdown": ""}',
                    '{"markdown": "ok", "table_data": {"title": "T", "columns": ["A", "B"], "rows": [["1"]]}}'):
            with self.assertRaises(ValueError):
                analyst.ChatResponse.model_validate_json(bad)

    async def test_allows_single_trailing_semicolon(self):
        await self.seed()
        rows = await self.agent_sql("SELECT COUNT(*) AS n FROM unified_invoices;   ", source="operations")
        self.assertEqual(len(rows), 1)
        base = "SELECT COUNT(*) FROM unified_invoices"
        for bad in (f"{base}; SELECT 1", f"{base};;", f"{base}; -- comentario"):
            with self.assertRaises(ValueError):
                await self.agent_sql(bad, source="operations")
