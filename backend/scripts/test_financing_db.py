"""Run with TEST_FINANCING_LOCAL=1 for isolated PostgreSQL tests, never a live environment.

Prueba app/services/deposits.py sobre un esquema temporal: creación y anulación de depósitos,
comisiones esperadas, validaciones y la carrera de dos sesiones por la misma cuota.
"""
import asyncio
import os
import unittest
from datetime import date, timedelta
from decimal import Decimal
from io import BytesIO
from uuid import uuid4

from openpyxl import load_workbook
from sqlalchemy import func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.schema import CreateSchema

from app.core.access import business_today
from app.core.config import settings
from app.models import (Base, CashAccount, ExchangeRate, FinancedInstallment, FinancedSale, FinancedSaleLine, FinancingDeposit,
                        FinancingDepositLine, FinancingProvider, Role, Tenant, User)
from app.services.deposits import DepositConflict, cancel_deposit, create_deposit, deposit_label, expected_commissions
from app.services.documents import DocumentError
from app.services.exchange_rates import RateBook
from app.services.financing import Installment, create_financed_sale, margin
from app.services.history_excel import EXAMPLES, SHEETS, read, template
from app.services.history_validation import financing as validate_financing

CENT = Decimal("0.01")
TODAY = business_today()
RATE_DAY = TODAY - timedelta(days=40)  # única tasa BCV del fixture: 50
SALE_DAY = RATE_DAY + timedelta(days=5)
DEPOSIT_DAY = TODAY - timedelta(days=3)
OLD_SALE_DAY = RATE_DAY - timedelta(days=20)
LINE = {"sku": "SKU-1", "product_name": "Producto", "quantity": Decimal(1),
        "unit_price": Decimal(100), "unit_cost": Decimal(60)}


def local_only():
    return os.getenv("TEST_FINANCING_LOCAL") == "1"


class FinancingFixture:
    """Esquema temporal conectado a una sola transacción: al cerrar, todo se revierte."""

    async def setup(self, test):
        url = make_url(settings().database_url)
        test.assertIn(url.host, ("localhost", "127.0.0.1", "::1"))
        test.assertFalse(url.query)
        engine = create_async_engine(url)
        test.addAsyncCleanup(engine.dispose)
        conn = await engine.connect()
        test.addAsyncCleanup(conn.close)
        schema = "financing_test_" + uuid4().hex
        await conn.execute(CreateSchema(schema))
        await conn.execute(text(f"SET LOCAL search_path TO {schema}"))
        await conn.run_sync(Base.metadata.create_all)
        db = AsyncSession(bind=conn, expire_on_commit=False)
        test.addAsyncCleanup(db.close)
        tenant = Tenant(id=uuid4(), company_name="Prueba", plan_tier="estratega")
        db.add(tenant)
        await db.flush()
        user = User(tenant_id=tenant.id, email="dueno@prueba.test", full_name="Dueño", hashed_password="-",
                    role=Role.OWNER_ADMIN, can_view_margins=True)
        provider = FinancingProvider(tenant_id=tenant.id, name="Cashea", commission_pct=Decimal(5),
                                     down_payment_pct=Decimal(40), installments=3, interval_days=14)
        provider2 = FinancingProvider(tenant_id=tenant.id, name="Krece", commission_pct=Decimal(6),
                                      down_payment_pct=Decimal(30), installments=6, interval_days=15)
        account = CashAccount(tenant_id=tenant.id, name="Banco VES", currency="VES", kind="bank")
        account_usd = CashAccount(tenant_id=tenant.id, name="Banco USD", currency="USD", kind="bank")
        account_off = CashAccount(tenant_id=tenant.id, name="Banco inactivo", currency="VES", kind="bank",
                                  is_active=False)
        rates = [ExchangeRate(source="bcv", rate_date=RATE_DAY, rate=Decimal(50)),
                 ExchangeRate(source="binance", rate_date=RATE_DAY, rate=Decimal(60))]
        db.add_all([user, provider, provider2, account, account_usd, account_off, *rates])
        await db.flush()
        sales = {}
        for key, (name, reference, prov, day) in {
            "a": ("Cliente A", "REF-A", provider, SALE_DAY), "b": ("Cliente B", "REF-B", provider, SALE_DAY),
            "d": ("Cliente D", "REF-D", provider, SALE_DAY), "e": ("Cliente E", "REF-E", provider, SALE_DAY),
            "f": ("Cliente F", "REF-F", provider, SALE_DAY), "old": ("Cliente V", "REF-V", provider, OLD_SALE_DAY),
            "p2": ("Cliente P", "REF-P", provider2, SALE_DAY),
        }.items():
            sales[key] = await create_financed_sale(db, tenant.id, prov, name, reference, day, [LINE],
                                                    Decimal(50))
        other = Tenant(id=uuid4(), company_name="Otra", plan_tier="brujula")
        db.add(other)
        await db.flush()
        provider3 = FinancingProvider(tenant_id=other.id, name="Lysto", commission_pct=Decimal(5))
        db.add(provider3)
        await db.flush()
        sale_t2 = await create_financed_sale(db, other.id, provider3, "Cliente T", "REF-T", SALE_DAY, [LINE],
                                             Decimal(50))
        await db.flush()
        self.db = db
        test.db, test.tenant, test.user = db, tenant, user
        test.installments = self.installments
        test.provider, test.provider2, test.account = provider, provider2, account
        test.account_usd, test.account_off = account_usd, account_off
        test.sales, test.sale_t2, test.tenant2 = sales, sale_t2, other

    async def installments(self, sale, paid=None):
        rows = (await self.db.scalars(select(FinancedInstallment).where(
            FinancedInstallment.sale_id == sale.id).order_by(FinancedInstallment.number))).all()
        if paid is not None:
            rows = [row for row in rows if (row.paid_date is not None) == paid]
        return rows


