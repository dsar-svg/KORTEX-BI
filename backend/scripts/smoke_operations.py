"""Prueba de punta a punta de los módulos de Operación contra una API local con datos de demostración.

Uso (con la API corriendo y DEMO_ENABLED en una base de prueba):
    python scripts/smoke_operations.py
Variables: KORTEX_API (por defecto http://localhost:3000/api, con el frontend corriendo), KORTEX_EMAIL, KORTEX_PASSWORD.
Crea sus propios productos y clientes con un sufijo único, así se puede repetir sin limpiar la base.
"""
import os
import sys
import uuid
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from io import BytesIO

import httpx
from openpyxl import Workbook

API = os.environ.get("KORTEX_API", "http://localhost:3000/api")  # el proxy de Next maneja la cookie de sesión
RUN = uuid.uuid4().hex[:6].upper()
TODAY = date.today().isoformat()
failures: list[str] = []
c = httpx.Client(base_url=API, timeout=120)


def check(label: str, condition: bool, detail=""):
    print(("  ok  " if condition else "  FALLA ") + label + ("" if condition else f" → {detail}"))
    if not condition:
        failures.append(label)


def ok(response: httpx.Response, label: str):
    check(label, response.is_success, f"{response.status_code} {response.text[:200]}")
    return response.json() if response.is_success and response.content else {}


def refused(response: httpx.Response, label: str):
    check(label, response.status_code in (404, 409, 422), f"{response.status_code} {response.text[:200]}")


def xlsx(rows):
    book = Workbook()
    for row in rows:
        book.active.append(row)
    out = BytesIO()
    book.save(out)
    return out.getvalue()


def stock(product_id):
    return next(item for item in c.get("/almacen/productos").json() if item["id"] == product_id)["stock"]


def doc(document_id):
    return c.get(f"/facturacion/documentos/{document_id}").json()


ok(c.post("/auth/login", json={"email": os.environ.get("KORTEX_EMAIL", "direccion@demo.kortex.invalid"),
                               "password": os.environ.get("KORTEX_PASSWORD", "Demo1234!")}), "login")

print("Almacén")
# Los almacenes de prueba se reutilizan entre corridas para no llenar la base de columnas.
stores = {item["name"]: item["id"] for item in c.get("/almacen/almacenes").json()}
MAYOR, DETAL = "Prueba mayor", "Prueba detal"
mayor = stores.get(MAYOR) or ok(c.post("/almacen/almacenes", json={"name": MAYOR, "channel": "wholesale"}), "crear almacén al mayor")["id"]
detal = stores.get(DETAL) or ok(c.post("/almacen/almacenes", json={"name": DETAL, "channel": "retail"}), "crear almacén al detal")["id"]
refused(c.post("/almacen/almacenes", json={"name": MAYOR}), "almacén duplicado rechazado")
product = ok(c.post("/almacen/productos", json={"sku": f"S-{RUN}", "name": f"Producto {RUN}", "unit_cost": 10, "price": 20,
                                                "wholesale_price": 16, "tax_rate": 16}), "crear producto")
pid = product["id"]
refused(c.post("/almacen/productos", json={"sku": f"S-{RUN}", "name": "x", "unit_cost": 1, "price": 1}), "SKU duplicado rechazado")
ok(c.post("/almacen/ajustes", json={"product_id": pid, "warehouse_id": mayor, "kind": "entry", "quantity": 10, "unit_cost": 12}), "ingreso 10 a $12")
cost = next(item for item in c.get("/almacen/productos").json() if item["id"] == pid).get("unit_cost")
check("costo promedio con existencia cero = costo del ingreso", cost == 12, cost)
ok(c.post("/almacen/ajustes", json={"product_id": pid, "warehouse_id": mayor, "kind": "entry", "quantity": 10, "unit_cost": 14}), "ingreso 10 a $14")
cost = next(item for item in c.get("/almacen/productos").json() if item["id"] == pid).get("unit_cost")
check("costo promedio (10×12 + 10×14) / 20 = 13", cost == 13, cost)
ok(c.post("/almacen/ajustes", json={"product_id": pid, "warehouse_id": mayor, "kind": "exit", "quantity": 2, "note": "merma"}), "egreso 2")
ok(c.post("/almacen/ajustes", json={"product_id": pid, "warehouse_id": mayor, "kind": "adjustment", "quantity": -1}), "ajuste −1")
refused(c.post("/almacen/ajustes", json={"product_id": pid, "warehouse_id": mayor, "kind": "exit", "quantity": 500}), "egreso mayor que la existencia")
refused(c.post("/almacen/ajustes", json={"product_id": pid, "warehouse_id": mayor, "kind": "entry", "quantity": -1}), "ingreso negativo rechazado")
ok(c.post("/almacen/traslados", json={"product_id": pid, "from_warehouse_id": mayor, "to_warehouse_id": detal, "quantity": 5}), "traslado 5 al detal")
refused(c.post("/almacen/traslados", json={"product_id": pid, "from_warehouse_id": mayor, "to_warehouse_id": mayor, "quantity": 1}), "traslado al mismo almacén")
check("existencia 12 mayor / 5 detal", stock(pid) == {MAYOR: 12, DETAL: 5}, stock(pid))
moves = c.get(f"/almacen/movimientos?product_id={pid}").json()
check("6 movimientos registrados", len(moves) == 6, len(moves))

