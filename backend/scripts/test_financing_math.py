"""Pruebas de las funciones puras de app/services/financing.py, sin base de datos.

Uso: python -m unittest scripts.test_financing_math
"""
import random
import unittest
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from types import SimpleNamespace

from app.services.financing import check_level, margin, schedule, split_deposit

CENT = Decimal("0.01")
ZERO = Decimal(0)


def q(value):
    return value.quantize(CENT)


def calendar(paid=None, **kwargs):
    """Calendario de la prueba C1: $100 a tasa 50, venta 2026-12-01, 40 % inicial y 3 cuotas cada 14 días."""
    items = schedule(Decimal(100), Decimal(50), date(2026, 12, 1), Decimal(40), 3, 14, **kwargs)
    for item in items:
        item.currency = "VES"
        if paid:
            paid(item)
            if item.paid_date is None and (item.paid_bs is not None or item.paid_usd is not None):
                item.paid_date = item.due_date
    return items


class SplitDeposit(unittest.TestCase):
    def test_s1_reparto_basico(self):
        parts = split_deposit([Decimal(10), Decimal(20), Decimal(30)], Decimal(50), Decimal("2950.00"))
        self.assertEqual([(q(g), q(w)) for g, w in parts],
                         [(Decimal("500.00"), Decimal("8.33")), (Decimal("1000.00"), Decimal("16.67")),
                          (Decimal("1500.00"), Decimal("25.00"))])

    def test_s2_centimos_desiguales(self):
        parts = split_deposit([Decimal("33.33"), Decimal("33.33"), Decimal("33.34")], Decimal("47.123"),
                              Decimal("4700.00"))
        self.assertEqual([(q(g), q(w)) for g, w in parts],
                         [(Decimal("1570.61"), Decimal("4.10")), (Decimal("1570.61"), Decimal("4.10")),
                          (Decimal("1571.08"), Decimal("4.10"))])

    def test_s3_recibido_con_tres_decimales(self):
        with self.assertRaisesRegex(ValueError, "como máximo dos decimales"):
            split_deposit([Decimal(10)], Decimal(50), Decimal("1.001"))

    def test_s4_entradas_invalidas(self):
        for amounts, rate, received in [
            ([], Decimal(50), Decimal(100)), ([Decimal(0)], Decimal(50), Decimal(100)),
            ([Decimal(-1)], Decimal(50), Decimal(100)), ([Decimal(10)], Decimal(0), Decimal(100)),
            ([Decimal(10)], Decimal(-50), Decimal(100)), ([Decimal(10)], Decimal(50), Decimal(0)),
            ([Decimal(10)], Decimal(50), Decimal(-100)),
        ]:
            with self.assertRaises(ValueError):
                split_deposit(amounts, rate, received)

    def test_s5_sobrante_retencion_negativa(self):
        parts = split_deposit([Decimal(10), Decimal(20)], Decimal(50), Decimal("1600.00"))
        withheld = sum((w for _, w in parts), ZERO)
        self.assertEqual(q(withheld), Decimal("-100.00"))
        self.assertEqual(q(sum((g for g, _ in parts), ZERO) - withheld), Decimal("1600.00"))

    def test_invariantes_aleatorios(self):
        rng = random.Random(20261221)
        for _ in range(200):
            amounts = [Decimal(rng.randint(1, 500000)) / 100 for _ in range(rng.randint(1, 12))]
            rate = Decimal(rng.randint(100, 50000)) / 100
            gross_sum = sum(((usd * rate).quantize(CENT, ROUND_HALF_UP) for usd in amounts), ZERO)
            branch = rng.random()
            if branch < 0.3:
                cents = int(gross_sum * 100)
            elif branch < 0.8:
                cents = rng.randint(1, int(gross_sum * 100))
            else:
                cents = int(gross_sum * 100) + rng.randint(1, max(1, int(gross_sum * 25)))
            received = Decimal(cents) / 100
            parts = split_deposit(amounts, rate, received)
            self.assertEqual(len(parts), len(amounts))
            for usd, (gross, _) in zip(amounts, parts):
                self.assertEqual(gross, (usd * rate).quantize(CENT, ROUND_HALF_UP))
            self.assertEqual(sum((g for g, _ in parts), ZERO) - sum((w for _, w in parts), ZERO), received)
            if received <= gross_sum:
                for gross, withheld in parts:
                    self.assertGreaterEqual(withheld, ZERO)
                    self.assertLessEqual(withheld, gross)


