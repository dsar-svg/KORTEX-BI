"""Run with TEST_HISTORY_LOCAL=1 for isolated PostgreSQL tests, never a live ERP."""
import os
import unittest
from datetime import date
from decimal import Decimal
from io import BytesIO
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from fastapi import HTTPException
from openpyxl import load_workbook
from sqlalchemy import func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.schema import CreateSchema

from app.api.migration import history_upload, reverse_history, import_balances
from app.api.financing import sale_detail
from app.services.finance_planning import operations_plan
from app.services.migration import workbook
from app.core.config import settings
from app.models import (Base, FinancedSale, FinancedInstallment, FinancingProvider, HistoryBatch, HistoryEntry,
                        Role, SalesDocument, StockMove, Tenant, User)
from app.services.deposits import expected_commissions
from app.services.history_excel import EXAMPLES, SHEETS, read, template
from app.services.history_validation import financing, sales

CUT = date(2026, 12, 16)


def sample(kind, modify=None):
    book = load_workbook(BytesIO(template(kind)))
    for title in SHEETS[kind]:
        for row in EXAMPLES[title]:
            book[title].append(row)
    if modify:
        modify(book)
    stream = BytesIO()
    book.save(stream)
    return stream.getvalue()


class Validation(unittest.TestCase):
    def test_template(self):
        for kind in SHEETS:
            self.assertTrue(read(kind, template(kind))[1])
            self.assertFalse(read(kind, sample(kind))[1])
        with self.assertRaises(ValueError):
            read("historicas", b"bad")

    def test_row_errors(self):
        def change(book):
            book["Ventas"]["K2"] = "=1+2"
            book["Ventas"].append(["V2"])
        errors = read("historicas", sample("historicas", change))[1]
        self.assertIn("fila 2", errors[0])
        self.assertIn("fila 3", errors[1])

    def test_amounts(self):
        data, errors = read("financiadas", sample("financiadas"))
        data["Liquidaciones"][0][1]["Neto"] = "4000"
        data["Condiciones"][0][1]["SaldoUSD"] = "60"
        financing(data, CUT, errors)
        self.assertTrue(any("Liquidaciones · fila 2" in e for e in errors))
        self.assertTrue(any("Condiciones · fila 2" in e for e in errors))

    def test_duplicate_lines_and_date(self):
        data, errors = read("historicas", sample("historicas"))
        data["Ventas"].append((3, data["Ventas"][0][1]))
        sales(data, date(2028, 1, 1), errors)
        self.assertTrue(any("duplicado" in e for e in errors))
        self.assertTrue(any("12 meses" in e for e in errors))