print("Clientes")
retail = ok(c.post("/facturacion/clientes", json={"name": f"Detal {RUN}"}), "crear cliente al detal")
wholesale = ok(c.post("/facturacion/clientes", json={"name": f"Mayor {RUN}", "tax_id": f"J-{RUN}", "price_list": "wholesale",
                                                     "credit_limit": 100, "credit_days": 15}), "crear cliente al mayor con crédito")
refused(c.post("/facturacion/clientes", json={"name": f"Detal {RUN}"}), "cliente duplicado rechazado")
card = ok(c.get(f"/facturacion/clientes/{wholesale['id']}"), "ficha del cliente")
check("ficha sin deuda y crédito disponible 100", card.get("balance") == 0 and card.get("available_credit") == 100, card)

print("Facturación: cotización → pedido → salida → entrega")
quote = ok(c.post("/facturacion/documentos", json={"kind": "quote", "customer_id": wholesale["id"], "warehouse_id": mayor, "doc_date": TODAY,
                                                   "payment_method": "credit", "lines": [{"product_id": pid, "quantity": 3, "unit_price": 16}]}), "crear cotización")
q = doc(quote["id"])
check("total cotización 3×16 + IVA 16 % = 55,68", q["total"] == 55.68, q.get("total"))
refused(c.post(f"/facturacion/documentos/{quote['id']}/convertir", json={"kind": "dispatch"}), "cotización no genera nota de salida")
order = ok(c.post(f"/facturacion/documentos/{quote['id']}/convertir", json={"kind": "order"}), "cotización → pedido")
refused(c.post(f"/facturacion/documentos/{quote['id']}/convertir", json={"kind": "order"}), "segundo pedido de la misma cotización rechazado")
dispatch = ok(c.post(f"/facturacion/documentos/{order['id']}/convertir", json={"kind": "dispatch"}), "pedido → nota de salida")
ok(c.post(f"/facturacion/documentos/{dispatch['id']}/confirmar"), "confirmar nota de salida")
check("la salida descuenta 3", stock(pid)[MAYOR] == 9, stock(pid))
invoice = ok(c.post(f"/facturacion/documentos/{dispatch['id']}/convertir", json={"kind": "invoice"}), "salida → nota de entrega")
ok(c.post(f"/facturacion/documentos/{invoice['id']}/confirmar"), "confirmar nota de entrega a crédito")
check("la entrega no vuelve a descontar", stock(pid)[MAYOR] == 9, stock(pid))
inv = doc(invoice["id"])
check("vence a los 15 días de crédito", inv["due_date"] == (date.today() + timedelta(days=15)).isoformat(), inv["due_date"])
refused(c.post(f"/facturacion/documentos/{dispatch['id']}/anular"), "no se anula la salida con una entrega vigente")

refused(c.post("/facturacion/documentos", json={"kind": "invoice", "customer_id": wholesale["id"], "warehouse_id": mayor, "doc_date": TODAY,
                                               "due_date": (date.today() - timedelta(days=1)).isoformat(), "payment_method": "credit",
                                               "lines": [{"product_id": pid, "quantity": 1, "unit_price": 16}]}), "vencimiento antes de la fecha rechazado")
summary = c.get("/migracion/resumen").json()
check("resumen de primeros pasos", summary.get("rate_today") is not None and summary.get("sales", 0) > 0, summary)

print("Límite de crédito")
big = ok(c.post("/facturacion/documentos", json={"kind": "invoice", "customer_id": wholesale["id"], "warehouse_id": mayor, "doc_date": TODAY,
                                                 "payment_method": "credit", "lines": [{"product_id": pid, "quantity": 3, "unit_price": 16}]}), "nota que pasa el límite")
refused(c.post(f"/facturacion/documentos/{big['id']}/confirmar"), "no confirma por encima del límite")
check("la nota rechazada no movió inventario", stock(pid)[MAYOR] == 9, stock(pid))

print("Cuentas por cobrar")
summary = c.get("/cxc/resumen").json()
row = next((item for item in summary["invoices"] if item["id"] == invoice["id"]), None)
check("la entrega aparece por cobrar con saldo 55,68", row is not None and row["balance"] == 55.68, row)
rate = c.get("/facturacion/tasa").json()["bcv"]
pay = ok(c.post("/cxc/cobros", json={"customer_id": wholesale["id"], "paid_date": TODAY, "currency": "USD", "amount": 20, "exchange_rate": rate,
                                     "method": "Zelle", "bank": "Bank of America", "reference": RUN}), "cobro parcial $20")
row = next((item for item in c.get("/cxc/resumen").json()["invoices"] if item["id"] == invoice["id"]), None)
check("saldo baja a 35,68", row is not None and row["balance"] == 35.68, row)
ok(c.post(f"/cxc/cobros/{pay['id']}/anular"), "anular cobro")
row = next((item for item in c.get("/cxc/resumen").json()["invoices"] if item["id"] == invoice["id"]), None)
check("al anular vuelve a 55,68", row is not None and row["balance"] == 55.68, row)
bs = round(55.68 * rate, 2)
ok(c.post("/cxc/cobros", json={"customer_id": wholesale["id"], "paid_date": TODAY, "currency": "VES", "amount": bs, "exchange_rate": rate,
                               "method": "Pago móvil", "bank": "Banesco", "reference": RUN}), "cobro total en Bs")
