"""TEST_SYNC_LOCAL=1 enables the isolated PostgreSQL checks."""
import os
import unittest
from datetime import UTC, datetime, timedelta
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.schema import CreateSchema

from app.api.superadmin import run_connector, sync_now
from app.core.config import settings
from app.core.plans import plan_catalog
from app.models import ERPConnection, ERPType, SyncLog, Tenant
from app.models.base import Base
from app.services.sync_scheduler import CARACAS, due_tenants, is_due


def at(hour, minute=0):
    return datetime(2026, 12, 16, hour, minute, tzinfo=CARACAS).astimezone(UTC)


def due(last, now, plan="estratega", product="connected"):
    return is_due(plan, last, now, product_type=product)


class Schedule(unittest.TestCase):
    def test_full_day(self):
        last = at(0) - timedelta(days=1)
        starts = []
        for minute in range(1440):
            now = at(0) + timedelta(minutes=minute, seconds=37)
            if due(last, now):
                starts.append(minute)
                last = now + timedelta(seconds=40)
        self.assertEqual(starts, [180, *range(420, 1141, 30)])

    def test_slots(self):
        self.assertFalse(due(None, at(7)))
        self.assertFalse(due(at(0), at(2, 59)))
        self.assertTrue(due(at(0), at(3, 29)))
        self.assertFalse(due(at(3), at(3, 29)))
        self.assertFalse(due(at(0), at(3, 30)))
        self.assertFalse(due(at(0), at(6, 59)))
        self.assertTrue(due(at(7, 1), at(7, 30)))
        self.assertFalse(due(at(7, 30), at(7, 59)))
        self.assertTrue(due(at(18, 30), at(19, 4)))
        self.assertFalse(due(at(18, 30), at(19, 5)))
        self.assertFalse(due(at(0), at(23, 59)))
        self.assertTrue(due(at(19), at(3) + timedelta(days=1)))

    def test_intervals_outside_business_hours(self):
        for plan, product, minutes in [("pulso", "connected", 1440), ("brujula", "connected", 240),
                                       ("estratega", "erp", 30)]:
            last = at(22) - timedelta(minutes=minutes)
            self.assertTrue(due(last, at(22), plan, product))
            self.assertFalse(due(last + timedelta(seconds=1), at(22), plan, product))

    def test_catalog(self):
        for product in ("erp", "connected"):
            for plan in plan_catalog(product)["plans"]:
                expected = (7, 19, 3) if product == "connected" and plan["id"] == "estratega" else None
                self.assertEqual(plan["sync_hours"], expected)


@unittest.skipUnless(os.getenv("TEST_SYNC_LOCAL") == "1", "Local PostgreSQL only")
class SchedulerDatabase(unittest.IsolatedAsyncioTestCase):
    async def test_selection_and_locked_recheck(self):
        url = make_url(settings().database_url)
        self.assertIn(url.host, ("localhost", "127.0.0.1", "::1"))
        self.assertFalse(url.query)
        engine = create_async_engine(url)
        self.addAsyncCleanup(engine.dispose)
        async with engine.connect() as conn:
            # All DDL and rows roll back with the outer transaction.
            schema = "scheduler_test_" + uuid4().hex
            await conn.execute(CreateSchema(schema))
            await conn.execute(text(f"SET LOCAL search_path TO {schema}"))
            await conn.run_sync(Base.metadata.create_all, tables=[
                Tenant.__table__, ERPConnection.__table__, SyncLog.__table__])
            async with AsyncSession(bind=conn, expire_on_commit=False) as db:
                connections = []

                def add(active=True, synced=at(1), erp=ERPType.ODOO_17, scope=True):
                    tenant = Tenant(id=uuid4(), company_name="Test", product_type="connected",
                                    plan_tier="estratega", is_active=active,
                                    erp_companies=[{"id": 1}] if scope else [])
                    connection = ERPConnection(id=uuid4(), tenant_id=tenant.id, erp_type=erp,
                                               last_sync_at=synced, encrypted_api_key="-",
                                               username="-", url="-", db_name="-")
                    db.add(tenant)
                    connections.append(connection)
                    return connection

                ready = add()
                add(active=False)
                add(synced=None)
                add(erp=ERPType.EXCEL)
                add(scope=False)
                await db.flush()
                db.add_all(connections)
                await db.flush()
                self.assertEqual(await due_tenants(db, at(7)), [ready.tenant_id])
                db.add(SyncLog(connection_id=ready.id, occurred_at=at(7), action="sync",
                               succeeded=False, message="Simulated failure"))
                await db.flush()
                self.assertEqual(await due_tenants(db, at(7, 20)), [])
                self.assertEqual(await due_tenants(db, at(7, 30)), [ready.tenant_id])
                with (patch("app.api.superadmin.sync_time", return_value=at(7, 20)),
                      patch("app.api.superadmin.connector_adapter") as adapter):
                    await run_connector(ready.tenant_id, db, sync=True, automatic=True)
                    adapter.assert_not_called()
                # Stop at the adapter boundary so the manual check never contacts Odoo.
                with (patch("app.api.superadmin.sync_time", return_value=at(22)),
                      patch("app.api.superadmin.connector_adapter", side_effect=RuntimeError("manual")) as adapter):
                    await run_connector(ready.tenant_id, db, sync=True, automatic=True)
                    adapter.assert_not_called()
                    with self.assertRaisesRegex(RuntimeError, "manual"):
                        await sync_now(ready.tenant_id, db)
                    adapter.assert_called_once()
