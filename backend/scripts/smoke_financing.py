"""Prueba de punta a punta de las ventas financiadas por niveles (Cashea y similares) contra una API local de prueba.

Uso (con la API y el frontend corriendo): python scripts/smoke_financing.py
Variables: KORTEX_API (por defecto http://localhost:3000/api), KORTEX_EMAIL, KORTEX_PASSWORD.
Crea su propia financiadora, cuenta, producto y cliente con un sufijo único.
"""
import os
import sys
import uuid
from datetime import date

import httpx

API = os.environ.get("KORTEX_API", "http://localhost:3000/api")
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


def balance(account_id):
    return next(item["balance"] for item in c.get("/tesoreria/cuentas").json()["accounts"] if item["id"] == account_id)


ok(c.post("/auth/login", json={"email": os.environ.get("KORTEX_EMAIL", "direccion@demo.kortex.invalid"),
                               "password": os.environ.get("KORTEX_PASSWORD", "Demo1234!")}), "login")

print("Financiadora con niveles")
LEVELS = [{"name": "Nivel 1 · Semilla", "down_payment_pct": 60, "installments": [3]},
          {"name": "Nivel 3 · Hoja", "down_payment_pct": 40, "installments": [12, 3, 6, 9, 6]}]
base = {"name": f"Cashea {RUN}", "commission_pct": 5, "down_payment_pct": 60, "installments": 3, "interval_days": 14}
refused(c.post("/financiamiento/proveedores", json={**base, "levels": [LEVELS[0], LEVELS[0]]}), "niveles con el mismo nombre rechazados")
refused(c.post("/financiamiento/proveedores", json={**base, "levels": [{**LEVELS[0], "installments": [0]}]}), "cuotas fuera de 1 a 24 rechazadas")
refused(c.post("/financiamiento/proveedores", json={**base, "levels": [{**LEVELS[0], "name": "   "}]}), "nivel sin nombre rechazado")
everything = ok(c.post("/financiamiento/proveedores", json={**base, "name": f"Todo {RUN}",
                                                            "levels": [{"name": "Todas", "down_payment_pct": 0, "installments": list(range(24, 0, -1))}]}),
                "nivel con las 24 cuotas posibles")
check("las 24 cuotas quedan ordenadas", everything.get("levels", [{}])[0].get("installments") == list(range(1, 25)), everything)
provider = ok(c.post("/financiamiento/proveedores", json={**base, "levels": LEVELS}), "crear financiadora con 2 niveles")
check("las cuotas de un nivel quedan ordenadas y sin repetir", provider.get("levels", [{}, {}])[1].get("installments") == [3, 6, 9, 12], provider)
listed = next((item for item in ok(c.get("/facturacion/financiadoras"), "financiadoras para la caja") if item["id"] == provider["id"]), {})
check("la caja ve los niveles sin la comisión", len(listed.get("levels", [])) == 2 and "commission_pct" not in listed, listed)

print("Preparación")
bank = ok(c.post("/tesoreria/cuentas", json={"name": f"Banco F{RUN}", "kind": "bank", "currency": "VES", "opening_balance": 0}), "cuenta bancaria")
usd_bank = ok(c.post("/tesoreria/cuentas", json={"name": f"USD {RUN}", "kind": "bank", "currency": "USD", "opening_balance": 0}), "banco USD")
store = ok(c.post("/almacen/almacenes", json={"name": f"Financia {RUN}", "channel": "retail"}), "almacén")["id"]
product = ok(c.post("/almacen/productos", json={"sku": f"F-{RUN}", "name": f"Financia {RUN}", "unit_cost": 60, "price": 100, "tax_rate": 0}), "producto de $100")
ok(c.post("/almacen/ajustes", json={"product_id": product["id"], "warehouse_id": store, "kind": "entry", "quantity": 5, "unit_cost": 60}), "existencia 5")
customer = ok(c.post("/facturacion/clientes", json={"name": f"Financia {RUN}"}), "cliente")
rate = c.get("/facturacion/tasa").json()["bcv"]

print("Caja: condiciones copiadas de la financiadora")
attempt = f"fin-{RUN}"
sale_body = {"warehouse_id": store, "customer_id": customer["id"], "lines": [{"product_id": product["id"], "quantity": 1}],
             "provider_id": provider["id"], "currency": "VES", "method": "Pago móvil", "bank": f"Banco F{RUN}", "attempt_id": attempt,
             "financing": {"level": "Nivel 3 · Hoja", "down_payment": 50, "installments": 6, "provider_ref": f"ORD-{RUN}"}}