check("la nota queda saldada", all(item["id"] != invoice["id"] for item in c.get("/cxc/resumen").json()["invoices"]))
statement = ok(c.get(f"/cxc/clientes/{wholesale['id']}"), "estado de cuenta")
check("estado de cuenta en cero", abs(statement.get("balance", 1)) < 0.01, statement.get("balance"))

print("Contado y anulación")
cash = ok(c.post("/facturacion/documentos", json={"kind": "invoice", "customer_id": retail["id"], "warehouse_id": detal, "doc_date": TODAY,
                                                  "payment_method": "cash", "lines": [{"product_id": pid, "quantity": 1, "unit_price": 20}]}), "nota de contado")
ok(c.post(f"/facturacion/documentos/{cash['id']}/confirmar"), "confirmar contado")
check("contado no queda por cobrar", all(item["id"] != cash["id"] for item in c.get("/cxc/resumen").json()["invoices"]))
check("contado descuenta del detal", stock(pid)[DETAL] == 4, stock(pid))
ok(c.post(f"/facturacion/documentos/{cash['id']}/anular"), "anular nota de contado")
check("al anular devuelve la existencia", stock(pid)[DETAL] == 5, stock(pid))

print("Venta rápida")
quick = ok(c.post("/facturacion/venta-rapida", json={"warehouse_id": detal, "lines": [{"product_id": pid, "quantity": 2}], "currency": "USD",
                                                     "method": "Efectivo USD"}), "venta rápida de contado")
check("payload anterior en USD sin IGTF automático", quick.get("total") == 46.40, quick.get("total"))
refused(c.post("/facturacion/venta-rapida", json={"warehouse_id": detal, "lines": [{"product_id": pid, "quantity": 99}], "method": "Efectivo USD"}),
        "venta rápida sin existencia")
refused(c.post("/facturacion/venta-rapida", json={"warehouse_id": detal, "lines": [{"product_id": pid, "quantity": 1}]}), "venta rápida sin forma de pago")
providers = c.get("/financiamiento/proveedores").json()
if not providers:
    providers = [ok(c.post("/financiamiento/proveedores", json={"name": f"Prueba {RUN}", "commission_pct": 5,
                    "down_payment_pct": 30, "installments": 3, "interval_days": 14}), "crear financiadora")]
# Los cobros financiados por banco deben caer en una cuenta de Tesorería con ese nombre exacto.
for bank_name in ("Banesco", "Mercantil"):
    account = next((item for item in c.get("/tesoreria/cuentas").json()["accounts"] if item["name"] == bank_name), None)
    if account is None:
        ok(c.post("/tesoreria/cuentas", json={"name": bank_name, "kind": "bank", "currency": "VES", "opening_balance": 0}), f"cuenta {bank_name}")
    elif not account["is_active"]:
        ok(c.put(f"/tesoreria/cuentas/{account['id']}", json={"is_active": True}), f"reactivar cuenta {bank_name}")
if providers:
    provider = providers[0]
    financed = ok(c.post("/facturacion/venta-rapida", json={"warehouse_id": detal, "lines": [{"product_id": pid, "quantity": 1}],
                                                            "provider_id": provider["id"], "financing": {"down_payment": 10, "installments": 3},
                                                            "method": "Pago móvil", "bank": "Banesco"}),
                  f"venta rápida con {provider['name']}")
    sale = c.get(f"/financiamiento/ventas/{financed.get('financed_sale_id')}").json()
    paid = [item for item in sale.get("installments", []) if item["paid_date"]]
    check("la inicial queda cobrada", (len(paid) == 1 and paid[0]["number"] == 0), paid)
    first = next(item for item in sale["installments"] if not item["paid_date"])
    ok(c.patch(f"/financiamiento/cuotas/{first['id']}", json={"paid_date": TODAY, "payment_method": "Pago móvil", "bank": "Banesco"}), "cobrar cuota")
    again = c.get(f"/financiamiento/ventas/{financed['financed_sale_id']}").json()
    got = next(item for item in again["installments"] if item["id"] == first["id"])
    check("cuota cobrada vale su monto en USD", got.get("usd_bcv") is not None and abs(got["usd_bcv"] - got["amount_usd"]) < 0.01, got)
    ok(c.patch(f"/financiamiento/cuotas/{first['id']}", json={"paid_date": None}), "deshacer cuota")
check("existencia del detal tras ventas rápidas", stock(pid)[DETAL] == (2 if providers else 3), stock(pid))

print("Cuotas por cobrar")
def accounts():
    return c.get("/tesoreria/cuentas").json()["accounts"]


mercantil = next(row["id"] for row in accounts() if row["name"] == "Mercantil")
pending_url = f"/depositos/cuotas?provider_id={provider['id']}"
pending = ok(c.get(pending_url), "lista de cuotas para depósito")
ids = [row["id"] for row in pending if row["sale_id"] == financed["financed_sale_id"]][:2]
check("hay dos cuotas para el depósito", len(ids) == 2, ids)
deposit = {"provider_id": provider["id"], "deposit_date": TODAY, "account_id": mercantil,
           "amount_bs": bs, "reference": RUN, "installment_ids": ids}
