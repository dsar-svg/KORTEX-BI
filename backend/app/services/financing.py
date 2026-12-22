"""Margen de una venta financiada. Las cuotas se fijan en USD (como Cashea) y el cliente las paga en Bs a la tasa BCV
del día de pago; el riesgo real es el dólar paralelo (Binance), que sube más rápido que el BCV."""
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

ZERO = Decimal(0)
CENT = Decimal("0.01")
Rate = Callable[[date], Decimal | None]


@dataclass
class Installment:
    number: int
    due_date: date
    amount_usd: Decimal
    amount_bs: Decimal  # referencia: los Bs que valía la cuota con la tasa del día de la venta
    paid_date: date | None = None
    paid_bs: Decimal | None = None
    paid_usd: Decimal | None = None
    currency: str | None = None  # "USD": se cobró en divisas, no hubo Bs que cambiar
    withheld_bs: Decimal | None = None
    deposit_rate: Decimal | None = None
    mixed_bs: Decimal | None = None  # solo los Bs recibidos en una inicial mixta


def split_deposit(amounts_usd: list[Decimal], bcv_rate: Decimal, received_bs: Decimal) -> list[tuple[Decimal, Decimal]]:
    """Distribuye la diferencia en céntimos, conservando el signo y el neto del depósito."""
    if not amounts_usd or min(amounts_usd) <= 0 or bcv_rate <= 0 or received_bs <= 0:
        raise ValueError("Los importes y la tasa deben ser positivos.")
    if received_bs != received_bs.quantize(CENT):
        raise ValueError("El depósito admite como máximo dos decimales.")
    gross = [(usd * bcv_rate).quantize(CENT, ROUND_HALF_UP) for usd in amounts_usd]
    difference = sum(gross) - received_bs
    total = sum(amounts_usd)
    remaining = difference
    capacity = sum(gross)
    result = []
    for usd, amount in zip(amounts_usd, gross):
        capacity -= amount
        share = (difference * usd / total).quantize(CENT, ROUND_HALF_UP)
        if difference >= 0:
            share = max(remaining - capacity, min(share, remaining, amount))
        else:
            share = max(share, remaining)
        result.append((amount, share))
        remaining -= share
    if remaining:
        result[-1] = (gross[-1], result[-1][1] + remaining)
    return result


def schedule(price: Decimal, base_rate: Decimal, sale_date: date, down_pct: Decimal, count: int, interval: int,
             down: Decimal | None = None) -> list[Installment]:
    """Inicial (cuota 0) el día de la venta y cuotas iguales en USD cada `interval` días.
    `down` es la inicial en USD que aprobó la financiadora; sin ella sale de `down_pct`."""
    price = price.quantize(CENT, ROUND_HALF_UP)
    down = (price * down_pct / 100 if down is None else down).quantize(CENT, ROUND_HALF_UP)  # igual que la caja: mitad hacia arriba
    if down < 0 or down > price:
        raise ValueError("La inicial debe estar entre cero y el total de la venta.")
    # Reparto en céntimos enteros: las primeras cuotas llevan el céntimo que sobra; nunca hay cuotas negativas ni en cero.
    each, extra = divmod(int((price - down) * 100), count)
    items = [Installment(0, sale_date, down, (down * base_rate).quantize(CENT, ROUND_HALF_UP))] if down > 0 else []
    for number in range(1, count + 1):
        amount = Decimal(each + (1 if number <= extra else 0)) / 100
        if amount > 0:
            items.append(Installment(number, sale_date + timedelta(days=interval * number), amount,
                                     (amount * base_rate).quantize(CENT, ROUND_HALF_UP)))
    return items


def bs_due(item: Installment, bcv: Rate, day: date) -> Decimal | None:
    """Bs que debe pagar el cliente por la cuota si paga ese día."""
    rate = bcv(day)
    return None if rate is None else (item.amount_usd * rate).quantize(CENT, ROUND_HALF_UP)


def ratio(part: Decimal, whole: Decimal) -> Decimal | None:
    return part / whole if whole else None


