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
check("precio al detal 2×20 + IVA + IGTF 3 % = 47,79", quick.get("total") == 47.79, quick.get("total"))
refused(c.post("/facturacion/venta-rapida", json={"warehouse_id": detal, "lines": [{"product_id": pid, "quantity": 99}], "method": "Efectivo USD"}),
        "venta rápida sin existencia")
refused(c.post("/facturacion/venta-rapida", json={"warehouse_id": detal, "lines": [{"product_id": pid, "quantity": 1}]}), "venta rápida sin forma de pago")
providers = c.get("/financiamiento/proveedores").json()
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
                                                            "provider_id": provider["id"], "method": "Pago móvil", "bank": "Banesco"}),
                  f"venta rápida con {provider['name']}")
    sale = c.get(f"/financiamiento/ventas/{financed.get('financed_sale_id')}").json()
    paid = [item for item in sale.get("installments", []) if item["paid_date"]]
    check("la inicial queda cobrada", float(provider["down_payment_pct"]) == 0 or (len(paid) == 1 and paid[0]["number"] == 0), paid)
    first = next(item for item in sale["installments"] if not item["paid_date"])
    ok(c.patch(f"/financiamiento/cuotas/{first['id']}", json={"paid_date": TODAY, "payment_method": "Pago móvil", "bank": "Banesco"}), "cobrar cuota")
    again = c.get(f"/financiamiento/ventas/{financed['financed_sale_id']}").json()
    got = next(item for item in again["installments"] if item["id"] == first["id"])
    check("cuota cobrada vale su monto en USD", got.get("usd_bcv") is not None and abs(got["usd_bcv"] - got["amount_usd"]) < 0.01, got)
    ok(c.patch(f"/financiamiento/cuotas/{first['id']}", json={"paid_date": None}), "deshacer cuota")
check("existencia del detal tras ventas rápidas", stock(pid)[DETAL] == (2 if providers else 3), stock(pid))

print("Cuotas por cobrar")
pending = ok(c.get("/financiamiento/cuotas"), "lista de cuotas pendientes")
mine = [row for row in pending if providers and row["sale_id"] == financed.get("financed_sale_id")]
if mine:
    paid = ok(c.post("/financiamiento/cuotas/cobrar", json={"ids": [row["id"] for row in mine[:2]], "paid_date": TODAY,
                                                         "payment_method": "Transferencia Bs", "bank": "Mercantil"}), "cobrar 2 cuotas juntas")
    check("cobradas por su monto en USD", abs(paid.get("total_usd", 0) - sum(row["amount_usd"] for row in mine[:2])) < 0.01, paid)
    check("ya no están pendientes", not {row["id"] for row in mine[:2]} & {row["id"] for row in c.get("/financiamiento/cuotas").json()})
refused(c.post("/financiamiento/cuotas/cobrar", json={"ids": [str(uuid.uuid4())], "paid_date": TODAY}), "cuota inexistente rechazada")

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
    if float(providers[0]["down_payment_pct"]) > 0:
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