liq = ok(c.post("/depositos", json=deposit), "cobrar dos cuotas con un depósito")
check("ya no están pendientes", not set(ids) & {row["id"] for row in c.get(pending_url).json()})
refused(c.post("/depositos", json=deposit), "depósito duplicado rechazado")
refused(c.post("/depositos", json={**deposit, "installment_ids": [str(uuid.uuid4())]}), "cuota inexistente rechazada")
ok(c.post(f"/depositos/{liq['id']}/anular", json={"reason": "Prueba de anulación"}), "anular depósito")
check("ambas cuotas vuelven a estar pendientes", set(ids) <= {row["id"] for row in c.get(pending_url).json()})

print("Existencia mínima y conteo físico")
cost_now = next(row for row in c.get("/almacen/productos").json() if row["id"] == pid)["unit_cost"]
ok(c.put(f"/almacen/productos/{pid}", json={"sku": f"S-{RUN}", "name": f"Producto {RUN}", "unit_cost": 13, "base_unit_cost": cost_now, "price": 20, "wholesale_price": 16,
                                            "min_stock": 50}), "fijar existencia mínima 50")
item = next(row for row in c.get("/almacen/productos").json() if row["id"] == pid)
check("producto por reponer", item["min_stock"] == 50 and item["on_hand"] <= 50, item)
book = c.get("/almacen/plantilla")
check("descarga el inventario actual", book.is_success and book.content[:2] == b"PK", book.status_code)
from openpyxl import load_workbook  # noqa: E402
sheet = load_workbook(BytesIO(book.content)).active
rows = [list(row) for row in sheet.iter_rows(values_only=True)]
for row in rows[1:]:
    if row[0] == f"S-{RUN}" and row[8] == MAYOR:
        row[7] = 8  # el conteo encontró 8 en vez de 9
counted = ok(c.post("/almacen/importar", content=xlsx(rows), headers={"Content-Type": "application/octet-stream"}), "subir el conteo físico")
check("el conteo ajusta solo la diferencia", stock(pid)[MAYOR] == 8 and counted.get("stock_changes", 0) >= 1, (stock(pid), counted))

print("Casos de la revisión independiente")
order2 = ok(c.post("/facturacion/documentos", json={"kind": "order", "customer_id": retail["id"], "warehouse_id": mayor, "doc_date": TODAY,
                                                    "payment_method": "cash", "lines": [{"product_id": pid, "quantity": 1, "unit_price": 20}]}), "pedido nuevo")
ok(c.post(f"/facturacion/documentos/{order2['id']}/convertir", json={"kind": "invoice"}), "pedido → entrega directa")
refused(c.post(f"/facturacion/documentos/{order2['id']}/convertir", json={"kind": "dispatch"}), "ya entregado: no admite nota de salida")
till = ok(c.post("/facturacion/venta-rapida", json={"warehouse_id": detal, "lines": [{"product_id": pid, "quantity": 1}], "currency": "USD",
                                                    "method": "Zelle", "bank": "Chase"}), "venta rápida para anular")
ok(c.post(f"/facturacion/documentos/{till['id']}/anular"), "anular venta rápida sin anular el cobro a mano")
receipt_row = next(row for row in c.get("/cxc/cobros").json() if row["id"] == till["payment_id"])
check("su cobro de caja queda anulado", receipt_row["is_cancelled"], receipt_row)
if providers:
    refused(c.delete(f"/financiamiento/ventas/{financed['financed_sale_id']}"), "no se borra una venta financiada que viene de una nota")
    refused(c.post(f"/facturacion/documentos/{financed['id']}/anular"), "no se anula una venta financiada con la inicial cobrada")
credit_note = ok(c.post("/facturacion/documentos", json={"kind": "invoice", "customer_id": retail["id"], "warehouse_id": mayor, "doc_date": TODAY,
                                                         "payment_method": "credit", "lines": [{"product_id": pid, "quantity": 1, "unit_price": 20}]}),
                 "nota a crédito")
ok(c.post(f"/facturacion/documentos/{credit_note['id']}/confirmar"), "confirmar nota a crédito")
refused(c.post("/cxc/cobros", json={"customer_id": retail["id"], "paid_date": TODAY, "currency": "USD", "amount": 10, "exchange_rate": rate,
                                    "method": "Zelle", "allocations": [{"document_id": credit_note["id"], "amount_usd": 5},
                                                                       {"document_id": credit_note["id"], "amount_usd": 5}]}),
        "nota repetida en un cobro rechazada")
before = stock(pid)
ok(c.post("/almacen/importar", content=xlsx([("SKU", "Producto", "Precio"), (f"S-{RUN}", f"Producto {RUN}", 21)]),
          headers={"Content-Type": "application/octet-stream"}), "importar solo precios")
item = next(row for row in c.get("/almacen/productos").json() if row["id"] == pid)
check("importar solo precios no toca existencia ni costo", stock(pid) == before and item["price"] == 21 and item["unit_cost"] == 13,
      (before, stock(pid), item.get("unit_cost")))
attempt = f"intento-{RUN}"
first = ok(c.post("/facturacion/venta-rapida", json={"warehouse_id": detal, "lines": [{"product_id": pid, "quantity": 1}], "currency": "USD",
                                                     "method": "Efectivo USD", "attempt_id": attempt}), "venta rápida con intento")
level = stock(pid)
again = ok(c.post("/facturacion/venta-rapida", json={"warehouse_id": detal, "lines": [{"product_id": pid, "quantity": 1}], "currency": "USD",
                                                     "method": "Efectivo USD", "attempt_id": attempt}), "reintento de la misma venta")
