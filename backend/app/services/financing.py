"""Margen de una venta financiada cobrada en Bs: cada cuota se vuelve a USD con la tasa del día de cobro."""
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

ZERO = Decimal(0)
Rate = Callable[[date], Decimal | None]


@dataclass
class Installment:
    number: int
    due_date: date
    amount_bs: Decimal
    paid_date: date | None = None
    paid_bs: Decimal | None = None


def schedule(price: Decimal, base_rate: Decimal, sale_date: date, down_pct: Decimal, count: int, interval: int) -> list[Installment]:
    """Inicial (cuota 0) el día de la venta y cuotas iguales en Bs cada `interval` días."""
    total_bs = price * base_rate
    down = (total_bs * down_pct / 100).quantize(Decimal("0.01"))
    rest = total_bs - down
    each = (rest / count).quantize(Decimal("0.01"))
    items = [Installment(0, sale_date, down)] if down > 0 else []
    for number in range(1, count + 1):
        amount = rest - each * (count - 1) if number == count else each  # la última absorbe el redondeo
        items.append(Installment(number, sale_date + timedelta(days=interval * number), amount))
    return items


def ratio(part: Decimal, whole: Decimal) -> Decimal | None:
    return part / whole if whole else None


def margin(price: Decimal, cost: Decimal, commission_pct: Decimal, base_rate: Decimal, sale_date: date,
           installments: list[Installment], bcv: Rate, binance: Rate) -> dict:
    total_bs = sum((item.amount_bs for item in installments), ZERO)
    commission = price * commission_pct / 100
    rows, totals = [], {"bcv": ZERO, "binance": ZERO, "cost": ZERO, "differential": ZERO}
    has_binance = True
    for item in sorted(installments, key=lambda value: (value.number, value.due_date)):
        share = item.amount_bs / total_bs if total_bs else ZERO
        row = {"number": item.number, "due_date": item.due_date, "amount_bs": item.amount_bs,
               "paid_date": item.paid_date, "paid_bs": item.paid_bs, "expected_usd": price * share}
        if item.paid_date is not None and item.paid_bs is not None:
            rate, parallel = bcv(item.paid_date), binance(item.paid_date)
            if rate is None:
                raise ValueError(f"Falta la tasa BCV del {item.paid_date:%d/%m/%Y}.")
            usd = item.paid_bs / rate
            totals["bcv"] += usd
            totals["cost"] += cost * share
            totals["differential"] += row["expected_usd"] * item.paid_bs / item.amount_bs - usd
            row.update(bcv_rate=rate, usd_bcv=usd, differential=row["expected_usd"] - usd,
                       margin_bcv=totals["bcv"] - totals["cost"], margin_bcv_pct=ratio(totals["bcv"] - totals["cost"], totals["bcv"]))
            if parallel is None:
                has_binance = False
            else:
                totals["binance"] += item.paid_bs / parallel
                row.update(binance_rate=parallel, usd_binance=item.paid_bs / parallel,
                           margin_binance=totals["binance"] - totals["cost"],
                           margin_binance_pct=ratio(totals["binance"] - totals["cost"], totals["binance"]))
        rows.append(row)
    paid = [row for row in rows if "usd_bcv" in row]
    expected = price - cost - commission
    summary = {
        "price": price, "cost": cost, "commission": commission, "expected_margin": expected,
        "expected_margin_pct": ratio(expected, price), "total_bs": total_bs,
        "collected_bs": sum((row["paid_bs"] for row in paid), ZERO), "pending_bs": total_bs - sum((row["paid_bs"] for row in paid), ZERO),
        "paid_installments": len(paid), "installments": len(rows), "complete": len(paid) == len(rows),
        "collected_usd_bcv": totals["bcv"], "exchange_loss_bcv": totals["differential"],
    }
    if paid:
        # Margen al cierre de lo cobrado: costo y comisión proporcionales a lo cobrado.
        collected_share = summary["collected_bs"] / total_bs
        summary["margin_bcv"] = totals["bcv"] - totals["cost"] - commission * collected_share
        summary["margin_bcv_pct"] = ratio(summary["margin_bcv"], totals["bcv"])
        summary["rate_change_bcv"] = paid[-1]["bcv_rate"] / base_rate - 1
        if has_binance:
            summary["collected_usd_binance"] = totals["binance"]
            summary["margin_binance"] = totals["binance"] - totals["cost"] - commission * collected_share
            summary["margin_binance_pct"] = ratio(summary["margin_binance"], totals["binance"])
        if summary["complete"]:
            summary["lost_bcv"] = expected - summary["margin_bcv"]
            summary["lost_bcv_pct"] = ratio(summary["lost_bcv"], expected)
            if has_binance:
                summary["lost_binance"] = expected - summary["margin_binance"]
                summary["lost_binance_pct"] = ratio(summary["lost_binance"], expected)
    sale_binance = binance(sale_date)
    if sale_binance:
        summary["gap_loss_binance"] = price - total_bs / sale_binance
        if paid:
            summary["rate_change_binance"] = paid[-1].get("binance_rate", sale_binance) / sale_binance - 1
    return {"summary": summary, "installments": rows}


