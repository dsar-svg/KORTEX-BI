"""Run with TEST_HISTORY_LOCAL=1 on a disposable PostgreSQL schema."""
import os
import unittest
from datetime import timedelta
from decimal import Decimal
from io import BytesIO
from unittest.mock import patch

from fastapi import HTTPException
from sqlalchemy import select
from openpyxl import load_workbook

from app.api.analytics import analytics_data
from app.models import (FinancePosition, Return, ReturnLine, CashAccount, Customer, Payment, PaymentAllocation, Product, Purchase, PurchaseLine,
                        Role, SalesDocument, SalesDocumentLine, Stock, Supplier, Warehouse)
from app.core.sales_channels import SalesChannel
from app.api.migration import import_balances, reverse_history
from app.services.migration import workbook
from app.services.customer_service import Customers
from app.services.excel_reports import export_analytics
from app.services.kpi_service import Analytics
from scripts import test_history as history

CUT = history.CUT


@unittest.skipUnless(os.getenv("TEST_HISTORY_LOCAL") == "1", "Local PostgreSQL only")
class Reports(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = history.History.asyncSetUp
    upload = history.History.upload
    load = history.History.load

    async def report(self, module, warehouse=None, channel=None, source="auto"):
        cls = Customers if module == "clientes" else Analytics
        with patch("app.services.kpi_service.business_today", return_value=CUT):
            return await cls.for_report(self.db, self.user, self.tenant, CUT.replace(day=1), CUT,
                                        warehouse, channel, None, module, source)

    async def seed(self):
        await self.load("historicas", history.sample("historicas"))
        await self.load("financiadas", history.sample("financiadas"))
        tid = self.tenant.id
        product = Product(tenant_id=tid, name="SKU actual", sku="A01", unit_cost=10)
        store = Warehouse(tenant_id=tid, name="Sucursal", channel="wholesale")
        customer = Customer(tenant_id=tid, name="Ana")
        supplier = Supplier(tenant_id=tid, name="Distribuidor", name_key="distribuidor")
        account = CashAccount(tenant_id=tid, name="Caja", kind="cash", currency="USD", opening_balance=100)
        self.db.add_all([product, store, customer, account, supplier])
        await self.db.flush()
        self.db.add(Stock(product_id=product.id, warehouse_id=store.id, quantity=5))
        sale = SalesDocument(tenant_id=tid, number=1, kind="invoice", customer_id=customer.id,
                             warehouse_id=store.id, doc_date=CUT-timedelta(days=2), status="confirmed",
                             salesperson="Luis", payment_method="credit", exchange_rate=100)
        payment = Payment(tenant_id=tid, number=1, customer_id=customer.id, paid_date=CUT,
                          amount=10, amount_usd=10, currency="USD", method="cash", exchange_rate=100, account_id=account.id)
        purchase = Purchase(tenant_id=tid, number=1, supplier_id=supplier.id, warehouse_id=store.id,
                            status="confirmed", exchange_rate=100, doc_date=CUT)
        self.db.add_all([sale, payment, purchase])
        await self.db.flush()
        self.db.add_all([
            SalesDocumentLine(document_id=sale.id, position=1, product_id=product.id, description="SKU",
                              quantity=2, unit_price=25, unit_cost=10, discount_pct=10, tax_rate=16),
            PaymentAllocation(payment_id=payment.id, document_id=sale.id, amount_usd=10),
            PurchaseLine(purchase_id=purchase.id, position=1, product_id=product.id,
                         description="Compra", quantity=1, unit_price=25, tax_rate=0),
        ])
        await self.db.flush()

    async def test_dashboard(self):
        await self.seed()
        for module in ("ventas", "pulso", "inventario", "finanzas"):
            service = await self.report(module)
            data = await analytics_data(module, service)
            self.assertEqual(data["source"], "operations")
            m = data["metrics"]
            if module in ("ventas", "pulso"):
                self.assertEqual((m["sales"], m["profit"], m["average_ticket"]), (145, 65, Decimal("72.5")))
                self.assertEqual(data["products"][0]["units"], 3)
            elif module == "inventario":
                self.assertEqual(m["inventory_value"], 50)
            else:
                self.assertEqual(m["receivable"], Decimal("42.20"))
                self.assertEqual(m["payable"], 25)
                self.assertEqual(m["financed_receivable"], 40)
                self.assertEqual(m["available_liquidity"], 110)
                self.assertEqual(data["cash_accounts"][0]["net"], 10)
            book = load_workbook(BytesIO(export_analytics(module, service, data).body))
            self.assertTrue(book.sheetnames)
            if module == "ventas":
                self.assertIn("Ventas por origen", book.sheetnames)
                self.assertEqual({r["origin"]: r["sales"] for r in data["origins"]},
                                 {"KÓRTEX ERP": 45, "Histórico · treinta": 100})
                self.assertIn("Rentabilidad", book.sheetnames)
                self.assertTrue(any(row[:3] == (145, 80, 65) for row in book["Rentabilidad"].values))
            if module == "inventario":
                self.assertIn("Inventario valorizado", book.sheetnames)
            if module == "finanzas":
                self.assertIn("Compras pendientes", book.sheetnames)
                self.assertIn("Flujo real USD", book.sheetnames)
        customers = await self.report("clientes")
        listing = await customers.listing("", "all", "volume", 0, 30)
        self.assertEqual(listing["total"], 1)
        self.assertEqual((await customers.detail("Ana"))["customer"]["total_purchased"], 145)

    async def test_scope(self):
        await self.seed()
        self.user.role = Role.AREA_MANAGER
        self.user.allowed_warehouses = ["Principal"]
        self.user.can_view_margins = False
        self.user.allowed_modules = ["ventas", "finanzas"]
        await self.db.flush()
        result = await (await self.report("ventas")).sales()
        self.assertEqual(result["metrics"]["sales"], 100)
        self.assertNotIn("profit", result["metrics"])
        self.assertNotIn("profit", result["origins"][0])
        finance = await (await self.report("finanzas")).finance()
        self.assertNotIn("cash_accounts", finance)
        self.assertNotIn("payable", finance["metrics"])
        self.assertEqual(finance["metrics"]["receivable"], 0)

    async def test_returns_and_channels(self):
        await self.seed()
        self.tenant.has_dual_sales_channels = True
        sale = await self.db.scalar(select(SalesDocument))
        line = await self.db.scalar(select(SalesDocumentLine))
        refund = Return(tenant_id=self.tenant.id, number=1, invoice_id=sale.id, customer_id=sale.customer_id,
                        warehouse_id=sale.warehouse_id, doc_date=CUT, exchange_rate=100, subtotal=Decimal("22.5"),
                        tax=Decimal("3.6"), total=Decimal("26.1"))
        self.db.add(refund)
        await self.db.flush()
        self.db.add(ReturnLine(return_id=refund.id, source_line_id=line.id, product_id=line.product_id, position=0,
                               description="Devolución", quantity=1, unit_price=25, discount_pct=10, tax_rate=16, unit_cost=10))
        await self.db.flush()
        result = await (await self.report("ventas", channel=SalesChannel.WHOLESALE)).sales()
        self.assertEqual(result["metrics"]["sales"], Decimal("22.50"))
        self.assertEqual(result["metrics"]["profit"], Decimal("12.50"))
        self.assertEqual(result["metrics"]["average_ticket"], Decimal("22.50"))
        self.assertEqual(sum(r["sales"] for r in result["channel_comparison"]["channels"]), Decimal("122.50"))
        self.assertEqual((await (await self.report("ventas", warehouse="Principal")).sales())["metrics"]["sales"], 100)

    async def test_reversed_history_and_external(self):
        def ves(book):
            sheet = book["Ventas"]
            sheet["P2"] = "VES"
            sheet["L2"], sheet["M2"], sheet["N2"], sheet["O2"] = 12000, 6000, 2000, 1600
        batch = await self.load("historicas", history.sample("historicas", ves))
        self.assertEqual((await (await self.report("ventas")).sales())["metrics"]["sales"], 100)
        self.db.add(FinancePosition(tenant_id=self.tenant.id, erp_company_id=0, payables_available=False))
        await self.db.flush()
        external = await self.report("ventas")
        self.assertFalse(external.native)
        self.assertEqual((await external.sales())["metrics"]["sales"], 0)
        native = await self.report("ventas", source="operations")
        self.assertEqual((await native.sales())["metrics"]["profit"], 40)
        await reverse_history(batch["batch_id"], self.ctx)
        self.assertEqual((await native.sales())["metrics"]["sales"], 0)
        self.tenant.product_type = "connected"
        with self.assertRaises(HTTPException):
            await self.report("ventas", source="operations")

    async def test_opening_is_a_receivable_only(self):
        opening = workbook([("Cliente", "Documento", "Fecha", "Vencimiento", "Saldo", "Moneda"),
                            ("Ana", "F001", "01/12/2026", "05/12/2026", 40, "USD")])
        with patch("app.api.migration.RateBook.get", return_value=Decimal(100)):
            await import_balances(self.db, self.tenant, self.user, opening)

        def ordinary(book):
            book["Ventas"]["T2"] = "NO"
        await self.load("historicas", history.sample("historicas", ordinary))
        sales = await (await self.report("ventas")).sales()
        self.assertEqual(sales["metrics"]["sales"], 100)
        self.assertEqual(sales["metrics"]["average_ticket"], 100)
        self.assertEqual(len(sales["origins"]), 1)
        finance = await (await self.report("finanzas")).finance()
        self.assertEqual(finance["metrics"]["receivable"], 40)
        self.assertEqual(finance["overdue_invoices"][0]["invoice_number"], "F001")
        clients = await (await self.report("clientes")).listing("", "pending", "volume", 0, 30)
        self.assertEqual(clients["customers"][0]["open_balance"], 40)
        self.assertEqual(clients["customers"][0]["invoice_count"], 1)

    async def test_seller_and_private_excel(self):
        await self.seed()
        self.user.role = Role.SALES_REP
        self.user.allowed_warehouses = ["Principal", "Sucursal"]
        self.user.erp_salesperson_name = "Otro"
        self.user.can_view_margins = False
        self.user.allowed_modules = ["ventas", "clientes"]
        await self.db.flush()
        self.assertEqual((await (await self.report("ventas")).sales())["metrics"]["sales"], 0)
        self.user.erp_salesperson_name = "Luis"
        service = await self.report("ventas")
        data = await service.sales()
        self.assertEqual(data["metrics"]["sales"], 145)
        book = load_workbook(BytesIO(export_analytics("ventas", service, data).body))
        self.assertNotIn("Rentabilidad", book.sheetnames)
        self.assertFalse(any("utilidad" in str(cell.value).lower() or "costo" in str(cell.value).lower()
                             for sheet in book for row in sheet for cell in row))
