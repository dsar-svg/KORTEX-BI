"""Prueba de punta a punta de Devoluciones (notas de crédito parciales) contra una API local con datos de demostración.

Uso (con la API y el frontend corriendo, y DEMO_ENABLED en una base de prueba):
    python scripts/smoke_returns.py
Variables: KORTEX_API (por defecto http://localhost:3000/api), KORTEX_EMAIL, KORTEX_PASSWORD.
Crea sus propios productos, clientes y cuentas con un sufijo único; desactiva cajas USD ajenas (base demo).
"""
import os
import sys
import uuid
from datetime import date

import httpx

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


def stock(product_id):
    return next(item for item in c.get("/almacen/productos").json() if item["id"] == product_id)["stock"]


def cash_balance(account_id):
    accounts = c.get("/tesoreria/cuentas").json()["accounts"]
    return next(item["balance"] for item in accounts if item["id"] == account_id)


def open_balance(invoice_id):
    row = next((item for item in c.get("/cxc/resumen").json()["invoices"] if item["id"] == invoice_id), None)
    return None if row is None else row["balance"]


def invoice_total(invoice_id):
    return c.get(f"/facturacion/documentos/{invoice_id}").json()["total"]


ok(c.post("/auth/login", json={"email": os.environ.get("KORTEX_EMAIL", "direccion@demo.kortex.invalid"),
                               "password": os.environ.get("KORTEX_PASSWORD", "Demo1234!")}), "login")

print("Preparación")
store_name = f"Devolución {RUN}"
store = ok(c.post("/almacen/almacenes", json={"name": store_name, "channel": "retail"}), "almacén de prueba")["id"]
product = ok(c.post("/almacen/productos", json={"sku": f"R-{RUN}", "name": f"Devolución {RUN}", "unit_cost": 10, "price": 20}), "producto de prueba")
ok(c.post("/almacen/ajustes", json={"product_id": product["id"], "warehouse_id": store, "kind": "entry", "quantity": 10, "unit_cost": 10}),
   "ingreso de 10 unidades a $10")
customer = ok(c.post("/facturacion/clientes", json={"name": f"Devolución {RUN}"}), "cliente de prueba")["id"]
till = ok(c.post("/tesoreria/cuentas", json={"name": f"Caja Devolución {RUN}", "kind": "cash", "currency": "USD", "opening_balance": 200}),
          "caja USD con 200")

print("Devolución parcial a crédito (nota impaga)")
inv = ok(c.post("/facturacion/documentos", json={"kind": "invoice", "customer_id": customer, "warehouse_id": store, "doc_date": TODAY,
                                                 "payment_method": "credit",
                                                 "lines": [{"product_id": product["id"], "quantity": 4, "unit_price": 20}]}),
         "nota de entrega a crédito por 4")
ok(c.post(f"/facturacion/documentos/{inv['id']}/confirmar"), "confirmar nota")
check("total 4×20 + 16 % = 92,80", invoice_total(inv["id"]) == 92.80, invoice_total(inv["id"]))
check("existencia baja a 6", stock(product["id"])[store_name] == 6, stock(product["id"]))
data = ok(c.get(f"/facturacion/devoluciones/{inv['id']}"), "consultar líneas devolvibles")
line_id = data["lines"][0]["id"]

r1 = ok(c.post("/facturacion/devoluciones", json={"invoice_id": inv["id"], "doc_date": TODAY, "refund_method": "credit",
                                                  "lines": [{"source_line_id": line_id, "quantity": 1}]}), "devolver 1 unidad ($23,20)")
check("el inventario vuelve a 7", stock(product["id"])[store_name] == 7, stock(product["id"]))
check("el saldo abierto baja a 69,60", open_balance(inv["id"]) == 69.60, open_balance(inv["id"]))
check("sin sobrepago no genera saldo a favor", r1["credit_amount"] == 0, r1["credit_amount"])
refused(c.post("/facturacion/devoluciones", json={"invoice_id": inv["id"], "doc_date": TODAY, "refund_method": "cash",
                                                  "refund_currency": "USD", "refund_amount": 23.20, "refund_rate": 1,
                                                  "lines": [{"source_line_id": line_id, "quantity": 1}]}),
        "reembolso en caja sin sobrepago rechazado")
refused(c.post("/facturacion/devoluciones", json={"invoice_id": inv["id"], "doc_date": TODAY, "refund_method": "credit",
                                                  "lines": [{"source_line_id": line_id, "quantity": 4}]}),
        "devolver más de lo disponible rechazado")
refused(c.post(f"/facturacion/documentos/{inv['id']}/anular"), "anular la nota con devolución vigente rechazado")