def margin(price: Decimal, cost: Decimal, commission_pct: Decimal, base_rate: Decimal, sale_date: date,
           installments: list[Installment], bcv: Rate, binance: Rate, today: date | None = None,
           commission_base: Decimal | None = None, tax: Decimal = ZERO) -> dict:
    """`price` es lo que paga el cliente; `tax` es el IVA que lleva dentro: se cobra, pero no es ganancia."""
    today = today or date.today()
    total_usd = sum((item.amount_usd for item in installments), ZERO)
    commission = (price if commission_base is None else commission_base) * commission_pct / 100
    financed = sum((item.amount_usd for item in installments if item.number), ZERO)
    withheld_usd = surplus_bs = ZERO
    rows, totals = [], {"bcv": ZERO, "binance": ZERO, "cost": ZERO, "tax": ZERO, "shortfall": ZERO, "loss": ZERO}
    has_binance = True
    for item in sorted(installments, key=lambda value: (value.number, value.due_date)):
        share = item.amount_usd / total_usd if total_usd else ZERO
        row = {"number": item.number, "due_date": item.due_date, "amount_usd": item.amount_usd, "amount_bs": item.amount_bs,
               "paid_date": item.paid_date, "paid_bs": item.paid_bs, "expected_usd": price * share,
               "overdue": item.paid_date is None and item.due_date < today}
        if item.paid_date is not None and (item.paid_bs is not None or item.paid_usd is not None):
            rate, parallel = item.deposit_rate or bcv(item.paid_date), binance(item.paid_date)
            dollars = (item.paid_usd is not None or item.currency == "USD") and not item.mixed_bs
            if dollars:  # dólares recibidos: la tasa del día solo sirve de referencia
                rate, parallel = rate or base_rate, parallel or rate or base_rate
            if rate is None:
                raise ValueError(f"Falta la tasa BCV del {item.paid_date:%d/%m/%Y}.")
            if item.mixed_bs is not None:
                usd = (item.paid_usd or ZERO) + item.mixed_bs / rate
            elif dollars:
                usd = item.paid_usd if item.paid_usd is not None else item.amount_usd
            else:
                usd = item.paid_bs / rate
            totals["bcv"] += usd
            fee = commission * item.amount_usd / financed if item.number and financed else ZERO
            retained = ZERO
            if item.withheld_bs is not None:
                retained = max(ZERO, item.withheld_bs)
                fee = retained / rate
                withheld_usd += fee
                surplus_bs += max(ZERO, -item.withheld_bs)
            totals["cost"] += (cost + tax) * share + fee
            totals["tax"] += tax * share
            totals["shortfall"] += row["expected_usd"] - usd
            row.update(bcv_rate=rate, usd_bcv=usd, differential=row["expected_usd"] - usd,
                       margin_bcv=totals["bcv"] - totals["cost"], margin_bcv_pct=ratio(totals["bcv"] - totals["cost"], totals["bcv"] - totals["tax"]))
            if parallel is None and not dollars:  # sin tasa Binance ese día: el acumulado Binance deja de ser comparable
                has_binance = False
            else:
                # La comisión ya se descuenta como costo. Solo el neto en Bs tiene pérdida cambiaria.
                net_bs = item.mixed_bs if item.mixed_bs is not None else (item.paid_bs or ZERO) - retained
                usd_binance = usd if dollars else usd - net_bs / rate + net_bs / parallel
                totals["binance"] += usd_binance
                totals["loss"] += usd - usd_binance  # pérdida conocida: solo cobros con tasa Binance
                row.update(binance_rate=parallel, usd_binance=usd_binance)
                if has_binance:
                    row.update(margin_binance=totals["binance"] - totals["cost"],
                               margin_binance_pct=ratio(totals["binance"] - totals["cost"], totals["binance"] - totals["tax"]))
        rows.append(row)
    paid = [row for row in rows if "usd_bcv" in row]
    expected = price - tax - cost - commission
    overdue = sum(1 for row in rows if row["overdue"])
    pending_usd = sum((row["amount_usd"] for row in rows if "usd_bcv" not in row), ZERO)
    summary = {
        "commission_withheld": withheld_usd, "surplus_bs": surplus_bs,
        "price": price, "tax": tax, "cost": cost, "commission": commission, "expected_margin": expected,
        "expected_margin_pct": ratio(expected, price - tax), "total_usd": total_usd, "total_bs": (price * base_rate).quantize(CENT),
        "pending_usd": pending_usd, "paid_installments": len(paid), "installments": len(rows), "complete": len(paid) == len(rows),
        "overdue_installments": overdue, "status": "paid" if len(paid) == len(rows) else "overdue" if overdue else "current",
        "collected_usd_bcv": totals["bcv"], "shortfall_usd": totals["shortfall"],
        "exchange_loss_binance": totals["loss"], "binance_complete": has_binance,
    }
    if paid:
        # Margen al cierre de lo cobrado: costo y comisión de las cuotas cobradas.
        summary["margin_bcv"] = totals["bcv"] - totals["cost"]
        summary["margin_bcv_pct"] = ratio(summary["margin_bcv"], totals["bcv"] - totals["tax"])
        summary["rate_change_bcv"] = paid[-1]["bcv_rate"] / base_rate - 1
        if has_binance:
            summary["collected_usd_binance"] = totals["binance"]
            summary["margin_binance"] = totals["binance"] - totals["cost"]
            summary["margin_binance_pct"] = ratio(summary["margin_binance"], totals["binance"] - totals["tax"])
        if summary["complete"]:
            summary["lost_bcv"] = expected - summary["margin_bcv"]
            summary["lost_bcv_pct"] = ratio(summary["lost_bcv"], expected)
            if has_binance:
                summary["lost_binance"] = expected - summary["margin_binance"]
                summary["lost_binance_pct"] = ratio(summary["lost_binance"], expected)
    sale_binance = binance(sale_date)
    if sale_binance:
        summary["gap_loss_binance"] = price - price * base_rate / sale_binance
        if paid and paid[-1].get("binance_rate"):
            summary["rate_change_binance"] = paid[-1]["binance_rate"] / sale_binance - 1
    return {"summary": summary, "installments": rows}