check("el reintento devuelve la misma venta sin descontar otra vez", again.get("id") == first.get("id") and stock(pid) == level, (first, again))
refused(c.post("/facturacion/venta-rapida", json={"warehouse_id": detal, "lines": [{"product_id": pid, "quantity": 2}], "currency": "USD",
                                                  "method": "Efectivo USD", "attempt_id": attempt}), "mismo intento con otro carrito rechazado")
refused(c.post("/facturacion/venta-rapida", json={"warehouse_id": detal, "lines": [{"product_id": pid, "quantity": 1}], "currency": "USD",
                                                  "method": "Zelle", "bank": "Chase", "attempt_id": attempt}), "mismo intento con otra forma de pago rechazado")
mix_prod = ok(c.post("/almacen/productos", json={"sku": f"M-{RUN}", "name": f"Mezcla {RUN}", "unit_cost": 5, "price": 20}), "producto para mezcla")
ok(c.post("/almacen/ajustes", json={"product_id": mix_prod["id"], "warehouse_id": detal, "kind": "entry", "quantity": 10, "unit_cost": 5}),
   "existencia para mezcla")
mix_attempt = f"mezcla-{RUN}"
mix_lines = [{"product_id": mix_prod["id"], "quantity": 1, "unit_price": 10}, {"product_id": mix_prod["id"], "quantity": 1},
             {"product_id": mix_prod["id"], "quantity": 1, "unit_price": 10}]
mix_first = ok(c.post("/facturacion/venta-rapida", json={"warehouse_id": detal, "lines": mix_lines, "currency": "USD",
                                                         "method": "Efectivo USD", "attempt_id": mix_attempt}),
               "venta con líneas explícitas e implícitas")
mix_level = stock(mix_prod["id"])
mix_again = ok(c.post("/facturacion/venta-rapida", json={"warehouse_id": detal, "lines": mix_lines, "currency": "USD",
                                                         "method": "Efectivo USD", "attempt_id": mix_attempt}),
               "reintento con explícitas e implícitas")
check("el reintento mezclado devuelve la misma venta", mix_again.get("id") == mix_first.get("id") and stock(mix_prod["id"]) == mix_level)
refused(c.post("/almacen/almacenes", json={"name": MAYOR.upper()}), "almacén que solo cambia mayúsculas rechazado")
before = stock(pid)
ok(c.post("/almacen/importar", content=xlsx([("SKU", "Producto", "Precio", "Existencia", "Almacén"),
                                             (f"S-{RUN}", f"Producto {RUN}", 21, 1, MAYOR), (f"S-{RUN}", f"Producto {RUN}", 21, 2, MAYOR.upper())]),
          headers={"Content-Type": "application/octet-stream"}), "importar el mismo almacén escrito distinto")
check("filas del mismo almacén suman en un solo destino", stock(pid)[MAYOR] == 3, (before, stock(pid)))
refused(c.post("/almacen/importar", content=xlsx([("Producto", "Precio"), ("Negativo", -1)]),
               headers={"Content-Type": "application/octet-stream"}), "precio negativo rechazado")

print("Venta rápida mixta")
url = "/facturacion/venta-rapida"
exempt = ok(c.post("/almacen/productos", json={"sku": f"X-{RUN}", "name": f"Exento {RUN}", "unit_cost": 10,
                                               "price": 50, "tax_rate": 0}), "producto exento")
ok(c.post("/almacen/ajustes", json={"product_id": exempt["id"], "warehouse_id": detal, "kind": "entry",
                                    "quantity": 20, "unit_cost": 10}), "existencia para las ventas mixtas")
cart = {"warehouse_id": detal, "customer_id": retail["id"], "lines": [{"product_id": exempt["id"], "quantity": 2}]}
cash_usd = [a for a in accounts() if a["is_active"] and a["currency"] == "USD" and a["kind"] == "cash"]
if not cash_usd:
    cash_usd = [ok(c.post("/tesoreria/cuentas", json={"name": f"Caja mixta {RUN}", "kind": "cash", "currency": "USD"}),
                   "crear caja USD")]
usd_account = cash_usd[0]["id"]
# El efectivo cae en la única caja activa de su moneda: las cajas que dejaron otras corridas se desactivan.
for extra in cash_usd[1:]:
    ok(c.put(f"/tesoreria/cuentas/{extra['id']}", json={"is_active": False}), f"desactivar {extra['name']}")
bs_account = next(a["id"] for a in accounts() if a["name"] == "Banesco")


def balances():
    rows = {a["id"]: Decimal(str(a["balance"])) for a in accounts()}
    return rows[usd_account], rows[bs_account]


def mobile(dollars, adjustment="0"):
    amount = (Decimal(dollars) * Decimal(str(rate))).quantize(Decimal(".01"), ROUND_HALF_UP) + Decimal(adjustment)
    return {"method": "Pago móvil", "amount": str(amount), "bank": "Banesco", "reference": RUN}


def dollars(amount):
    return {"method": "Efectivo USD", "amount": amount}


def settled(result):
    check("nota sin saldo", all(row["id"] != result["id"] for row in c.get("/cxc/resumen").json()["invoices"]))
    receipts = [c.get(f"/cxc/cobros/{key}").json() for key in result["payment_ids"]]
    check("dos recibos aplicados sin saldo a favor", len(receipts) == 2 and all(r["unapplied"] == 0 for r in receipts), receipts)
    check("cada recibo en su cuenta", {r["account_id"] for r in receipts} == {usd_account, bs_account}, receipts)