class Schedule(unittest.TestCase):
    def test_c1_calendario_base(self):
        items = schedule(Decimal(100), Decimal(50), date(2026, 12, 1), Decimal(40), 3, 14)
        self.assertEqual([item.number for item in items], [0, 1, 2, 3])
        self.assertEqual(items[0].amount_usd, Decimal("40.00"))
        self.assertEqual(items[0].amount_bs, Decimal("2000.00"))
        self.assertEqual(items[0].due_date, date(2026, 12, 1))
        for item, due in zip(items[1:], [date(2026, 12, 15), date(2026, 12, 29), date(2027, 1, 12)]):
            self.assertEqual(item.amount_usd, Decimal("20.00"))
            self.assertEqual(item.amount_bs, Decimal("1000.00"))
            self.assertEqual(item.due_date, due)

    def test_c2_inicial_aprobada(self):
        items = schedule(Decimal(100), Decimal(50), date(2026, 12, 1), Decimal(40), 3, 14, down=Decimal(25))
        self.assertEqual([item.amount_usd for item in items],
                         [Decimal("25.00"), Decimal("25.00"), Decimal("25.00"), Decimal("25.00")])

    def test_c3_precio_minimo(self):
        items = schedule(Decimal("0.05"), Decimal(50), date(2026, 12, 1), Decimal(0), 3, 14)
        self.assertEqual([item.number for item in items], [1, 2, 3])
        self.assertEqual([item.amount_usd for item in items],
                         [Decimal("0.02"), Decimal("0.02"), Decimal("0.01")])

    def test_c4_inicial_mayor_que_precio(self):
        with self.assertRaises(ValueError):
            schedule(Decimal(100), Decimal(50), date(2026, 12, 1), Decimal(40), 3, 14, down=Decimal(101))
        with self.assertRaises(ValueError):
            schedule(Decimal(100), Decimal(50), date(2026, 12, 1), Decimal(40), 3, 14, down=Decimal("-1"))

    def test_c5_sin_inicial(self):
        items = schedule(Decimal(100), Decimal(50), date(2026, 12, 1), Decimal(0), 3, 14)
        self.assertEqual([item.number for item in items], [1, 2, 3])
        self.assertTrue(all(item.amount_usd == Decimal("33.33") or item.amount_usd == Decimal("33.34")
                            for item in items))

    def test_invariantes_aleatorios(self):
        rng = random.Random(20261221)
        for _ in range(200):
            price = Decimal(rng.randint(1, 500000)) / 100
            base_rate = Decimal(rng.randint(100, 50000)) / 100
            sale_date = date(2025, 1, 1) + timedelta(days=rng.randint(0, 700))
            count, interval = rng.randint(1, 24), rng.randint(1, 90)
            kwargs = {}
            if rng.random() < 0.5:
                kwargs["down"] = Decimal(rng.randint(0, int(price * 100))) / 100
            else:
                kwargs["down_pct"] = Decimal(rng.randint(0, 10000)) / 100
            items = schedule(price, base_rate, sale_date, kwargs.get("down_pct", ZERO), count, interval,
                             down=kwargs.get("down"))
            self.assertEqual(sum((item.amount_usd for item in items), ZERO), price)
            self.assertTrue(all(item.amount_usd > 0 for item in items))
            regular = [item.amount_usd for item in items if item.number > 0]
            self.assertTrue(all(abs(a - b) <= CENT for a in regular for b in regular))
            for item in items:
                self.assertEqual(item.due_date, sale_date + timedelta(days=interval * item.number))
                self.assertEqual(item.amount_bs, (item.amount_usd * base_rate).quantize(CENT, ROUND_HALF_UP))
            ordered = sorted(items, key=lambda item: (item.number, item.due_date))
            self.assertEqual([item.due_date for item in ordered],
                             sorted(item.due_date for item in ordered))


