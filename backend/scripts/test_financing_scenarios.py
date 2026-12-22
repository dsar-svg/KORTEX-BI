"""Run with TEST_FINANCING_LOCAL=1 against the local seeded API (nunca un entorno real).

Verifica los escenarios de negocio N1, N3 y N4 de docs/PLAN-PRUEBAS-FINANCIADAS.md por la API:
tres financiadoras con niveles, reporte de cuotas vencidas y la visibilidad de la retención
distinta a la comisión esperada. N2, N5, N6, N7, N9 y N10 se documentan en el informe por
inspección de código y pruebas de navegador.
"""
import os
import unittest
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from uuid import uuid4

import httpx

from app.core.access import business_today

API = os.environ.get("KORTEX_API", "http://127.0.0.1:8000/api")
EMAIL = os.environ.get("KORTEX_EMAIL", "dueno@ferreteria.kortex.com")
PASSWORD = os.environ.get("KORTEX_PASSWORD", "Demo1234!")
ADMIN_EMAIL = os.environ.get("KORTEX_ADMIN_EMAIL", "admin@kortex.com")
ADMIN_PASSWORD = os.environ.get("KORTEX_ADMIN_PASSWORD", "Admin1234!")
RUN = uuid4().hex[:6].upper()
TODAY = business_today()
LINE = {"sku": f"N1-{RUN}", "product_name": f"Producto escenario {RUN}", "quantity": "1",
        "unit_price": "100", "unit_cost": "60"}


def money(value):
    return Decimal(str(value)).quantize(Decimal("0.01"), ROUND_HALF_UP)