before = balances()
mixed = {**cart, "payments": [dollars(51.5), mobile(50)], "igtf": True, "attempt_id": f"mixta-{RUN}"}
paid = ok(c.post(url, json=mixed), "venta mixta con IGTF")
detail = doc(paid["id"])
check("IGTF solo sobre 50 USD", detail["igtf_base"] == 50 and detail["igtf"] == 1.5 and paid["total"] == 101.5, detail)
settled(paid)
retry = ok(c.post(url, json={**mixed, "payments": mixed["payments"][::-1]}), "reintento en orden inverso")
check("misma nota y mismos recibos", retry == paid, retry)
check("un solo ingreso en cada cuenta", balances() == (before[0] + Decimal("51.5"), before[1] + Decimal(mobile(50)["amount"])))
check("mismo intento con importes distintos", c.post(url, json={**mixed, "payments": [dollars(52), mobile(50)]}).status_code == 409)
line_id = c.get(f"/facturacion/devoluciones/{paid['id']}").json()["lines"][0]["id"]
nc = ok(c.post("/facturacion/devoluciones", json={"invoice_id": paid["id"], "doc_date": TODAY, "refund_method": "credit",
        "lines": [{"source_line_id": line_id, "quantity": 1}]}), "devolución de media venta mixta")
check("se prorratea el IGTF guardado", nc["igtf"] == 0.75 and nc["total"] == 50.75, nc)
ok(c.post(f"/facturacion/devoluciones/{nc['id']}/anular"), "anular devolución")
ok(c.post(f"/facturacion/documentos/{paid['id']}/anular"), "anular venta mixta")
check("ambos recibos anulados", all(c.get(f"/cxc/cobros/{key}").json()["is_cancelled"] for key in paid["payment_ids"]))
check("ambas cuentas recuperan su saldo", balances() == before)
check("no se repite una venta anulada", c.post(url, json=mixed).status_code == 409)
for delta in ("0", "-0.01", str(-(Decimal(str(rate)) / 100).quantize(Decimal(".01")))):
    plain = ok(c.post(url, json={**cart, "payments": [dollars(50), mobile(50, delta)], "igtf": False}), f"cuadre con ajuste Bs {delta}")
    check("sin IGTF", plain["total"] == 100 and doc(plain["id"])["igtf"] == 0)
    settled(plain)
for payments, tax in [([dollars(45), mobile(50)], False), ([mobile(100)], True), ([], False), ([dollars(1)] * 7, False)]:
    check("pago inválido rechazado", c.post(url, json={**cart, "payments": payments, "igtf": tax}).status_code == 422, payments)

initial = {**cart, "provider_id": provider["id"], "financing": {"down_payment": 30}, "attempt_id": f"inicial-{RUN}",
           "payments": [mobile(20), dollars(10.30)], "igtf": True}
before = balances()
funded = ok(c.post(url, json=initial), "inicial mixta con IGTF sobre los 10 USD")
check("IGTF de la inicial", funded["total"] == 100.30 and doc(funded["id"])["igtf_base"] == 10)
retry = ok(c.post(url, json={**initial, "payments": initial["payments"][::-1]}), "reintento de inicial mixta")
check("misma venta financiada", retry == funded)
sale = c.get(f"/financiamiento/ventas/{funded['financed_sale_id']}").json()
down = next(row for row in sale["installments"] if row["number"] == 0)
check("inicial cobrada sin financiar el IGTF", down["paid_date"] == TODAY and down["amount_usd"] == 30 and
      sum(Decimal(str(i["amount_usd"])) for i in sale["installments"]) == 100, down)
check("primera parte y adicional en sus cuentas", balances() == (before[0] + Decimal("10.30"), before[1] + Decimal(mobile(20)["amount"])))
check("el IGTF de la inicial no cuenta como principal cobrado", abs(Decimal(str(down["usd_bcv"])) - 30) <= Decimal("0.01"), down)
check("venta solo en USD con 1 céntimo de menos rechazada",
      c.post(url, json={**cart, "payments": [dollars(99.99)], "attempt_id": f"usd-corto-{RUN}"}).status_code == 422)
undo = c.patch(f"/financiamiento/cuotas/{down['id']}", json={"paid_date": None})
check("deshacer la inicial", undo.status_code < 300, undo.text[:200])
check("al deshacer la inicial la nota ya no lleva IGTF", not doc(funded["id"])["igtf_applies"], doc(funded["id"])["igtf_base"])
zero = {**cart, "provider_id": provider["id"], "financing": {"down_payment": 0}, "payments": []}
ok(c.post(url, json=zero), "inicial cero sin pagos")
check("inicial cero no admite cobro", c.post(url, json={**zero, "payments": [dollars(1)]}).status_code == 422)

print("Venta rápida: total visto y cliente del reintento")
seen = {**cart, "payments": [dollars(100)], "attempt_id": f"visto-{RUN}"}
refused(c.post(url, json={**seen, "total": 90}), "total distinto al que vio el cajero rechazado")
check("el rechazo no registra nada", c.post(url, json={**seen, "total": 100}).status_code == 200)
anonymous = {k: v for k, v in seen.items() if k != "customer_id"}
check("reintento sin el cliente de la venta original no se da por igual",
      c.post(url, json={**anonymous, "total": 100}).status_code == 409)