print("Devolución total con reembolso en caja")
ok(c.post("/cxc/cobros", json={"customer_id": customer, "paid_date": TODAY, "currency": "USD", "amount": 69.60, "exchange_rate": 1,
                               "method": "Efectivo USD"}), "cobrar los 69,60 restantes")
check("nota saldada", open_balance(inv["id"]) is None, open_balance(inv["id"]))
cash_before = cash_balance(till["id"])
attempt = f"dev-{RUN}"
r2 = ok(c.post("/facturacion/devoluciones", json={"invoice_id": inv["id"], "doc_date": TODAY, "refund_method": "cash",
                                                  "account_id": till["id"],
                                                  "refund_currency": "USD", "refund_amount": 69.60, "refund_rate": 1, "attempt_id": attempt,
                                                  "lines": [{"source_line_id": line_id, "quantity": 3}]}), "devolver las 3 restantes con reembolso")
check("existencia completa (10)", stock(product["id"])[store_name] == 10, stock(product["id"]))
check("crédito generado = 69,60", r2["credit_amount"] == 69.60, r2["credit_amount"])
r2_detail = ok(c.get(f"/facturacion/devoluciones/detalle/{r2['id']}"), "detalle del reembolso en caja")
check("lo reembolsado ya no queda disponible para aplicar", r2_detail["unapplied_credit"] == 0, r2_detail)
check("el reembolso sale de la caja", cash_balance(till["id"]) == round(cash_before - 69.60, 2), (cash_before, cash_balance(till["id"])))
check("la nota queda en saldo 0 (no en −200) tras devolver y reembolsar", open_balance(inv["id"]) is None, open_balance(inv["id"]))
statement = ok(c.get(f"/cxc/clientes/{customer}"), "estado de cuenta tras reembolso")
check("el estado de cuenta tras reembolso queda en 0", statement["balance"] == 0, statement["balance"])
payments = [row for row in c.get("/cxc/cobros").json() if row["customer_id"] == customer]
ok(c.put(f"/cxc/cobros/{payments[0]['id']}", json={"customer_id": customer, "paid_date": TODAY, "currency": "USD", "amount": 69.60,
                                                   "exchange_rate": 1, "method": "Efectivo USD", "reference": "REF-CORREGIDA"}),
   "editar solo la referencia del cobro con reembolso vigente permitido")
again = ok(c.post("/facturacion/devoluciones", json={"invoice_id": inv["id"], "doc_date": TODAY, "refund_method": "cash",
                                                     "account_id": till["id"],
                                                     "refund_currency": "USD", "refund_amount": 69.60, "refund_rate": 1, "attempt_id": attempt,
                                                     "lines": [{"source_line_id": line_id, "quantity": 3}]}), "reintento del mismo intento")
check("el reintento no duplica inventario ni reembolso",
      again["id"] == r2["id"] and stock(product["id"])[store_name] == 10 and cash_balance(till["id"]) == round(cash_before - 69.60, 2))
ok(c.post(f"/facturacion/devoluciones/{r2['id']}/anular"), "anular devolución con reembolso")
check("al anular vuelve a quedar 7 y se repone la caja",
      stock(product["id"])[store_name] == 7 and cash_balance(till["id"]) == cash_before, (stock(product["id"]), cash_balance(till["id"])))

print("Saldo a favor aplicado a otra nota")
r3 = ok(c.post("/facturacion/devoluciones", json={"invoice_id": inv["id"], "doc_date": TODAY, "refund_method": "credit",
                                                  "lines": [{"source_line_id": line_id, "quantity": 3}]}), "devolver 3 dejando saldo a favor")
check("crédito generado = 69,60", r3["credit_amount"] == 69.60, r3["credit_amount"])
other_inv = ok(c.post("/facturacion/documentos", json={"kind": "invoice", "customer_id": customer, "warehouse_id": store, "doc_date": TODAY,
                                                       "payment_method": "credit",
                                                       "lines": [{"product_id": product["id"], "quantity": 2, "unit_price": 20}]}),
               "segunda nota abierta (46,40)")
ok(c.post(f"/facturacion/documentos/{other_inv['id']}/confirmar"), "confirmar segunda nota")
detail = ok(c.get(f"/facturacion/devoluciones/detalle/{r3['id']}"), "detalle de la devolución")
check("saldo sin aplicar = 69,60", detail["unapplied_credit"] == 69.60, detail["unapplied_credit"])
ok(c.post(f"/facturacion/devoluciones/{r3['id']}/aplicar", json={"document_id": other_inv["id"], "amount_usd": 46.40}),
   "aplicar 46,40 a la segunda nota")
