from calendar import monthrange
from collections import defaultdict
from datetime import date
from decimal import Decimal as D, ROUND_HALF_UP

from app.services.excel_import import key


def money(n):
    return n.quantize(D("0.01"), ROUND_HALF_UP)


def first_day(cutoff):
    year = cutoff.year - 1
    return date(year, cutoff.month, min(cutoff.day, monthrange(year, cutoff.month)[1]))


def sales(rows, cutoff, errors):
    grouped = {}
    ids = set()
    common = "Documento Fecha Hora Cliente Almacen Canal Vendedor Moneda Tasa Estado Original Financiada SaldoUSD".split()
    for i, line in rows["Ventas"]:
        where = f"Ventas · fila {i}"
        sale = line["Venta"]
        header = {k: line[k] for k in common}
        item = grouped.setdefault(sale, (where, {**header, "lines": [], "total": D(0), "cost": D(0)}))[1]
        if any(item[k] != v for k, v in header.items()):
            errors.append(f"{where}: datos de cabecera distintos para {sale}.")
        if (sale, line["Linea"]) in ids:
            errors.append(f"{where}: ID de línea duplicado.")
        ids.add((sale, line["Linea"]))
        if not first_day(cutoff) <= date.fromisoformat(line["Fecha"]) <= cutoff:
            errors.append(f"{where}: fuera de los 12 meses al corte.")
        gross = D(line["Cantidad"]) * D(line["Precio"])
        if D(line["Descuento"]) > gross:
            errors.append(f"{where}: descuento superior al importe.")
        item["total"] += gross - D(line["Descuento"]) + D(line["Impuesto"])
        item["cost"] += D(line["Cantidad"]) * D(line["Costo"])
        item["lines"].append(line)
    for sale, (where, item) in grouped.items():
        rate = D(item["Tasa"]) if item["Moneda"] == "VES" else D(1)
        for label, field in (("TotalUSD", "total"), ("CostoUSD", "cost")):
            item[label] = str(money(item[field] / rate))
            item[field] = str(money(item[field]))
        item["lines"].sort(key=lambda line: line["Linea"])
        if D(item["SaldoUSD"]) > D(item["TotalUSD"]):
            errors.append(f"{where}: saldo superior al total.")
        if item["Estado"] == "VENTA":
            if item["Original"]:
                errors.append(f"{where}: la venta no lleva Original.")
        elif not item["Original"] or D(item["SaldoUSD"]) or item["Financiada"] != "NO":
            errors.append(f"{where}: indica Original, saldo 0 y Financiada NO para el ajuste.")
    return grouped


def financing(rows, cutoff, errors):
    grouped, deposits = {}, {}
    used = defaultdict(lambda: [D(0), D(0)])
    numbers = defaultdict(set)
    for i, row in rows["Condiciones"]:
        where = f"Condiciones · fila {i}"
        sale = row["Venta"]
        if sale in grouped:
            errors.append(f"{where}: venta duplicada.")
        issued = date.fromisoformat(row["Fecha"])
        if issued > cutoff or (issued < first_day(cutoff) and not D(row["SaldoUSD"])):
            errors.append(f"{where}: fecha fuera del período o venta antigua sin saldo.")
        if (D(row["ComisionPct"]) > 100 or D(row["BaseUSD"]) > D(row["TotalUSD"])
                or len(row["Nivel"] or "") > 60 or D(row["InicialUSD"]) >= D(row["TotalUSD"])):
            errors.append(f"{where}: revisa nivel, inicial, comisión y base.")
        grouped[sale] = (where, {**row, "quotas": [], "deposits": {}})
    for i, row in rows["Liquidaciones"]:
        ref = row["Deposito"]
        if ref in deposits:
            errors.append(f"Liquidaciones · fila {i}: depósito duplicado.")
        deposits[ref] = (i, row)
    for i, q in rows["Cuotas"]:
        where = f"Cuotas · fila {i}"
        sale, num, ref = q["Venta"], int(q["Numero"]), q["Deposito"]
        if sale not in grouped:
            errors.append(f"{where}: faltan condiciones para {sale}.")
            continue
        item = grouped[sale][1]
        if num in numbers[sale]:
            errors.append(f"{where}: cuota duplicada.")
        numbers[sale].add(num)
        item["quotas"].append(q)
        if q["Vencimiento"] < item["Fecha"] or (not num and q["Vencimiento"] != item["Fecha"]):
            errors.append(f"{where}: vencimiento inválido.")
        if D(q["ImporteUSD"]) * D(item["Tasa"]) >= 10**16:
            errors.append(f"{where}: importe en Bs fuera de rango.")
        paid = q["FechaCobro"]
        details = [q[k] for k in ("Moneda", "Cobrado", "TasaCobro", "Referencia")]
        if not paid:
            if any(details) or ref or q["Retenido"] is not None:
                errors.append(f"{where}: falta fecha de cobro.")
            continue
        if not all(details) or not item["Fecha"] <= paid <= cutoff.isoformat():
            errors.append(f"{where}: cobro incompleto o fuera del corte.")
            continue
        rate = D(q["TasaCobro"]) if q["Moneda"] == "VES" else D(1)
        gross = D(q["Cobrado"])
        if abs(gross - money(D(q["ImporteUSD"]) * rate)) > D("0.01"):
            errors.append(f"{where}: cobro bruto distinto al importe de la cuota a su tasa.")
        withheld = D(q["Retenido"] or 0)
        if withheld > gross or (q["Moneda"] == "USD" and gross * D(q["TasaCobro"]) >= 10**16):
            errors.append(f"{where}: importe o retención fuera de rango.")
        if not ref:
            if withheld:
                errors.append(f"{where}: retención sin depósito.")
            continue
        if not num or ref not in deposits:
            errors.append(f"{where}: depósito desconocido o aplicado a la inicial.")
            continue
        dep = deposits[ref][1]
        if (key(dep["Financiadora"]) != key(item["Financiadora"]) or dep["Fecha"] != paid
                or dep["Moneda"] != q["Moneda"] or dep["Tasa"] != q["TasaCobro"]):
            errors.append(f"{where}: datos distintos a la liquidación {ref}.")
        used[ref][0] += gross
        used[ref][1] += withheld
        item["deposits"][ref] = dep
    for ref, (i, dep) in deposits.items():
        gross, retained = used[ref]
        if not gross or retained != D(dep["Retenido"]) or gross - retained != D(dep["Neto"]):
            errors.append(f"Liquidaciones · fila {i}: {ref} no cuadra con el bruto, neto y retenciones.")
    for sale, (where, item) in grouped.items():
        quotas = item["quotas"]
        quotas.sort(key=lambda q: int(q["Numero"]))
        initial = D(item["InicialUSD"])
        start = 0 if initial else 1
        if not quotas or numbers[sale] != set(range(start, start + len(quotas))):
            errors.append(f"{where}: revisa la secuencia de cuotas desde {start}.")
        if initial and (not quotas or D(quotas[0]["ImporteUSD"]) != initial):
            errors.append(f"{where}: inicial distinta de la cuota 0.")
        if sum(D(q["ImporteUSD"]) for q in quotas) != D(item["TotalUSD"]):
            errors.append(f"{where}: el calendario no suma el total.")
        if sum(D(q["ImporteUSD"]) for q in quotas if not q["FechaCobro"]) != D(item["SaldoUSD"]):
            errors.append(f"{where}: el saldo no coincide con las cuotas pendientes.")
    return grouped