check("reintento con otra tasa no se da por igual", c.post(url, json={**seen, "total": 100, "rate": rate + 1}).status_code == 409)

priced = {**cart, "lines": [{"product_id": exempt["id"], "quantity": 1, "unit_price": "50.1234"}], "payments": [dollars(50.12)]}
check("precio con 5 decimales rechazado en una venta nueva",
      c.post(url, json={**priced, "attempt_id": f"p5-{RUN}", "lines": [{**priced["lines"][0], "unit_price": "50.12345"}]}).status_code == 422)
check("precio de 17 dígitos rechazado sin error 500",
      c.post(url, json={**priced, "attempt_id": f"p17-{RUN}", "lines": [{**priced["lines"][0], "unit_price": "10000000000000000"}]}).status_code == 422)
huge = c.post(url, json={**priced, "attempt_id": f"p15-{RUN}", "lines": [{**priced["lines"][0], "unit_price": "999999999999999"}]})
check("total que desborda en Bs rechazado sin error 500", huge.status_code == 422, huge.text[:200])
first = c.post(url, json={**priced, "attempt_id": f"p4-{RUN}"})
check("venta con precio de 4 decimales", first.status_code == 200, first.text[:200])
legacy = c.post(url, json={**priced, "attempt_id": f"p4-{RUN}", "lines": [{**priced["lines"][0], "unit_price": "50.12341"}]})
check("reintento de una caja anterior con 5 decimales encuentra su venta", legacy.status_code == 200 and legacy.json().get("id") == first.json().get("id"), legacy.text[:200])
retired = ok(c.post("/almacen/productos", json={"sku": f"Z-{RUN}", "name": f"Retirado {RUN}", "unit_cost": 1, "price": 2,
                                                "is_active": False}), "producto desactivado")
blocked = c.post(url, json={**cart, "lines": [{"product_id": retired["id"], "quantity": 1}], "payments": [dollars(2.32)]})
check("la caja no vende un producto desactivado", blocked.status_code == 422 and "desactivado" in blocked.text, blocked.text[:200])

print("Venta rápida: descuento global y redondeo en Bs")
ok(c.post("/almacen/ajustes", json={"product_id": pid, "warehouse_id": detal, "kind": "entry", "quantity": 10, "unit_cost": 12}), "existencia para descuento")
disc_attempt = f"disc-{RUN}"
disc_lines = [{"product_id": pid, "quantity": 2, "unit_price": 20, "discount_pct": 10},
              {"product_id": exempt["id"], "quantity": 1, "unit_price": 50, "discount_pct": 10}]
disc_first = c.post(url, json={"warehouse_id": detal, "lines": disc_lines, "payments": [dollars(86.76)], "attempt_id": disc_attempt})
check("descuento global 10 % con IVA 16 % y exento cuadra al céntimo ($86,76)",
      disc_first.status_code == 200 and disc_first.json().get("total") == 86.76, disc_first.text[:200])
disc_again = c.post(url, json={"warehouse_id": detal, "lines": disc_lines, "payments": [dollars(86.76)], "attempt_id": disc_attempt})
check("reintento con el mismo descuento devuelve la misma nota",
      disc_again.status_code == 200 and disc_again.json().get("id") == disc_first.json().get("id"), disc_again.text[:200])
check("mismo intento con otro descuento devuelve 409",
      c.post(url, json={"warehouse_id": detal, "lines": [{**line, "discount_pct": 5} for line in disc_lines],
                        "payments": [dollars(91.84)], "attempt_id": disc_attempt}).status_code == 409)
check("descuento mayor que 100 % rechazado",
      c.post(url, json={"warehouse_id": detal, "lines": [{**disc_lines[0], "discount_pct": 120}], "payments": [dollars(1)]}).status_code == 422)
disc_doc = doc(disc_first.json()["id"])
check("la nota guarda el descuento de $9 y el IVA neto de $5,76",
      disc_doc["discount"] == 9 and disc_doc["subtotal"] == 81 and disc_doc["tax"] == 5.76, disc_doc)
check("la venta con descuento queda saldada en CxC",
      all(row["id"] != disc_doc["id"] for row in c.get("/cxc/resumen").json()["invoices"]))

check("descuento con más de 3 decimales rechazado",
      c.post(url, json={"warehouse_id": detal, "lines": [{**disc_lines[0], "discount_pct": "10.0004"}], "payments": [dollars(1)]}).status_code == 422)

free = ok(c.post(url, json={"warehouse_id": detal, "lines": [{"product_id": exempt["id"], "quantity": 1, "unit_price": 50, "discount_pct": 100}],
                            "payments": []}), "venta bonificada al 100 % sin cobro")
free_doc = doc(free["id"])
check("la venta al 100 % mueve inventario y queda saldada en $0",
      free_doc["total"] == 0 and all(row["id"] != free["id"] for row in c.get("/cxc/resumen").json()["invoices"]), free_doc)

cash_usd = next((a for a in accounts() if a["is_active"] and a["currency"] == "USD" and a["kind"] == "cash"), None)
if cash_usd is None:
    cash_usd = ok(c.post("/tesoreria/cuentas", json={"name": f"Caja USD redondeo {RUN}", "kind": "cash", "currency": "USD"}), "caja USD para redondeo")