refused(c.post("/facturacion/venta-rapida", json={**sale_body, "attempt_id": f"z{attempt}", "method": "Zelle"}),
        "Zelle en bolívares rechazado")
refused(c.post("/facturacion/venta-rapida", json={**sale_body, "attempt_id": f"x{attempt}", "financing": {"down_payment": 100.01}}),
        "inicial mayor que el total rechazada")
refused(c.post("/facturacion/venta-rapida", json={**sale_body, "attempt_id": f"b{attempt}", "bank": "Banco que no existe"}),
        "banco que no es una cuenta de Tesorería rechazado")
refused(c.post("/facturacion/venta-rapida", json={**sale_body, "attempt_id": f"r{attempt}", "rate": rate + 1}),
        "tasa distinta a la que vio el cajero rechazada")
quick = ok(c.post("/facturacion/venta-rapida", json={**sale_body, "rate": rate}), "venta de $100 con inicial flexible de $50 en 6 cuotas")
sale = ok(c.get(f"/financiamiento/ventas/{quick.get('financed_sale_id')}"), "venta financiada creada")
plan = sale.get("installments", [])
check("guarda nivel y número de orden", sale.get("level") == "Nivel 3 · Hoja" and sale.get("provider_ref") == f"ORD-{RUN}", sale)
check("inicial de $50 cobrada y 6 cuotas que suman $50", len(plan) == 7 and plan[0]["amount_usd"] == 50 and plan[0]["paid_date"] == TODAY
      and abs(sum(item["amount_usd"] for item in plan[1:]) - 50) < 0.001, plan)
down_bs = plan[0]["paid_bs"] if plan else None
check("la inicial entra al banco nombrado", down_bs and abs(balance(bank["id"]) - down_bs) < 0.001, (balance(bank["id"]), down_bs))
day = ok(c.get(f"/tesoreria/cierre?account_id={bank['id']}&day={TODAY}"), "movimientos del día del banco")
check("el día muestra la inicial financiada", any(item["label"].startswith("Inicial financiada") for item in day.get("movements", [])), day)
again = ok(c.post("/facturacion/venta-rapida", json=sale_body), "reintento del mismo intento")
check("el reintento devuelve la misma venta", again.get("id") == quick.get("id"), again)
refused(c.post("/facturacion/venta-rapida", json={**sale_body, "financing": {**sale_body["financing"], "installments": 3}}),
        "el mismo intento con otras condiciones se rechaza")
refused(c.post("/facturacion/venta-rapida", json={**sale_body, "currency": "USD", "method": "Efectivo USD", "bank": None}),
        "el mismo intento con otra forma de pago de la inicial se rechaza")
note = ok(c.get(f"/facturacion/documentos/{quick.get('id')}"), "nota de entrega de la venta")
check("la nota guarda las condiciones", (note.get("financing_terms") or {}).get("down_payment") == "50.00", note.get("financing_terms"))

print("Cobro de cuota y deshacer")
first = plan[1]
ok(c.patch(f"/financiamiento/cuotas/{first['id']}", json={"paid_date": TODAY, "payment_method": "Transferencia Bs", "bank": f"Banco F{RUN}"}),
   "cobrar la cuota 1 por el banco")
refused(c.patch(f"/financiamiento/cuotas/{plan[2]['id']}", json={"paid_date": TODAY, "payment_method": "Pago móvil", "bank": "Banco que no existe"}),
        "cuota a un banco que no es una cuenta de Tesorería rechazada")
paid = next(item for item in c.get(f"/financiamiento/ventas/{sale['id']}").json()["installments"] if item["id"] == first["id"])
check("la cuota también entra al banco", abs(balance(bank["id"]) - down_bs - paid["paid_bs"]) < 0.001, balance(bank["id"]))
ok(c.patch(f"/financiamiento/cuotas/{first['id']}", json={"paid_date": None}), "deshacer la cuota 1")
quota = f"/financiamiento/cuotas/{plan[2]['id']}"
zelle = {"paid_date": TODAY, "payment_method": "Zelle", "bank": f"USD {RUN}"}
for invalid in (None, "Desconocido", "Efectivo USD"):
    refused(c.patch(quota, json={**zelle, "payment_method": invalid}), f"banco con método {invalid} rechazado")