async def create_financed_sale(db, tenant_id, provider, customer_name: str, reference: str | None, sale_date: date,
                               lines: list[dict], base_rate: Decimal, down_pct: Decimal | None = None,
                               count: int | None = None, interval: int | None = None):
    """Guarda la venta financiada con sus líneas y su calendario de cuotas en Bs. No hace commit."""
    from app.models import FinancedInstallment, FinancedSale, FinancedSaleLine

    price = sum((line["quantity"] * line["unit_price"] for line in lines), ZERO)
    if price <= 0:
        raise ValueError("El precio total debe ser mayor que cero.")
    sale = FinancedSale(tenant_id=tenant_id, provider_id=provider.id, customer_name=customer_name, reference=reference,
                        sale_date=sale_date, commission_pct=provider.commission_pct, base_rate=base_rate)
    db.add(sale)
    await db.flush()
    db.add_all(FinancedSaleLine(sale_id=sale.id, **line) for line in lines)
    plan = schedule(price, base_rate, sale_date, provider.down_payment_pct if down_pct is None else down_pct,
                    count or provider.installments, interval or provider.interval_days)
    db.add_all(FinancedInstallment(sale_id=sale.id, number=item.number, due_date=item.due_date, amount_bs=item.amount_bs)
               for item in plan)
    return sale


if __name__ == "__main__":  # autoprueba con Diferencial_Cambiario_Venta_Cashea_100USD.xlsx
    D = Decimal
    bcv_rates = {date(2026, 11, 1): D("889.2553"), date(2026, 11, 11): D("901.6175"), date(2026, 11, 16): D("914.0218"),
                 date(2026, 11, 21): D("918.7662"), date(2026, 11, 26): D("924.3534")}
    binance_rates = {date(2026, 11, 1): D("1005.58"), date(2026, 11, 11): D("1079.18"), date(2026, 11, 16): D("1065.93"),
                     date(2026, 11, 21): D("1087.2"), date(2026, 11, 26): D("1106.14")}
    sale = date(2026, 11, 1)
    plan = schedule(D(100), bcv_rates[sale], sale, D(0), 5, 5)
    assert len(plan) == 5 and plan[0].amount_bs == D("17785.11") and sum(item.amount_bs for item in plan) == D("88925.53")
    for item, paid in zip(plan, (11, 16, 21, 26, 26)):
        item.paid_date, item.paid_bs = date(2026, 11, paid), item.amount_bs
    result = margin(D(100), D(70), D(0), bcv_rates[sale], sale, plan, bcv_rates.get, binance_rates.get)
    s, r = result["summary"], result["installments"]
    q = lambda value: value.quantize(D("0.01"))  # noqa: E731
    assert q(r[0]["usd_bcv"]) == D("19.73") and q(r[0]["differential"]) == D("0.27") and q(r[0]["margin_bcv"]) == D("5.73")
    assert q(r[0]["usd_binance"]) == D("16.48") and q(r[0]["margin_binance"]) == D("2.48")
    assert q(s["collected_usd_bcv"]) == D("97.02") and q(s["margin_bcv"]) == D("27.02") and q(s["lost_bcv"]) == D("2.98")
    assert q(s["collected_usd_binance"]) == D("81.68") and q(s["margin_binance"]) == D("11.68") and q(s["lost_binance"]) == D("18.32")
    assert q(100 * s["margin_bcv_pct"]) == D("27.85") and q(100 * s["lost_binance_pct"]) == D("61.06")
    assert q(s["gap_loss_binance"]) == D("11.57") and q(100 * s["rate_change_bcv"]) == D("3.95") and q(100 * s["rate_change_binance"]) == D("10.00")
    with_down = schedule(D(100), D(900), sale, D(40), 3, 14)
    assert [item.number for item in with_down] == [0, 1, 2, 3] and sum(item.amount_bs for item in with_down) == D(90000)
    print("ok")