round_attempt = f"round-{RUN}"
before_usd = next(a["balance"] for a in accounts() if a["id"] == cash_usd["id"])
rounded_usd = ok(c.post(url, json={"warehouse_id": detal, "lines": [{"product_id": exempt["id"], "quantity": 1, "unit_price": "10.02"}],
                                   "cash_rounding": "0.05", "payments": [dollars("10.00")], "attempt_id": round_attempt}),
                 "redondeo en efectivo USD a $0,05")
check("el ajuste de redondeo queda guardado en la nota y Tesorería recibe lo redondeado",
      rounded_usd["total"] == 10.00 and doc(rounded_usd["id"])["cash_rounding"] == -0.02
      and abs(next(a["balance"] for a in accounts() if a["id"] == cash_usd["id"]) - before_usd - 10.00) < 0.001,
      (rounded_usd, doc(rounded_usd["id"])["cash_rounding"]))
check("cambiar solo el paso de redondeo en el reintento devuelve 409",
      c.post(url, json={"warehouse_id": detal, "lines": [{"product_id": exempt["id"], "quantity": 1, "unit_price": "10.02"}],
                        "cash_rounding": "0.1", "payments": [dollars("10.00")], "attempt_id": round_attempt}).status_code == 409)
check("paso de redondeo no autorizado rechazado",
      c.post(url, json={"warehouse_id": detal, "lines": [{"product_id": exempt["id"], "quantity": 1, "unit_price": "10.02"}],
                        "cash_rounding": "0.03", "payments": [dollars("10.02")]}).status_code == 422)
check("monto manipulado bajo el paso de redondeo rechazado",
      c.post(url, json={"warehouse_id": detal, "lines": [{"product_id": exempt["id"], "quantity": 1, "unit_price": "10.02"}],
                        "cash_rounding": "0.01", "payments": [dollars("10.00")]}).status_code == 422)
returnable = ok(c.get(f"/facturacion/devoluciones/{rounded_usd['id']}"), "líneas devolvibles de la venta redondeada")
refunded = ok(c.post("/facturacion/devoluciones",
                     json={"invoice_id": rounded_usd["id"], "doc_date": TODAY,
                           "lines": [{"source_line_id": returnable["lines"][0]["id"], "quantity": 1}],
                           "refund_method": "cash", "refund_currency": "USD", "refund_amount": 10.00, "refund_rate": rate}), "devolución total de venta redondeada")
check("la devolución total revierte también el redondeo", refunded.get("total") == 10.00, refunded)

round_bs = (Decimal("10.02") * Decimal(str(rate))).quantize(Decimal("1"), ROUND_HALF_UP)
ve_cash = [a for a in accounts() if a["is_active"] and a["currency"] == "VES" and a["kind"] == "cash"]
for extra in ve_cash[1:]:
    ok(c.put(f"/tesoreria/cuentas/{extra['id']}", json={"is_active": False}), "archivar caja Bs adicional")
cash_ves = ve_cash[0] if ve_cash else ok(c.post("/tesoreria/cuentas", json={"name": f"Caja Bs redondeo {RUN}", "kind": "cash", "currency": "VES"}), "caja Bs para redondeo")
rounded_ves = ok(c.post(url, json={"warehouse_id": detal, "lines": [{"product_id": exempt["id"], "quantity": 1, "unit_price": "10.02"}],
                                   "cash_rounding": "1", "payments": [{"method": "Efectivo Bs", "amount": str(round_bs)}]}),
                 "redondeo en efectivo Bs a bolívares enteros")
check("el total en Bs de la nota coincide con los Bs redondeados cobrados",
      rounded_ves["total_bs"] == float(round_bs) and doc(rounded_ves["id"])["cash_rounding_bs"] != 0
      and all(row["id"] != rounded_ves["id"] for row in c.get("/cxc/resumen").json()["invoices"]), rounded_ves)

print("Migración inicial")
result = ok(c.post("/migracion/productos", content=xlsx([("Nombre del producto", "Precio de venta", "Costo", "Cantidad", "Almacén"),
                                                          (f"Migrado {RUN}", "1,50", "1,10", 7, MAYOR)]),
                   headers={"Content-Type": "application/octet-stream"}), "migrar productos")
check("1 producto creado", result.get("created") == 1, result)
result = ok(c.post("/migracion/clientes", content=xlsx([("Nombre", "Límite de crédito", "Días de crédito"), (f"Migrado {RUN}", 50, 30)]),
                   headers={"Content-Type": "application/octet-stream"}), "migrar clientes")
result = ok(c.post("/migracion/saldos", content=xlsx([("Cliente", "Saldo", "Documento"), (f"Migrado {RUN}", 25, "T-1")]),
                   headers={"Content-Type": "application/octet-stream"}), "migrar saldos")
again = ok(c.post("/migracion/saldos", content=xlsx([("Cliente", "Saldo", "Documento"), (f"Migrado {RUN}", 25, "T-1")]),
                  headers={"Content-Type": "application/octet-stream"}), "migrar saldos otra vez")
check("el saldo no se duplica", result.get("created") == 1 and again.get("skipped") == 1, (result, again))

print()
print("Todo bien." if not failures else f"{len(failures)} fallas: " + "; ".join(failures))
sys.exit(1 if failures else 0)