def check_level(provider, level: str | None, count: int | None):
    """Las cuotas deben ser de las que admite el nivel. Un nivel renombrado o borrado obliga a revisar la venta."""
    if level is None:
        return
    match = next((item for item in provider.levels or [] if item["name"].strip().lower() == level.strip().lower()), None)
    if match is None:
        raise ValueError(f"El nivel «{level}» ya no existe en {provider.name}. Elige el nivel otra vez.")
    if (count or provider.installments) not in match["installments"]:
        options = ", ".join(str(value) for value in match["installments"])
        raise ValueError(f"El nivel «{match['name']}» de {provider.name} admite {options} cuotas, no {count or provider.installments}.")


async def create_financed_sale(db, tenant_id, provider, customer_name: str, reference: str | None, sale_date: date,
                               lines: list[dict], base_rate: Decimal, down_pct: Decimal | None = None,
                               count: int | None = None, interval: int | None = None, total: Decimal | None = None,
                               down: Decimal | None = None, level: str | None = None, provider_ref: str | None = None):
    """Guarda la venta financiada con sus líneas y su calendario de cuotas en Bs. No hace commit."""
    from app.models import FinancedInstallment, FinancedSale, FinancedSaleLine

    # El calendario sale del total de la nota de entrega (ya redondeado), no de la suma bruta de las líneas.
    price = total if total is not None else sum((line["quantity"] * line["unit_price"] for line in lines), ZERO)
    if price.quantize(CENT, ROUND_HALF_UP) < CENT:  # mismo redondeo que el calendario: $0,005 es un céntimo
        raise ValueError("El precio total debe ser de al menos un céntimo.")
    check_level(provider, level, count)
    if price * base_rate >= Decimal("1e15"):  # cuotas en Bs en Numeric(20, 4): se rechaza antes de guardar
        raise ValueError("El total de la venta está fuera del rango permitido.")
    sale = FinancedSale(tenant_id=tenant_id, provider_id=provider.id, customer_name=customer_name, reference=reference,
                        sale_date=sale_date, commission_pct=provider.commission_pct, base_rate=base_rate,
                        level=level, provider_ref=provider_ref)
    db.add(sale)
    await db.flush()
    db.add_all(FinancedSaleLine(sale_id=sale.id, **line) for line in lines)
    plan = schedule(price, base_rate, sale_date, provider.down_payment_pct if down_pct is None else down_pct,
                    count or provider.installments, interval or provider.interval_days, down)
    db.add_all(FinancedInstallment(sale_id=sale.id, number=item.number, due_date=item.due_date,
                                   amount_usd=item.amount_usd, amount_bs=item.amount_bs)
               for item in plan)
    return sale