@unittest.skipUnless(os.getenv("TEST_HISTORY_LOCAL") == "1", "Local PostgreSQL only")
class History(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        url = make_url(settings().database_url)
        self.assertIn(url.host, ("localhost", "127.0.0.1", "::1"))
        self.assertFalse(url.query)
        engine = create_async_engine(url)
        self.addAsyncCleanup(engine.dispose)
        conn = await engine.connect()
        self.addAsyncCleanup(conn.close)
        schema = "history_test_" + uuid4().hex
        await conn.execute(CreateSchema(schema))
        await conn.execute(text(f"SET LOCAL search_path TO {schema}"))
        await conn.run_sync(Base.metadata.create_all)
        self.db = AsyncSession(bind=conn, expire_on_commit=False)
        self.addAsyncCleanup(self.db.close)
        self.tenant = Tenant(id=uuid4(), company_name="Test", plan_tier="brujula")
        self.db.add(self.tenant)
        await self.db.flush()
        self.user = User(tenant_id=self.tenant.id, email="a@example.test", full_name="A",
                         hashed_password="-", role=Role.OWNER_ADMIN, can_view_margins=True)
        self.db.add_all([self.user, FinancingProvider(tenant_id=self.tenant.id, name="Cashea")])
        await self.db.flush()
        self.ctx = (self.user, self.tenant, self.db)

    async def upload(self, kind, file, token=None):
        request = AsyncMock()
        request.body.return_value = file
        with patch("app.api.migration.business_today", return_value=CUT):
            return await history_upload(kind, request, "Treinta", CUT, token, self.ctx)

    async def load(self, kind, file):
        preview = await self.upload(kind, file)
        self.assertEqual(preview["errors"], [])
        return await self.upload(kind, file, preview["token"])

    async def test_round_trip(self):
        history, credit = sample("historicas"), sample("financiadas")
        self.assertTrue((await self.upload("financiadas", credit))["errors"])
        first = await self.load("historicas", history)
        second = await self.load("financiadas", credit)
        self.assertEqual(second["summary"]["net"], {"VES": "3800", "USD": "20"})
        self.assertEqual(second["summary"]["deposits"], 1)
        self.assertEqual((await self.load("historicas", history))["summary"]["duplicates"], 1)
        self.assertEqual((await self.load("financiadas", credit))["summary"]["duplicates"], 1)
        for cls, count in [(SalesDocument, 0), (StockMove, 0), (HistoryBatch, 2), (FinancedSale, 1)]:
            self.assertEqual(await self.db.scalar(select(func.count()).select_from(cls)), count)
        items = list(await self.db.scalars(select(FinancedInstallment)))
        self.assertTrue(all(i.account_id is None and i.deposit_id is None for i in items))
        pending, = [i for i in items if not i.paid_date]
        self.assertEqual(pending.amount_usd, Decimal(40))
        sale = await self.db.scalar(select(FinancedSale))
        plan = await operations_plan(self.db, self.tenant.id, CUT, 30, 0)
        self.assertEqual(sum(w["receipts"] for w in plan["weeks"]), 38)
        detail = await sale_detail(sale.id, self.ctx)
        self.assertEqual(detail["history_batch"], second["batch_id"])
        self.assertEqual(detail["installments"][1]["historical_deposit"], "D1")
        self.assertEqual(detail["commission_withheld"], 2)
        self.assertEqual((await expected_commissions(self.db, [(pending, sale)]))[pending.id], 2)
        with self.assertRaises(HTTPException):
            await reverse_history(first["batch_id"], self.ctx)
        await reverse_history(second["batch_id"], self.ctx)
        await reverse_history(first["batch_id"], self.ctx)
        self.assertIsNone(await self.db.scalar(select(HistoryEntry)))
        self.assertIsNone(await self.db.scalar(select(FinancedSale)))
        self.assertIsNone(await self.db.scalar(select(FinancedInstallment)))

    async def test_returns_cancellation_and_isolation(self):
        def adjusted(book, state, qty):
            sheet = book["Ventas"]
            sheet["T2"], sheet["U2"] = "NO", 0
            row = [c.value for c in sheet[2]]
            row[0], row[2], row[10], row[17], row[18] = "R01", "NC01", qty, state, "V01"
            sheet.append(row)

        for state, qty, expected in [("DEVOLUCION", 0.5, "50.00"), ("ANULACION", 1, "0.00")]:
            file = sample("historicas", lambda book: adjusted(book, state, qty))
            result = await self.load("historicas", file)
            self.assertEqual(result["summary"]["totals"]["USD"], expected)
            other = Tenant(id=uuid4(), company_name="Other", plan_tier="brujula")
            self.db.add(other)
            await self.db.flush()
            with self.assertRaises(HTTPException):
                await reverse_history(result["batch_id"], (self.user, other, self.db))
            await reverse_history(result["batch_id"], self.ctx)
        invalid = sample("historicas", lambda book: adjusted(book, "ANULACION", 0.5))
        self.assertTrue((await self.upload("historicas", invalid))["errors"])

    async def test_opening_and_conflict(self):
        opening = workbook([("Cliente", "Documento", "Fecha", "Vencimiento", "Saldo", "Moneda"),
                            ("Ana", "F001", "01/12/2026", "29/12/2026", 40, "USD")])
        def ordinary(book):
            book["Ventas"]["T2"] = "NO"
        file = sample("historicas", ordinary)
        self.assertTrue((await self.upload("historicas", file))["errors"])
        with patch("app.api.migration.RateBook.get", return_value=Decimal(100)):
            await import_balances(self.db, self.tenant, self.user, opening)
        self.assertTrue((await self.upload("historicas", sample("historicas")))["errors"])
        batch = await self.load("historicas", file)
        self.assertEqual(await self.db.scalar(select(func.count()).select_from(SalesDocument)), 1)
        self.assertIsNotNone(await self.db.scalar(select(HistoryEntry.opening_id)))
        plan = await operations_plan(self.db, self.tenant.id, CUT, 30, 0)
        self.assertEqual(sum(w["receipts"] for w in plan["weeks"]), 40)
        await reverse_history(batch["batch_id"], self.ctx)
        self.assertIsNotNone(await self.db.scalar(select(SalesDocument)))

    async def test_older_and_paid_dependency(self):
        def change(book):
            book["Condiciones"]["C2"] = "01/12/2024"
            book["Cuotas"]["C2"] = "01/12/2024"
        file = sample("financiadas", change)
        with self.assertRaises(HTTPException):
            await self.upload("financiadas", file, "stale")
        batch = await self.load("financiadas", file)
        pending = await self.db.scalar(select(FinancedInstallment).where(FinancedInstallment.paid_date.is_(None)))
        pending.paid_date = CUT
        await self.db.flush()
        with self.assertRaises(HTTPException) as err:
            await reverse_history(batch["batch_id"], self.ctx)
        self.assertEqual(err.exception.status_code, 409)