class Margin(unittest.TestCase):
    def run_margin(self, paid, bcv, binance, today=date(2027, 2, 1)):
        return margin(Decimal(100), Decimal(60), Decimal(4), Decimal(50), date(2026, 12, 1),
                      calendar(paid), bcv, binance, today=today)

    def test_m1_todo_pagado_al_dia(self):
        result = self.run_margin(lambda item: setattr(item, "paid_bs", item.amount_usd * 50),
                                 lambda day: Decimal(50), lambda day: Decimal(60))
        summary = result["summary"]
        self.assertEqual(q(summary["expected_margin"]), Decimal("36.00"))
        self.assertEqual(q(summary["margin_bcv"]), Decimal("36.00"))
        self.assertEqual(q(summary["margin_binance"]), Decimal("19.33"))
        self.assertEqual(q(summary["exchange_loss_binance"]), Decimal("16.67"))
        self.assertEqual(summary["status"], "paid")
        self.assertTrue(summary["complete"])
        self.assertEqual(summary["paid_installments"], 4)

    def test_m2_solo_inicial_sin_binance(self):
        def paid(item):
            if item.number == 0:
                item.paid_date, item.paid_bs = date(2026, 12, 1), Decimal("2000.00")
        result = self.run_margin(paid, lambda day: Decimal(50), lambda day: None, today=date(2026, 12, 20))
        summary = result["summary"]
        self.assertEqual(summary["status"], "overdue")
        self.assertEqual(summary["overdue_installments"], 1)
        self.assertEqual(summary["pending_usd"], Decimal(60))
        self.assertFalse(summary["binance_complete"])
        self.assertNotIn("margin_binance", summary)

    def test_m3_bcv_subey_paga_al_dia(self):
        result = self.run_margin(lambda item: setattr(item, "paid_bs", item.amount_usd * 55),
                                 lambda day: Decimal(55), lambda day: Decimal(60))
        summary = result["summary"]
        self.assertEqual(q(summary["margin_bcv"]), Decimal("36.00"))
        self.assertEqual(q(summary["rate_change_bcv"]), Decimal("0.10"))

    def test_m4_bcv_subey_paga_bs_viejos(self):
        result = self.run_margin(lambda item: setattr(item, "paid_bs", item.amount_usd * 50),
                                 lambda day: Decimal(55), lambda day: Decimal(60))
        summary = result["summary"]
        # Cobrado BCV: 5000/55 = 90.9090…; costo 64.00 → margen 26.9090…; faltante 500/55 = 9.0909…
        self.assertEqual(q(summary["collected_usd_bcv"]), Decimal("90.91"))
        self.assertEqual(q(summary["shortfall_usd"]), Decimal("9.09"))
        self.assertEqual(q(summary["margin_bcv"]), Decimal("26.91"))
        self.assertLess(summary["margin_bcv"], summary["expected_margin"])

    def test_m5_cuota_en_dolares(self):
        def paid(item):
            item.paid_usd = item.amount_usd
            item.currency = "USD"
        result = self.run_margin(paid, lambda day: Decimal(50), lambda day: Decimal(60))
        summary = result["summary"]
        self.assertEqual(summary["exchange_loss_binance"], ZERO)
        self.assertEqual(q(summary["margin_binance"]), Decimal("36.00"))
        self.assertEqual(q(summary["lost_binance"]), ZERO)
        for row in result["installments"]:
            self.assertEqual(row["usd_binance"], row["usd_bcv"])

    def test_m6_inicial_mixta(self):
        def paid(item):
            if item.number == 0:
                item.paid_usd, item.mixed_bs = Decimal(20), Decimal("1000.00")
            else:
                item.paid_bs = item.amount_usd * 50
        result = self.run_margin(paid, lambda day: Decimal(50), lambda day: Decimal(60))
        row0 = result["installments"][0]
        self.assertEqual(q(row0["usd_bcv"]), Decimal("40.00"))
        self.assertEqual(q(row0["usd_binance"]), Decimal("36.67"))
        # La pérdida total es la de los Bs de cada cuota: 4 × (1000/50 − 1000/60) = 13.3333…
        self.assertEqual(q(result["summary"]["exchange_loss_binance"]), Decimal("13.33"))

    def test_m7_comision_retenida(self):
        def paid(item):
            item.paid_bs = item.amount_usd * 50
            if item.number == 1:
                item.withheld_bs = Decimal("100.00")
        result = self.run_margin(paid, lambda day: Decimal(50), lambda day: Decimal(60))
        summary = result["summary"]
        self.assertEqual(summary["commission_withheld"], Decimal(2))
        # Costo: 24 + 14 + 13.3333… × 2 = 64.6666… → margen BCV 35.3333…
        self.assertEqual(q(summary["margin_bcv"]), Decimal("35.33"))

    def test_m8_pago_sin_tasa_bcv(self):
        rates = {date(2026, 12, 1): Decimal(50)}
        def paid(item):
            item.paid_date, item.paid_bs = date(2026, 12, 15), item.amount_usd * 50
        with self.assertRaisesRegex(ValueError, "Falta la tasa BCV"):
            self.run_margin(paid, rates.get, lambda day: Decimal(60))