refused(c.patch(quota, json={**zelle, "bank": f"Banco F{RUN}"}), "Zelle rechaza banco en Bs")
ok(c.patch(quota, json=zelle), "cobrar en Zelle")
check("Zelle entra al banco en USD", balance(usd_bank["id"]) == plan[2]["amount_usd"])
refused(c.patch(quota, json=zelle), "rechaza repetir el cobro")
ok(c.patch(quota, json={"paid_date": None}), "deshacer Zelle")
check("se revierte el saldo USD", balance(usd_bank["id"]) == 0)
ok(c.patch(f"/financiamiento/cuotas/{plan[0]['id']}", json={"paid_date": None}), "deshacer la inicial")
check("el banco vuelve a cero", balance(bank["id"]) == 0, balance(bank["id"]))
ok(c.post(f"/facturacion/documentos/{quick['id']}/anular"), "anular la venta sin cobros")
replay = c.post("/facturacion/venta-rapida", json=sale_body)
check("reintentar una venta anulada avisa que se anuló", replay.status_code == 409 and "anul" in replay.text, replay.text[:200])

print("Facturación: nota financiada con condiciones")
draft = ok(c.post("/facturacion/documentos", json={
    "kind": "invoice", "customer_id": customer["id"], "warehouse_id": store, "doc_date": TODAY, "payment_method": "financed",
    "provider_id": provider["id"], "financing_terms": {"level": "Nivel 1 · Semilla", "down_payment": 30, "installments": 3},
    "lines": [{"product_id": product["id"], "quantity": 1, "unit_price": 100}]}), "borrador financiado con inicial de $30")
quote = ok(c.post("/facturacion/documentos", json={
    "kind": "quote", "customer_id": customer["id"], "warehouse_id": store, "doc_date": TODAY, "payment_method": "financed",
    "provider_id": provider["id"], "financing_terms": {"installments": 9}, "lines": [{"product_id": product["id"], "quantity": 1, "unit_price": 100}]}),
    "cotización financiada")
converted = ok(c.post(f"/facturacion/documentos/{quote['id']}/convertir", json={"kind": "order"}), "cotización → pedido")
check("la conversión conserva las condiciones", (ok(c.get(f"/facturacion/documentos/{converted.get('id')}"), "pedido convertido")
                                                  .get("financing_terms") or {}).get("installments") == 9)
ok(c.post(f"/facturacion/documentos/{draft['id']}/confirmar"), "confirmar la nota financiada")
billed_id = c.get(f"/facturacion/documentos/{draft['id']}").json()["financed_sale_id"]
billed = c.get(f"/financiamiento/ventas/{billed_id}").json()
check("usa la inicial y las cuotas de la nota", [item["amount_usd"] for item in billed["installments"]] == [30, 23.34, 23.33, 23.33], billed["installments"])
check("la inicial de la nota queda por cobrar", billed["installments"][0]["paid_date"] is None)

print("Registro manual en Ventas financiadas")
manual = ok(c.post("/financiamiento/ventas", json={
    "provider_id": provider["id"], "customer_name": f"Manual {RUN}", "sale_date": TODAY, "down_payment": 20, "installments": 4,
    "level": "Nivel 3 · Hoja", "provider_ref": f"M-{RUN}", "lines": [{"product_name": "Equipo", "quantity": 1, "unit_price": 100, "unit_cost": 70}]}),
    "venta manual con inicial de $20 en 4 cuotas")
detail = c.get(f"/financiamiento/ventas/{manual.get('id')}").json()
check("venta manual con sus condiciones", [item["amount_usd"] for item in detail["installments"]] == [20, 20, 20, 20, 20]
      and detail["level"] == "Nivel 3 · Hoja", detail["installments"])
ok(c.patch(f"/financiamiento/cuotas/{detail['installments'][0]['id']}", json={"paid_date": TODAY, "payment_method": "Transferencia Bs", "bank": f"Banco F{RUN}"}),
   "cobrar la inicial de la venta manual")
refused(c.delete(f"/financiamiento/ventas/{manual['id']}"), "no se borra una venta manual con cobros")
ok(c.patch(f"/financiamiento/cuotas/{detail['installments'][0]['id']}", json={"paid_date": None}), "deshacer ese cobro")
ok(c.delete(f"/financiamiento/ventas/{manual['id']}"), "borrar la venta manual sin cobros")

print("\nTodo bien." if not failures else f"\n{len(failures)} fallas: {failures}")
sys.exit(1 if failures else 0)