if __name__ == "__main__":  # autoprueba: venta de $100 en 5 cuotas fijas en USD, cobradas en Bs a la tasa BCV del día
    D = Decimal
    bcv_rates = {date(2026, 11, 1): D("889.2553"), date(2026, 11, 11): D("901.6175"), date(2026, 11, 16): D("914.0218"),
                 date(2026, 11, 21): D("918.7662"), date(2026, 11, 26): D("924.3534")}
    binance_rates = {date(2026, 11, 1): D("1005.58"), date(2026, 11, 11): D("1079.18"), date(2026, 11, 16): D("1065.93"),
                     date(2026, 11, 21): D("1087.2"), date(2026, 11, 26): D("1106.14")}
    sale = date(2026, 11, 1)
    plan = schedule(D(100), bcv_rates[sale], sale, D(0), 5, 5)
    assert len(plan) == 5 and all(item.amount_usd == 20 for item in plan) and plan[0].amount_bs == D("17785.11")
    for item, paid in zip(plan, (11, 16, 21, 26, 26)):
        item.paid_date = date(2026, 11, paid)
        item.paid_bs = bs_due(item, bcv_rates.get, item.paid_date)
    assert plan[0].paid_bs == D("18032.35")  # 20 x 901,6175: el cliente paga más Bs si el BCV sube
    result = margin(D(100), D(70), D(0), bcv_rates[sale], sale, plan, bcv_rates.get, binance_rates.get, today=date(2026, 11, 30))
    s, r = result["summary"], result["installments"]
    q = lambda value: value.quantize(D("0.01"))  # noqa: E731
    assert q(r[0]["usd_bcv"]) == D("20.00") and q(s["margin_bcv"]) == D("30.00") and q(s["lost_bcv"]) == D("0.00")
    assert q(r[0]["usd_binance"]) == q(D("18032.35") / D("1079.18")) and s["status"] == "paid" and s["pending_usd"] == 0
    assert q(s["exchange_loss_binance"]) == q(s["collected_usd_bcv"] - s["collected_usd_binance"]) and s["exchange_loss_binance"] > 0
    assert q(s["gap_loss_binance"]) == D("11.57")
    # El Excel del cliente (cuotas fijas en Bs): con los Bs del día de la venta se reproducen sus cifras al céntimo.
    for item in plan:
        item.paid_bs = item.amount_bs
    excel = margin(D(100), D(70), D(0), bcv_rates[sale], sale, plan, bcv_rates.get, binance_rates.get, today=date(2026, 11, 30))["summary"]
    assert [q(excel[key]) for key in ("margin_bcv", "lost_bcv", "margin_binance", "lost_binance")] == [
        D("27.02"), D("2.98"), D("11.68"), D("18.32")]
    for item in plan:  # cobradas en divisas: no hay Bs que cambiar ni pérdida contra Binance
        item.currency = "USD"
    usd_paid = margin(D(100), D(70), D(0), bcv_rates[sale], sale, plan, bcv_rates.get, binance_rates.get, today=date(2026, 11, 30))["summary"]
    assert usd_paid["exchange_loss_binance"] == 0 and q(usd_paid["margin_binance"]) == D("30.00") and q(usd_paid["lost_binance"]) == 0
    for item in plan:
        item.currency = None
    fee = margin(D(100), D(70), D(5), bcv_rates[sale], sale, plan, bcv_rates.get, binance_rates.get, today=date(2026, 11, 30))
    assert q(fee["summary"]["margin_bcv"]) == q(fee["installments"][-1]["margin_bcv"]) == D("22.02")  # fila y resumen cuadran
    gap = {day: rate for day, rate in binance_rates.items() if day != date(2026, 11, 11)}
    hole = margin(D(100), D(70), D(0), bcv_rates[sale], sale, plan, bcv_rates.get, gap.get, today=date(2026, 11, 30))
    assert not hole["summary"]["binance_complete"] and "margin_binance" not in hole["installments"][1]
    first = D("17785.11") / D("901.6175") - D("17785.11") / D("1079.18")  # pérdida de la cuota sin tasa Binance
    assert q(hole["summary"]["exchange_loss_binance"]) == q(excel["exchange_loss_binance"] - first) > 0  # no cae a cero
    tiny = schedule(D("0.06"), D(900), sale, D(0), 10, 14)
    assert [item.amount_usd for item in tiny] == [D("0.01")] * 6 and all(item.amount_usd > 0 for item in tiny)
    assert [item.number for item in schedule(D(100), D(900), sale, D(100), 3, 14)] == [0]  # inicial del 100 %: sin cuotas en cero
    assert sum(item.amount_usd for item in schedule(D(100), D(900), sale, D(0), 3, 14)) == 100
    late = schedule(D(100), D(900), sale, D(40), 3, 14)
    assert [item.amount_usd for item in late] == [40, 20, 20, 20] and sum(item.amount_bs for item in late) == D(90000)
    status = margin(D(100), D(70), D(0), D(900), sale, late, bcv_rates.get, binance_rates.get, today=date(2026, 11, 20))["summary"]
    assert status["status"] == "overdue" and status["overdue_installments"] == 2 and status["pending_usd"] == 100
    cash = schedule(D(100), D(900), sale, D(50), 1, 14)
    cash[0].paid_date, cash[0].paid_bs, cash[0].paid_usd = sale, D(45000), D(50)  # inicial en efectivo USD
    cash_summary = margin(D(100), D(70), D(0), D(900), sale, cash, bcv_rates.get, binance_rates.get, today=sale)["summary"]
    assert q(cash_summary["collected_usd_bcv"]) == D(50) and q(cash_summary["collected_usd_binance"]) == D(50)  # sin pérdida cambiaria
    class P:  # financiadora mínima para probar los niveles
        name, installments = "Cashea", 3
        levels = [{"name": "Hoja", "down_payment_pct": 40, "installments": [3, 6]}]
    check_level(P, "hoja", 6)
    check_level(P, None, 5)
    class Empty(P):
        levels = []
    try:
        check_level(Empty, "Hoja", 3)  # el último nivel se borró: el borrador que lo usaba se revisa
        raise AssertionError("nivel borrado aceptado")
    except ValueError:
        pass
    for bad in [("Hoja", 4), ("Raíz", 3)]:
        try:
            check_level(P, *bad)
            raise AssertionError(bad)
        except ValueError:
            pass
    assert schedule(D("0.005"), D(1), sale, D(0), 1, 14)[0].amount_usd == D("0.01")
    approved = schedule(D(300), D(900), sale, D(60), 3, 14, down=D(120))  # inicial flexible: manda el monto aprobado
    assert [item.amount_usd for item in approved] == [120, 60, 60, 60]
    try:
        schedule(D(100), D(900), sale, D(0), 3, 14, down=D("100.01"))
        raise AssertionError("una inicial mayor que el total debe rechazarse")
    except ValueError:
        pass
    parts = split_deposit([D("20"), D("20"), D("10")], D("100"), D("4750"))
    assert [g for g, _ in parts] == [D("2000.00"), D("2000.00"), D("1000.00")]
    assert sum(w for _, w in parts) == D("250.00") and parts[0][1] == D("100.00") and parts[2][1] == D("50.00")
    odd = split_deposit([D("10"), D("10"), D("10")], D("100"), D("2999.99"))
    assert sum(w for _, w in odd) == D("0.01")  # el céntimo va a la última
    down = schedule(D(100), D(100), date(2026, 11, 1), D(40), 3, 14)  # inicial $40 + 3 × $20
    # comisión 5 % = $5, toda en las cuotas 1..3: la inicial no lleva comisión
    for item in down:
        if item.number:
            item.paid_date, item.paid_bs = date(2026, 11, 15), item.amount_usd * 100
            item.currency, item.withheld_bs, item.deposit_rate = "VES", D("100"), D("100")  # $1 real por cuota
        else:
            item.paid_date, item.paid_bs, item.currency = date(2026, 11, 1), D("4000"), "USD"
    real = margin(D(100), D(70), D(5), D(100), date(2026, 11, 1), down, lambda d: D(100), lambda d: D(100), today=date(2026, 11, 30))
    assert q(real["summary"]["commission_withheld"]) == D("3.00") and q(real["summary"]["margin_bcv"]) == D("27.00")
    for item in down:
        if item.number:
            item.withheld_bs = D("-50")  # sobrante: no sube el margen ni cuenta como comisión
    extra = margin(D(100), D(70), D(5), D(100), date(2026, 11, 1), down, lambda d: D(100), lambda d: D(110), today=date(2026, 11, 30))
    assert q(extra["summary"]["margin_bcv"]) == D("30.00") and extra["summary"]["surplus_bs"] == D("150")
    assert q(extra["summary"]["exchange_loss_binance"]) == q(D("6000") / 100 - D("6000") / 110)
    # Laptop de $560 + 16 % de IVA: el IVA se cobra en las cuotas, pero no es margen.
    laptop = schedule(D("649.60"), D(100), sale, D(40), 3, 14)
    for item in laptop:
        item.paid_date, item.paid_bs = sale, item.amount_usd * 100
    vat = margin(D("649.60"), D(415), D(4), D(100), sale, laptop, lambda d: D(100), lambda d: D(100), today=sale, tax=D("89.60"))["summary"]
    assert q(vat["expected_margin"]) == q(vat["margin_bcv"]) == q(vat["margin_binance"]) == D("119.02") and q(vat["lost_binance"]) == 0
    assert q(vat["expected_margin_pct"] * 100) == q(vat["margin_bcv_pct"] * 100) == D("21.25") and vat["price"] == D("649.60")
    print("ok")