class ZeroDownSale(unittest.TestCase):
    """Venta sin inicial: el nivel 6 de Cashea (Araguaney) tiene inicial mínima 0 % (ronda 2)."""

    def test_z1_schedule_without_down(self):
        items = schedule(Decimal(100), Decimal(50), date(2026, 12, 1), Decimal(0), 3, 14)
        self.assertEqual([item.number for item in items], [1, 2, 3])
        self.assertEqual([item.amount_usd for item in items],
                         [Decimal("33.34"), Decimal("33.33"), Decimal("33.33")])
        self.assertEqual(sum((item.amount_usd for item in items), ZERO), Decimal("100.00"))

    def test_z2_explicit_zero_down_wins(self):
        items = schedule(Decimal(100), Decimal(50), date(2026, 12, 1), Decimal(40), 3, 14, down=Decimal(0))
        self.assertEqual([item.number for item in items], [1, 2, 3])
        self.assertTrue(all(item.amount_usd > 0 for item in items))

    def test_z3_margin_paid_spreads_commission(self):
        items = schedule(Decimal(100), Decimal(50), date(2026, 12, 1), Decimal(0), 3, 14)
        for item in items:
            item.currency = "VES"
            item.paid_date = item.due_date
            item.paid_bs = item.amount_usd * 50
        result = margin(Decimal(100), Decimal(60), Decimal(4), Decimal(50), date(2026, 12, 1), items,
                        lambda day: Decimal(50), lambda day: Decimal(60), today=date(2027, 2, 1))
        summary = result["summary"]
        # Sin cuota 0: toda la venta es financiada y la comisión completa se reparte entre las 3 cuotas.
        self.assertEqual(q(summary["expected_margin"]), Decimal("36.00"))
        self.assertEqual(q(summary["margin_bcv"]), Decimal("36.00"))
        self.assertEqual(summary["status"], "paid")
        self.assertEqual(summary["paid_installments"], 3)
        self.assertEqual(summary["commission"], Decimal(4))


class CheckLevel(unittest.TestCase):
    def setUp(self):
        self.provider = SimpleNamespace(name="Cashea", installments=3,
                                        levels=[{"name": "Nivel 3", "installments": [3, 6]}])

    def test_nivel_none_no_hace_nada(self):
        check_level(self.provider, None, 5)

    def test_nivel_en_minusculas(self):
        check_level(self.provider, "nivel 3", 6)

    def test_cuotas_no_admitidas(self):
        with self.assertRaisesRegex(ValueError, "admite 3, 6 cuotas"):
            check_level(self.provider, "Nivel 3", 9)

    def test_nivel_inexistente(self):
        with self.assertRaisesRegex(ValueError, "ya no existe"):
            check_level(self.provider, "Nivel 9", 3)


if __name__ == "__main__":
    unittest.main()