@unittest.skipUnless(local_only(), "Local PostgreSQL only")
class Deposits(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await FinancingFixture().setup(self)

    async def test_d01_create_deposit(self):
        items_a, items_b = await self.installments(self.sales["a"]), await self.installments(self.sales["b"])
        picks = [items_a[1].id, items_b[1].id, items_b[2].id]
        deposit = await create_deposit(self.db, self.tenant.id, self.user.id, self.provider.id, DEPOSIT_DAY,
                                       self.account.id, Decimal("3000.00"), "REF-X", None, picks)
        self.assertEqual(deposit.number, 1)
        self.assertEqual(deposit_label(deposit.number), "LIQ-00001")
        self.assertEqual(deposit.amount_bs, Decimal("3000.00"))
        self.assertEqual(deposit.bcv_rate, Decimal(50))
        marked = await self.installments(self.sales["a"], paid=True) + await self.installments(self.sales["b"], paid=True)
        self.assertEqual(sorted(item.id for item in marked), sorted(picks))
        for item in marked:
            self.assertEqual(item.paid_date, DEPOSIT_DAY)
            self.assertEqual(item.deposit_id, deposit.id)
            self.assertEqual(item.withheld_bs, Decimal("0.00"))
            self.assertEqual(item.paid_bs, Decimal("1000.00"))
            self.assertEqual(item.currency, "VES")
        lines = (await self.db.scalars(select(FinancingDepositLine).where(
            FinancingDepositLine.deposit_id == deposit.id))).all()
        self.assertEqual(len(lines), 3)
        for line in lines:
            self.assertEqual(line.gross_bs, Decimal("1000.00"))
            self.assertEqual(line.expected_commission_usd.quantize(CENT), Decimal("1.67"))

    async def test_d02_expected_commissions_skip_down(self):
        items = await self.installments(self.sales["a"])
        expected = await expected_commissions(self.db, [(items[0], self.sales["a"])])
        self.assertEqual(expected[items[0].id], Decimal(0))
        expected = await expected_commissions(self.db, [(items[1], self.sales["a"])])
        self.assertEqual(expected[items[1].id].quantize(CENT), Decimal("1.67"))
        # La inicial no se deposita: create_deposit con la cuota 0 falla en D04.

    async def test_d03_paid_installment_conflicts(self):
        items = await self.installments(self.sales["d"])
        first = await create_deposit(self.db, self.tenant.id, self.user.id, self.provider.id, DEPOSIT_DAY,
                                     self.account.id, Decimal("1000.00"), None, None, [items[1].id])
        self.assertEqual(first.number, 1)
        with self.assertRaises(DepositConflict):
            await create_deposit(self.db, self.tenant.id, self.user.id, self.provider.id, DEPOSIT_DAY,
                                 self.account.id, Decimal("1000.00"), None, None, [items[1].id])
        # El intento fallido no deja número usado: el siguiente depósito sigue la secuencia.
        second = await create_deposit(self.db, self.tenant.id, self.user.id, self.provider.id, DEPOSIT_DAY,
                                      self.account.id, Decimal("1000.00"), None, None, [items[2].id])
        self.assertEqual(second.number, 2)

    async def test_d04_other_provider_or_down_payment_rejected(self):
        items_d, items_p2 = await self.installments(self.sales["d"]), await self.installments(self.sales["p2"])
        with self.assertRaises(DocumentError):
            await create_deposit(self.db, self.tenant.id, self.user.id, self.provider.id, DEPOSIT_DAY,
                                 self.account.id, Decimal("1000.00"), None, None, [items_p2[1].id])
        with self.assertRaises(DocumentError):
            await create_deposit(self.db, self.tenant.id, self.user.id, self.provider.id, DEPOSIT_DAY,
                                 self.account.id, Decimal("1000.00"), None, None, [items_d[0].id])

    async def test_d05_other_tenant_rejected_and_isolated(self):
        items_t2 = await self.installments(self.sale_t2)
        with self.assertRaises(DocumentError):
            await create_deposit(self.db, self.tenant.id, self.user.id, self.provider.id, DEPOSIT_DAY,
                                 self.account.id, Decimal("1000.00"), None, None, [items_t2[1].id])
        fresh = await self.db.get(FinancedInstallment, items_t2[1].id)
        self.assertIsNone(fresh.paid_date)
        self.assertIsNone(fresh.deposit_id)
        self.assertIsNone(fresh.withheld_bs)
        deposits = await self.db.scalar(select(func.count()).select_from(FinancingDeposit).where(
            FinancingDeposit.tenant_id == self.tenant2.id))
        self.assertEqual(deposits, 0)

    async def test_d06_invalid_dates_amounts_and_duplicates(self):
        items = await self.installments(self.sales["d"])
        cuota = items[2].id
        base = dict(tenant_id=self.tenant.id, user_id=self.user.id, provider_id=self.provider.id,
                    account_id=self.account.id)
        with self.assertRaises(DocumentError):
            await create_deposit(self.db, **base, deposit_date=TODAY + timedelta(days=1),
                                 amount_bs=Decimal("1000.00"), reference=None, notes=None, installment_ids=[cuota])
        with self.assertRaises(DocumentError):
            await create_deposit(self.db, **base, deposit_date=DEPOSIT_DAY,
                                 amount_bs=Decimal("1000.005"), reference=None, notes=None, installment_ids=[cuota])
        with self.assertRaises(DocumentError):
            await create_deposit(self.db, **base, deposit_date=DEPOSIT_DAY,
                                 amount_bs=Decimal("2000.00"), reference=None, notes=None,
                                 installment_ids=[cuota, cuota])
        with self.assertRaises(DocumentError):
            await create_deposit(self.db, **base, deposit_date=OLD_SALE_DAY + timedelta(days=10),
                                 amount_bs=Decimal("1000.00"), reference=None, notes=None, installment_ids=[cuota])
        with self.assertRaises(DocumentError):
            await create_deposit(self.db, **base, deposit_date=RATE_DAY,
                                 amount_bs=Decimal("1000.00"), reference=None, notes=None, installment_ids=[cuota])
        fresh = await self.db.get(FinancedInstallment, cuota)
        self.assertIsNone(fresh.paid_date)

    async def test_d07_account_currency_and_active(self):
        items = await self.installments(self.sales["d"])
        cuota = items[3].id
        for account in (self.account_usd, self.account_off):
            with self.assertRaises(DocumentError):
                await create_deposit(self.db, self.tenant.id, self.user.id, self.provider.id, DEPOSIT_DAY,
                                     account.id, Decimal("1000.00"), None, None, [cuota])

    async def test_d08_cancel_releases_and_redeposit(self):
        items = await self.installments(self.sales["e"])
        picks = [items[1].id, items[2].id]
        deposit = await create_deposit(self.db, self.tenant.id, self.user.id, self.provider.id, DEPOSIT_DAY,
                                       self.account.id, Decimal("2000.00"), None, None, picks)
        await cancel_deposit(self.db, deposit, self.user.id, "La financiadora devolvió el monto")
        self.assertTrue(deposit.is_cancelled)
        for item in await self.installments(self.sales["e"]):
            if item.number:
                self.assertIsNone(item.paid_date)
                self.assertIsNone(item.paid_bs)
                self.assertIsNone(item.deposit_id)
                self.assertIsNone(item.withheld_bs)
                self.assertIsNone(item.currency)
                self.assertIsNone(item.paid_amount)
                self.assertIsNone(item.account_id)
                self.assertIsNone(item.payment_method)
                self.assertIsNone(item.bank)
                self.assertIsNone(item.reference)
        again = await create_deposit(self.db, self.tenant.id, self.user.id, self.provider.id, DEPOSIT_DAY,
                                     self.account.id, Decimal("2000.00"), None, None, picks)
        self.assertEqual(again.number, deposit.number + 1)

    async def test_d09_cancel_twice_or_without_reason(self):
        items = await self.installments(self.sales["d"])
        deposit = await create_deposit(self.db, self.tenant.id, self.user.id, self.provider.id, DEPOSIT_DAY,
                                       self.account.id, Decimal("1000.00"), None, None, [items[2].id])
        await cancel_deposit(self.db, deposit, self.user.id, "error de carga")
        with self.assertRaises(DocumentError):
            await cancel_deposit(self.db, deposit, self.user.id, "otra vez")
        fresh = await create_deposit(self.db, self.tenant.id, self.user.id, self.provider.id, DEPOSIT_DAY,
                                     self.account.id, Decimal("1000.00"), None, None, [items[3].id])
        with self.assertRaises(DocumentError):
            await cancel_deposit(self.db, fresh, self.user.id, "   ")

    async def test_d11_margin_uses_withheld(self):
        items = await self.installments(self.sales["f"])
        picks = [item.id for item in items if item.number]
        deposit = await create_deposit(self.db, self.tenant.id, self.user.id, self.provider.id, DEPOSIT_DAY,
                                       self.account.id, Decimal("2900.00"), None, None, picks)
        await self.db.flush()
        withheld = sum((item.withheld_bs for item in await self.installments(self.sales["f"])
                        if item.withheld_bs is not None), Decimal(0))
        self.assertEqual(withheld, Decimal("100.00"))
        book = await RateBook.load(self.db)
        plan = [Installment(item.number, item.due_date, item.amount_usd, item.amount_bs, item.paid_date,
                            item.paid_bs, currency=item.currency, withheld_bs=item.withheld_bs,
                            deposit_rate=deposit.bcv_rate)
                for item in await self.installments(self.sales["f"])]
        result = margin(Decimal(100), Decimal(60), self.sales["f"].commission_pct, Decimal(50),
                        self.sales["f"].sale_date, plan, lambda day: book.get("bcv", day),
                        lambda day: book.get("binance", day), TODAY,
                        commission_base=self.sales["f"].commission_base_usd)
        summary = result["summary"]
        self.assertEqual(summary["commission_withheld"], Decimal(2))
        self.assertEqual(summary["commission_withheld"].quantize(CENT),
                         (withheld / deposit.bcv_rate).quantize(CENT))
        self.assertEqual(summary["pending_usd"], Decimal(40))
        self.assertEqual(summary["margin_bcv"].quantize(CENT), Decimal("22.00"))

    async def test_z4_expected_commissions_without_down(self):
        sale = await create_financed_sale(self.db, self.tenant.id, self.provider, "Cliente Z4", "REF-Z4",
                                          SALE_DAY, [LINE], Decimal(50), down_pct=Decimal(0))
        items = await self.installments(sale)
        self.assertEqual([item.number for item in items], [1, 2, 3])
        expected = await expected_commissions(self.db, [(item, sale) for item in items])
        total = sum((expected[item.id] for item in items), Decimal(0))
        # Sin cuota 0 todo está financiado: la comisión de las cuotas suma base × pct / 100.
        self.assertEqual(total.quantize(CENT), Decimal("5.00"))

    async def test_z5_deposit_without_down(self):
        sale = await create_financed_sale(self.db, self.tenant.id, self.provider, "Cliente Z5", "REF-Z5",
                                          SALE_DAY, [LINE], Decimal(50), down_pct=Decimal(0))
        items = await self.installments(sale)
        picks = [item.id for item in items]
        deposit = await create_deposit(self.db, self.tenant.id, self.user.id, self.provider.id, DEPOSIT_DAY,
                                       self.account.id, Decimal("5000.00"), "REF-Z5", None, picks)
        marked = await self.installments(sale, paid=True)
        self.assertEqual(len(marked), 3)
        self.assertEqual(deposit.amount_bs, Decimal("5000.00"))
        self.assertTrue(all(item.paid_date == DEPOSIT_DAY and item.deposit_id == deposit.id for item in marked))
        self.assertEqual(sum((item.withheld_bs for item in marked if item.withheld_bs is not None), Decimal(0)),
                         Decimal(0))
        lines = (await self.db.scalars(select(FinancingDepositLine).where(
            FinancingDepositLine.deposit_id == deposit.id))).all()
        self.assertEqual(len(lines), 3)
        self.assertEqual(sum((line.expected_commission_usd for line in lines), Decimal(0)).quantize(CENT),
                         Decimal("5.00"))

    async def test_d12_demo_providers_update_levels(self):
        from app.models.accounts import DEMO_TENANT_ID
        from app.services.demo_service import DEMO_PROVIDERS, upsert_demo_providers
        demo = Tenant(id=DEMO_TENANT_ID, company_name="Demo", plan_tier="brujula")
        other = Tenant(id=uuid4(), company_name="Otra", plan_tier="brujula")
        self.db.add_all([demo, other])
        await self.db.flush()
        stale = [{"name": "Nivel viejo", "down_payment_pct": 33, "installments": [3]}]
        self.db.add_all([FinancingProvider(tenant_id=demo.id, name="Cashea", commission_pct=Decimal(4), levels=list(stale)),
                         FinancingProvider(tenant_id=other.id, name="Cashea", commission_pct=Decimal(4), levels=list(stale))])
        await self.db.flush()
        await upsert_demo_providers(self.db, demo)
        await upsert_demo_providers(self.db, other)
        demo_cashea = await self.db.scalar(select(FinancingProvider).where(
            FinancingProvider.tenant_id == demo.id, FinancingProvider.name == "Cashea"))
        other_cashea = await self.db.scalar(select(FinancingProvider).where(
            FinancingProvider.tenant_id == other.id, FinancingProvider.name == "Cashea"))
        self.assertEqual(demo_cashea.levels, DEMO_PROVIDERS[0][5])  # la demo queda con la plantilla corregida
        self.assertEqual(other_cashea.levels, stale)  # fuera de la empresa demo no se tocan los niveles
        krece = await self.db.scalar(select(FinancingProvider).where(
            FinancingProvider.tenant_id == demo.id, FinancingProvider.name == "Krece"))
        self.assertIsNotNone(krece)  # se crea si falta

    async def test_d13_demo_refresh_keeps_deposited_sales(self):
        from app.models.accounts import DEMO_TENANT_ID
        from app.services.demo_service import publish_financed_demo
        demo = Tenant(id=DEMO_TENANT_ID, company_name="Demo", plan_tier="brujula")
        self.db.add(demo)
        today = business_today()
        known = set(await self.db.scalars(select(ExchangeRate.rate_date).where(ExchangeRate.source == "bcv")))
        self.db.add_all(ExchangeRate(source="bcv", rate_date=day, rate=Decimal(50))
                        for day in (today + timedelta(days=offset) for offset in range(-130, 1)) if day not in known)
        await self.db.flush()
        lines = select(FinancingDepositLine.id, FinancingDepositLine.sale_id).join(
            FinancingDeposit, FinancingDeposit.id == FinancingDepositLine.deposit_id).where(FinancingDeposit.tenant_id == demo.id)
        seen = set()
        for day in (*(today - timedelta(days=step) for step in range(40, -1, -1)), today):  # cada día, y hoy dos veces
            await publish_financed_demo(self.db, demo, day)
            current = set((await self.db.execute(lines)).tuples())
            self.assertLessEqual(seen, current)  # ningún detalle de depósito desaparece
            seen = current
            references = list(await self.db.scalars(select(FinancedSale.reference).where(FinancedSale.tenant_id == demo.id)))
            self.assertEqual(len(references), len(set(references)))  # la renovación no duplica ventas
            self.assertGreaterEqual(len(references), 16)
        self.assertTrue(seen)
        # Una venta con depósito de la muestra anterior (ferretería) se conserva, pero pasa a un producto de tecnología.
        line = await self.db.scalar(select(FinancedSaleLine).where(FinancedSaleLine.sale_id == next(iter(seen))[1]))
        line.product_name, amount = "Cemento gris · Modelo 1", line.unit_price
        await self.db.flush()
        await publish_financed_demo(self.db, demo, today)
        await self.db.refresh(line)
        self.assertEqual((line.product_name, line.sku, line.unit_price), ("Teclado mecánico · Modelo 1", "H1-11-1", amount))


@unittest.skipUnless(local_only(), "Local PostgreSQL only")
class DepositsParallel(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        url = make_url(settings().database_url)
        self.assertIn(url.host, ("localhost", "127.0.0.1", "::1"))
        self.assertFalse(url.query)
        self.engine = create_async_engine(url)
        self.conn = await self.engine.connect()
        self.schema = "financing_parallel_" + uuid4().hex
        await self.conn.execute(CreateSchema(self.schema))
        await self.conn.execute(text(f"SET search_path TO {self.schema}"))
        await self.conn.commit()
        await self.conn.run_sync(Base.metadata.create_all)
        await self.conn.commit()
        self.db = AsyncSession(bind=self.conn, expire_on_commit=False)
        tenant = Tenant(id=uuid4(), company_name="Paralela", plan_tier="estratega")
        self.db.add(tenant)
        await self.db.flush()
        user = User(tenant_id=tenant.id, email="p@prueba.test", full_name="P", hashed_password="-",
                    role=Role.OWNER_ADMIN, can_view_margins=True)
        provider = FinancingProvider(tenant_id=tenant.id, name="Cashea", commission_pct=Decimal(5),
                                     down_payment_pct=Decimal(40), installments=3, interval_days=14)
        account = CashAccount(tenant_id=tenant.id, name="Banco VES", currency="VES", kind="bank")
        self.db.add_all([user, provider, account,
                         ExchangeRate(source="bcv", rate_date=RATE_DAY, rate=Decimal(50))])
        await self.db.flush()
        self.sale = await create_financed_sale(self.db, tenant.id, provider, "Cliente", "REF-1", SALE_DAY,
                                               [LINE], Decimal(50))
        await self.db.commit()
        self.tenant, self.user, self.provider, self.account = tenant, user, provider, account

    async def asyncTearDown(self):
        await self.db.close()
        await self.conn.rollback()
        await self.conn.execute(text(f'DROP SCHEMA IF EXISTS "{self.schema}" CASCADE'))
        await self.conn.commit()
        await self.conn.close()
        await self.engine.dispose()

    async def test_d10_parallel_deposit_single_winner(self):
        conn_a = await self.engine.connect()
        conn_b = await self.engine.connect()
        sess_a = AsyncSession(bind=conn_a, expire_on_commit=False)
        sess_b = AsyncSession(bind=conn_b, expire_on_commit=False)
        for conn in (conn_a, conn_b):
            await conn.execute(text(f"SET search_path TO {self.schema}"))
            await conn.commit()
        cuota = (await sess_a.scalars(select(FinancedInstallment).where(
            FinancedInstallment.number == 1))).one()
        started = asyncio.Event()

        async def winner():
            deposit = await create_deposit(sess_a, self.tenant.id, self.user.id, self.provider.id, DEPOSIT_DAY,
                                           self.account.id, Decimal("1000.00"), None, None, [cuota.id])
            started.set()
            await sess_a.commit()
            return deposit

        async def loser():
            await started.wait()
            with self.assertRaises(DepositConflict):
                await create_deposit(sess_b, self.tenant.id, self.user.id, self.provider.id, DEPOSIT_DAY,
                                     self.account.id, Decimal("1000.00"), None, None, [cuota.id])

        try:
            first, _ = await asyncio.gather(winner(), loser())
            self.assertEqual(first.number, 1)
            await sess_b.commit()
            cuotas = (await self.db.scalars(select(FinancedInstallment).where(
                FinancedInstallment.number > 0))).all()
            paid = [item for item in cuotas if item.paid_date is not None]
            self.assertEqual(len(paid), 1)
            self.assertEqual(paid[0].deposit_id, first.id)
            second = await create_deposit(self.db, self.tenant.id, self.user.id, self.provider.id, DEPOSIT_DAY,
                                          self.account.id, Decimal("2000.00"), None, None,
                                          [item.id for item in cuotas if item.paid_date is None][:2])
            self.assertEqual(second.number, 2)
            self.assertEqual(deposit_label(second.number), "LIQ-00002")
        finally:
            await sess_a.close()
            await sess_b.close()
            await conn_a.close()
            await conn_b.close()


class ZeroDownMigration(unittest.TestCase):
    """Z11: la migración histórica acepta una venta financiada sin inicial (InicialUSD = 0)."""

    CUT = date(2026, 12, 16)

    def workbook(self, initial: str, drop_down_quota: bool) -> bytes:
        book = load_workbook(BytesIO(template("financiadas")))
        for title in SHEETS["financiadas"]:
            for row in EXAMPLES[title]:
                book[title].append(list(row))
        book["Condiciones"]["K2"] = initial  # InicialUSD
        if drop_down_quota:
            # Sin inicial la secuencia empieza en 1 y las cuotas deben sumar el total completo:
            # la última cuota crece de 40 a 60 y el saldo pendiente con ella.
            book["Cuotas"]["D5"] = 60
            book["Condiciones"]["N2"] = 60  # SaldoUSD
            book["Cuotas"].delete_rows(2)  # la cuota 0
        stream = BytesIO()
        book.save(stream)
        return stream.getvalue()

    def test_z11_zero_down_accepted(self):
        data, errors = read("financiadas", self.workbook("0", drop_down_quota=True))
        validate_financing(data, self.CUT, errors)
        self.assertEqual(errors, [])

    def test_z11_down_equal_total_rejected(self):
        data, errors = read("financiadas", self.workbook("100", drop_down_quota=False))
        validate_financing(data, self.CUT, errors)
        self.assertTrue(any("inicial" in error for error in errors), errors)


if __name__ == "__main__":
    unittest.main()
