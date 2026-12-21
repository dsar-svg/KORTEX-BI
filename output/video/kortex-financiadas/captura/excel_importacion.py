"""Arma los dos Excel (plantilla KÓRTEX v1) para la escena «importar ventas financiadas anteriores».
Tres ventas de Cashea anteriores al corte del 18/12/2026, con inicial y cuotas cobradas o pendientes.
Uso, desde backend: python ../output/video/kortex-financiadas/captura/excel_importacion.py"""
import math, pathlib, sys
from datetime import date, timedelta
from io import BytesIO

sys.path.insert(0, str(pathlib.Path.cwd()))
from openpyxl import load_workbook  # noqa: E402
from app.services.history_excel import template  # noqa: E402

out = pathlib.Path(__file__).parent / "excel"
out.mkdir(exist_ok=True)
CUTOFF = date(2026, 12, 18)
REAL = {date(2026, 12, 9): 937.35, date(2026, 12, 10): 938.40, date(2026, 12, 11): 939.32, date(2026, 12, 15): 939.56,
        date(2026, 12, 16): 939.76, date(2026, 12, 17): 939.92, date(2026, 12, 18): 940.77}


def bcv(day):  # misma serie ilustrativa que sembrar_video.py; tasa vigente del último día hábil
    while day.weekday() > 4:
        day -= timedelta(days=1)
    return REAL.get(day) or round(937.35 * math.exp(0.00423 * (day - date(2026, 12, 9)).days), 4)


def f(day):
    return day.strftime("%d/%m/%Y")


# id, documento, cliente, SKU, producto, día, precio, costo
SALES = [("IMP-01", "NE-0871", "Rosa Medina", "H1-05-1", 180, 118, date(2026, 11, 20)),
         ("IMP-02", "NE-0894", "Jorge Blanco", "H1-09-1", 240, 160, date(2026, 11, 27)),
         ("IMP-03", "NE-0912", "Elena Paredes", "H1-02-1", 120, 79, date(2026, 12, 4))]
ventas, conds, cuotas = [], [], []
for sid, doc, client, sku, price, cost, day in SALES:
    rate, down = bcv(day), price * 0.4
    each = (price - down) / 3
    rows = [(0, day, down)] + [(n, day + timedelta(days=14 * n), each) for n in (1, 2, 3)]
    pending = sum(amount for _, due, amount in rows if due > CUTOFF)
    ventas.append((sid, "1", doc, f(day), "10:00", client, sku, "Principal", "DETAL", "Caja", 1, price, cost, 0, 0, "USD", rate,
                   "VENTA", None, "SI", pending))
    conds.append((sid, doc, f(day), client, "Cashea", "CA-" + doc[3:], "Nivel 3 · Hoja", price, cost, rate, down, 4, price, pending))
    for n, due, amount in rows:
        if due > CUTOFF:
            cuotas.append((sid, n, f(due), amount))
        elif n == 0:
            cuotas.append((sid, 0, f(due), amount, f(due), "USD", amount, rate, "INI-" + sid))
        else:
            r = bcv(due)
            cuotas.append((sid, n, f(due), amount, f(due), "VES", round(amount * r, 2), r, f"PM-{sid}-{n}"))

for kind, sheets in (("historicas", {"Ventas": ventas}), ("financiadas", {"Condiciones": conds, "Cuotas": cuotas})):
    book = load_workbook(BytesIO(template(kind)))
    for title, rows in sheets.items():
        for row in rows:
            book[title].append(row)
    book.save(out / f"ventas-{kind}.xlsx")
    print(out / f"ventas-{kind}.xlsx")