check("la segunda nota queda saldada", open_balance(other_inv["id"]) is None, open_balance(other_inv["id"]))
detail = ok(c.get(f"/facturacion/devoluciones/detalle/{r3['id']}"), "detalle tras aplicar")
check("queda 23,20 sin aplicar", detail["unapplied_credit"] == 23.20, detail["unapplied_credit"])
statement = ok(c.get(f"/cxc/clientes/{customer}"), "estado de cuenta tras aplicar crédito")
check("el traslado entre notas no altera el saldo neto (−23,20 a favor)", statement["balance"] == -23.20, statement["balance"])
refused(c.post(f"/facturacion/devoluciones/{r3['id']}/anular"), "no se anula con crédito aplicado")
refused(c.post(f"/facturacion/documentos/{other_inv['id']}/anular"), "no se anula la nota receptora con crédito aplicado")
payments = [row for row in c.get("/cxc/cobros").json() if row["customer_id"] == customer]
refused(c.post(f"/cxc/cobros/{payments[0]['id']}/anular"), "no se anula el cobro que respalda el crédito ya usado")
ok(c.post(f"/facturacion/devoluciones/{r3['id']}/desaplicar"), "desaplicar crédito")
check("tras desaplicar la segunda nota vuelve a deber 46,40", open_balance(other_inv["id"]) == 46.40, open_balance(other_inv["id"]))
ok(c.post(f"/facturacion/devoluciones/{r3['id']}/anular"), "anular la devolución")
check("al anular salen las 3 (5) y la nota queda saldada (69,60 cobrados + 23,20 devueltos = 92,80)",
      stock(product["id"])[store_name] == 5 and open_balance(inv["id"]) is None, (stock(product["id"]), open_balance(inv["id"])))
statement = ok(c.get(f"/cxc/clientes/{customer}"), "estado de cuenta del cliente")
check("el estado de cuenta cuadra con la deuda viva (46,40 de la segunda nota)", statement["balance"] == 46.40, statement["balance"])

print("Redondeo acumulativo y líneas bonificadas")
cent_prod = ok(c.post("/almacen/productos", json={"sku": f"C-{RUN}", "name": f"Centavo {RUN}", "unit_cost": 0.1, "price": 0.20}),
               "producto de $0,20")
ok(c.post("/almacen/ajustes", json={"product_id": cent_prod["id"], "warehouse_id": store, "kind": "entry", "quantity": 10, "unit_cost": 0.1}),
   "existencia del producto de centavo")
inv_c = ok(c.post("/facturacion/documentos", json={"kind": "invoice", "customer_id": customer, "warehouse_id": store, "doc_date": TODAY,
                                                   "payment_method": "credit", "igtf_applies": True,
                                                   "lines": [{"product_id": cent_prod["id"], "quantity": 3, "unit_price": 0.20}]}),
           "nota de 3 × $0,20 con IGTF")
ok(c.post(f"/facturacion/documentos/{inv_c['id']}/confirmar"), "confirmar nota de centavo")
total_c = invoice_total(inv_c["id"])
check("total de la nota de centavo = 0,72", total_c == 0.72, total_c)
line_c = c.get(f"/facturacion/devoluciones/{inv_c['id']}").json()["lines"][0]["id"]
parts = []
first_id = None
for index in range(3):
    part = ok(c.post("/facturacion/devoluciones", json={"invoice_id": inv_c["id"], "doc_date": TODAY, "refund_method": "credit",
                                                        "lines": [{"source_line_id": line_c, "quantity": 1}]}), f"devolución {index + 1} de 1 unidad")
    first_id = first_id or part["id"]
    parts.append(round(part["subtotal"] + part["tax"] + part["igtf"], 2))
check("las 3 devoluciones parciales suman exactamente 0,72", round(sum(parts), 2) == total_c, (total_c, parts))
refused(c.post(f"/facturacion/devoluciones/{first_id}/anular"), "anulación fuera de orden rechazada")
free_inv = ok(c.post("/facturacion/documentos", json={"kind": "invoice", "customer_id": customer, "warehouse_id": store, "doc_date": TODAY,
                                                      "payment_method": "credit",
                                                      "lines": [{"product_id": cent_prod["id"], "quantity": 1, "unit_price": 0}]}),
              "nota bonificada ($0)")
ok(c.post(f"/facturacion/documentos/{free_inv['id']}/confirmar"), "confirmar nota bonificada")
free_line = c.get(f"/facturacion/devoluciones/{free_inv['id']}").json()["lines"][0]["id"]
ok(c.post("/facturacion/devoluciones", json={"invoice_id": free_inv["id"], "doc_date": TODAY, "refund_method": "credit",
                                            "lines": [{"source_line_id": free_line, "quantity": 1}]}), "devolución bonificada de $0 permitida")

if failures:
    print(f"\n{len(failures)} fallas: {', '.join(failures)}")
    sys.exit(1)
print("\nTodo bien.")