@unittest.skipUnless(os.getenv("TEST_FINANCING_LOCAL") == "1", "Local seeded API only")
class Scenarios(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = httpx.Client(base_url=API, timeout=60)
        try:
            response = cls.client.post("/auth/login", json={"email": EMAIL, "password": PASSWORD})
        except httpx.ConnectError as exc:
            raise unittest.SkipTest(f"API local no disponible en {API}") from exc
        if response.status_code != 200:
            raise unittest.SkipTest(f"login rechazado: {response.status_code}")
        cls.client.headers["Authorization"] = f"Bearer {response.json()['access_token']}"
        cls.sales_to_delete = []
        cls.deposits_to_cancel = []
        # Crear una venta financiada exige tasa BCV en la fecha de venta: el superadmin del seed
        # precarga tasas históricas públicas para las fechas que usan los escenarios.
        admin = httpx.Client(base_url=API, timeout=60)
        login = admin.post("/auth/login", json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD})
        if login.status_code != 200:
            raise unittest.SkipTest("login de superadmin rechazado")
        admin.headers["Authorization"] = f"Bearer {login.json()['access_token']}"
        rates = cls.client.get("/financiamiento/tasas", params={"days": 120}).json()
        current = max((Decimal(str(row["bcv"])) for row in rates if row.get("bcv")), default=Decimal(100))
        for days_ago in (45, 35, 25, 15, 5):
            day = TODAY - timedelta(days=days_ago)
            saved = admin.post("/financiamiento/tasas", json={"source": "bcv", "rate_date": day.isoformat(), "rate": str(current)})
            if saved.status_code != 200:
                raise unittest.SkipTest(f"no se pudo cargar la tasa del {day}: {saved.status_code} {saved.text}")
        admin.close()

    @classmethod
    def tearDownClass(cls):
        for deposit_id in cls.deposits_to_cancel:
            cls.client.post(f"/depositos/{deposit_id}/anular", json={"reason": "fin de la prueba"})
        for sale_id in cls.sales_to_delete:
            cls.client.delete(f"/financiamiento/ventas/{sale_id}")
        cls.client.close()

    def create_provider(self, name, commission, down, levels):
        existing = next((row for row in self.client.get("/financiamiento/proveedores").json()
                         if row["name"] == name), None)
        payload = {"name": name, "commission_pct": str(commission), "down_payment_pct": str(down),
                   "installments": 3, "interval_days": 14, "levels": levels}
        if existing:
            response = self.client.put(f"/financiamiento/proveedores/{existing['id']}", json=payload)
            self.assertEqual(response.status_code, 200, response.text)
            return existing["id"]
        response = self.client.post("/financiamiento/proveedores", json=payload)
        self.assertIn(response.status_code, (200, 201), response.text)
        return response.json()["id"]

    def create_sale(self, provider_id, reference, sale_date, customer="Cliente escenario", **extra):
        response = self.client.post("/financiamiento/ventas", json={
            "provider_id": str(provider_id), "customer_name": customer, "reference": reference,
            "sale_date": sale_date.isoformat(), "lines": [LINE], **extra})
        self.assertIn(response.status_code, (200, 201), response.text)
        sale_id = response.json()["id"]
        self.sales_to_delete.append(sale_id)
        return sale_id

    def sale_detail(self, sale_id):
        response = self.client.get(f"/financiamiento/ventas/{sale_id}")
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_n1_three_providers_with_levels_reports_separately(self):
        cashea = self.create_provider("N1 Cashea", "4", "30",
                                      [{"name": "Hoja", "down_payment_pct": "30", "installments": [3, 6]},
                                       {"name": "Tronco", "down_payment_pct": "20", "installments": [3]}])
        krece = self.create_provider("N1 Krece", "6", "25",
                                     [{"name": "Bronce", "down_payment_pct": "25", "installments": [6]}])
        lysto = self.create_provider("N1 Lysto", "5", "35", [])
        day = TODAY - timedelta(days=35)
        created = [self.create_sale(provider, f"N1-{RUN}-{index}", day)
                   for index, provider in enumerate((cashea, krece, lysto))]
        response = self.client.get("/financiamiento/ventas", params={"start": (day - timedelta(days=1)).isoformat(),
                                                                     "end": (day + timedelta(days=1)).isoformat()})
        self.assertEqual(response.status_code, 200, response.text)
        providers = {row["provider"]: row for row in response.json()["by_provider"]}
        for name in ("N1 Cashea", "N1 Krece", "N1 Lysto"):
            self.assertIn(name, providers)
            self.assertEqual(money(providers[name]["sales"]), Decimal("100.00"))
        ours = [row for row in response.json()["sales"] if row["id"] in created]
        self.assertEqual(len(ours), 3)
        self.assertEqual({row["provider"] for row in ours}, {"N1 Cashea", "N1 Krece", "N1 Lysto"})
        self.assertEqual({money(row["expected_margin"]) for row in ours},
                         {Decimal("36.00"), Decimal("34.00"), Decimal("35.00")})

    def test_n3_overdue_liquidation_shows_in_pending_installments(self):
        cashea = self.create_provider("N1 Cashea", "4", "30",
                                      [{"name": "Hoja", "down_payment_pct": "30", "installments": [3, 6]},
                                       {"name": "Tronco", "down_payment_pct": "20", "installments": [3]}])
        sale_date = TODAY - timedelta(days=30)  # cuota 1 vencida hace 16 días
        sale_id = self.create_sale(cashea, f"N3-{RUN}", sale_date)
        response = self.client.get("/financiamiento/cuotas")
        self.assertEqual(response.status_code, 200, response.text)
        overdue = [row for row in response.json() if row["sale_id"] == sale_id and row["days_overdue"] > 7]
        self.assertTrue(overdue, "La cuota vencida hace más de 7 días no aparece en /financiamiento/cuotas")
        self.assertTrue(any(row["number"] >= 1 for row in overdue))

    def test_n4_withheld_differs_from_expected_commission_and_is_visible(self):
        cashea = self.create_provider("N1 Cashea", "4", "30",
                                      [{"name": "Hoja", "down_payment_pct": "30", "installments": [3, 6]},
                                       {"name": "Tronco", "down_payment_pct": "20", "installments": [3]}])
        deposit_day = TODAY - timedelta(days=5)
        sale_id = self.create_sale(cashea, f"N4-{RUN}", TODAY - timedelta(days=15))
        detail = self.sale_detail(sale_id)
        cuota = next(item for item in detail["installments"] if item["number"] == 1)
        rate = Decimal(str(detail["base_rate"]))
        gross = money(Decimal(str(cuota["amount_usd"])) * rate)
        received = gross - Decimal("50.00")  # la financiadora retiene 50 Bs de más
        options = self.client.get("/depositos/opciones").json()
        account = next(row for row in options["accounts"])
        preview = self.client.post("/depositos/vista-previa", json={
            "provider_id": str(cashea), "deposit_date": deposit_day.isoformat(),
            "amount_bs": str(received), "installment_ids": [cuota["id"]]})
        self.assertEqual(preview.status_code, 200, preview.text)
        self.assertEqual(money(preview.json()["gross_bs"]), gross)
        self.assertEqual(money(preview.json()["difference_bs"]), Decimal("50.00"))
        self.assertIn("expected_commission_bs", preview.json())
        registered = self.client.post("/depositos", json={
            "provider_id": str(cashea), "deposit_date": deposit_day.isoformat(), "account_id": str(account["id"]),
            "amount_bs": str(received), "reference": f"N4-{RUN}", "notes": None,
            "installment_ids": [cuota["id"]]})
        self.assertEqual(registered.status_code, 201, registered.text)
        deposit_id = registered.json()["id"]
        self.deposits_to_cancel.append(deposit_id)
        detail_dep = self.client.get(f"/depositos/{deposit_id}").json()
        line = detail_dep["installments"][0]
        self.assertEqual(money(line["withheld_bs"]), Decimal("50.00"))
        # Comisión esperada de la cuota: 100 × 4 % × cuota / financiado (sin la inicial).
        financed = sum((Decimal(str(item["amount_usd"])) for item in detail["installments"]
                          if item["number"] > 0), Decimal(0))
        expected = (Decimal(100) * Decimal(4) / 100 * Decimal(str(cuota["amount_usd"])) / financed)
        expected = expected.quantize(Decimal("0.0001"), ROUND_HALF_UP)
        self.assertEqual(money(detail_dep["expected_commission_bs"]), money(expected * rate))
        self.assertEqual(money(detail_dep["difference_bs"]), Decimal("50.00"))
        after = self.sale_detail(sale_id)
        row = next(item for item in after["installments"] if item["number"] == 1)
        self.assertEqual(money(row["withheld_bs"]), Decimal("50.00"))
        self.assertGreater(money(after["commission_withheld"]), Decimal(0))


    def z_provider(self):
        """Financiadora de prueba fija (no la empresa demo): plantilla corregida + nivel promocional 0 %."""
        return self.create_provider("Z Cashea", "4", "40", [
            {"name": "Nivel 1 · Semilla", "down_payment_pct": "60", "installments": [3]},
            {"name": "Nivel 2 · Raíz", "down_payment_pct": "50", "installments": [3]},
            {"name": "Nivel 3 · Hoja", "down_payment_pct": "40", "installments": [3, 6]},
            {"name": "Nivel 4 · Tronco", "down_payment_pct": "40", "installments": [3, 6]},
            {"name": "Nivel 5 · Árbol", "down_payment_pct": "40", "installments": [3, 6, 9]},
            {"name": "Nivel 6 · Araguaney", "down_payment_pct": "40", "installments": [3, 6, 9, 12]},
            {"name": "Promo · Nivel 6", "down_payment_pct": "0", "installments": [6, 9, 12]}])

    def test_z6_promo_level6_sale_without_down(self):
        provider_id = self.z_provider()
        sale_id = self.create_sale(provider_id, f"Z6-{RUN}", TODAY - timedelta(days=25),
                                   level="Promo · Nivel 6", down_payment="0", installments=12)
        detail = self.sale_detail(sale_id)
        numbers = [item["number"] for item in detail["installments"]]
        self.assertNotIn(0, numbers)
        self.assertEqual(len(numbers), 12)
        amounts = [Decimal(str(item["amount_usd"])) for item in detail["installments"]]
        self.assertEqual(sum(amounts, Decimal(0)), Decimal(100))
        self.assertEqual(amounts[0], Decimal("8.34"))  # 10000 céntimos entre 12: 4 cuotas de 8,34 y 8 de 8,33
        self.assertEqual(detail["pending_usd"], 100)
        self.assertEqual(detail["level"], "Promo · Nivel 6")

    def test_z6b_normal_level6_below_minimum_down(self):
        # El «Nivel 6 · Araguaney» normal exige 40 % de inicial. La API no valida el mínimo
        # (la confirmación de «inicial bajo el mínimo» solo existe en el frontend): se guarda directo.
        provider_id = self.z_provider()
        response = self.client.post("/financiamiento/ventas", json={
            "provider_id": str(provider_id), "customer_name": "Cliente Z6b", "reference": f"Z6B-{RUN}",
            "sale_date": (TODAY - timedelta(days=25)).isoformat(), "lines": [LINE],
            "level": "Nivel 6 · Araguaney", "down_payment": "0", "installments": 12})
        self.assertIn(response.status_code, (200, 201), response.text)
        sale_id = response.json()["id"]
        self.sales_to_delete.append(sale_id)
        detail = self.sale_detail(sale_id)
        self.assertEqual(detail["level"], "Nivel 6 · Araguaney")
        self.assertNotIn(0, [item["number"] for item in detail["installments"]])

    def test_z7_level3_rejects_9_installments(self):
        provider_id = self.z_provider()
        response = self.client.post("/financiamiento/ventas", json={
            "provider_id": str(provider_id), "customer_name": "Cliente Z7", "reference": f"Z7-{RUN}",
            "sale_date": (TODAY - timedelta(days=25)).isoformat(), "lines": [LINE],
            "level": "Nivel 3 · Hoja", "down_payment": "40", "installments": 9})
        self.assertEqual(response.status_code, 422, response.text)
        self.assertIn("admite 3, 6 cuotas", response.text)


if __name__ == "__main__":
    unittest.main()
