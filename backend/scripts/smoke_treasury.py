"""Prueba de punta a punta de Caja, bancos y gastos (tesorería) contra una API local con datos de demostración.

Uso (con la API y el frontend corriendo, y DEMO_ENABLED en una base de prueba):
    python scripts/smoke_treasury.py
Variables: KORTEX_API (por defecto http://localhost:3000/api), KORTEX_EMAIL, KORTEX_PASSWORD.
Crea sus propias cuentas, productos, clientes y proveedores con un sufijo único: se puede repetir sin limpiar la base.
Atención: para que la auto-asignación de cobros sea determinista, el script desactiva las cajas USD activas
que no creó (base de demostración; no correr contra datos reales).
"""
import os
import sys
import uuid
from datetime import date, timedelta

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


def balance(account_id):
    accounts = c.get("/tesoreria/cuentas").json()["accounts"]
    return next(item["balance"] for item in accounts if item["id"] == account_id)


ok(c.post("/auth/login", json={"email": os.environ.get("KORTEX_EMAIL", "direccion@demo.kortex.invalid"),
                               "password": os.environ.get("KORTEX_PASSWORD", "Demo1234!")}), "login")

print("Cuentas")
cash_usd = ok(c.post("/tesoreria/cuentas", json={"name": f"Caja {RUN}", "kind": "cash", "currency": "USD", "opening_balance": 100}),
              "caja USD con saldo inicial 100")
cash_bs = ok(c.post("/tesoreria/cuentas", json={"name": f"Caja Bs {RUN}", "kind": "cash", "currency": "VES", "opening_balance": 0}),
             "caja Bs")
bank = ok(c.post("/tesoreria/cuentas", json={"name": f"Banco {RUN}", "kind": "bank", "currency": "VES", "opening_balance": 0}),
          "cuenta bancaria de prueba")
refused(c.post("/tesoreria/cuentas", json={"name": f"Caja {RUN}", "kind": "cash", "currency": "USD"}), "nombre duplicado rechazado")
check("saldo inicial de la caja USD = 100", balance(cash_usd["id"]) == 100, balance(cash_usd["id"]))
for item in c.get("/tesoreria/cuentas").json()["accounts"]:  # corridas previas dejan cajas USD activas: se desactivan
    if item["currency"] == "USD" and item["kind"] == "cash" and item["is_active"] and item["id"] != cash_usd["id"]:
        ok(c.put(f"/tesoreria/cuentas/{item['id']}", json={"is_active": False}), f"desactivar caja vieja «{item['name']}»")

print("Auto-registro de cobros")
store = ok(c.post("/almacen/almacenes", json={"name": f"Tesoro {RUN}", "channel": "wholesale"}), "almacén de prueba")["id"]
product = ok(c.post("/almacen/productos", json={"sku": f"T-{RUN}", "name": f"Tesoro {RUN}", "unit_cost": 10, "price": 20}), "producto de prueba")
ok(c.post("/almacen/ajustes", json={"product_id": product["id"], "warehouse_id": store, "kind": "entry", "quantity": 10, "unit_cost": 10}),
   "existencia para la venta")
customer = ok(c.post("/facturacion/clientes", json={"name": f"Tesoro {RUN}"}), "cliente de prueba")
invoice = ok(c.post("/facturacion/documentos", json={"kind": "invoice", "customer_id": customer["id"], "warehouse_id": store,
                                                     "doc_date": TODAY, "payment_method": "credit",
                                                     "lines": [{"product_id": product["id"], "quantity": 2, "unit_price": 25}]}),
             "nota de entrega a crédito")
ok(c.post(f"/facturacion/documentos/{invoice['id']}/confirmar"), "confirmar nota")
check("la caja USD sigue en 100: el crédito no entra dinero", balance(cash_usd["id"]) == 100, balance(cash_usd["id"]))
ok(c.post("/cxc/cobros", json={"customer_id": customer["id"], "paid_date": TODAY, "currency": "USD", "amount": 30, "exchange_rate": 1,
                               "method": "Efectivo USD"}), "cobro $30 en efectivo")
check("el cobro en efectivo entra solo a la caja USD (130)", balance(cash_usd["id"]) == 130, balance(cash_usd["id"]))
rate = c.get("/facturacion/tasa").json()["bcv"]
ok(c.post("/cxc/cobros", json={"customer_id": customer["id"], "paid_date": TODAY, "currency": "VES", "amount": 939.56,
                               "exchange_rate": rate, "method": "Pago móvil", "bank": f"Banco {RUN}"}), "cobro Bs por el banco")
check("el cobro Bs entra solo a la cuenta del banco", balance(bank["id"]) == 939.56, balance(bank["id"]))
refused(c.post("/cxc/cobros", json={"customer_id": customer["id"], "paid_date": TODAY, "currency": "USD", "amount": 5,
                                    "exchange_rate": 1, "method": "Efectivo USD", "account_id": cash_bs["id"]}),
        "cuenta en otra moneda rechazada")
refused(c.post("/tesoreria/gastos", json={"account_id": cash_usd["id"], "spent_date": TODAY, "currency": "VES", "amount": 100,
                                          "exchange_rate": rate, "description": "moneda distinta"}), "gasto en moneda distinta a la cuenta")

print("Auto-registro de pagos a proveedores")
supplier = ok(c.post("/compras/proveedores", json={"name": f"Tesoro {RUN}"}), "proveedor de prueba")
purchase = ok(c.post("/compras/documentos", json={"supplier_id": supplier["id"], "warehouse_id": store, "doc_date": TODAY,
                                                  "payment_method": "credit",
                                                  "lines": [{"product_id": product["id"], "quantity": 1, "unit_price": 10, "tax_rate": 16}]}),
              "compra a crédito")
ok(c.post(f"/compras/documentos/{purchase['id']}/confirmar"), "confirmar compra")
ok(c.post("/compras/por-pagar/pagos", json={"supplier_id": supplier["id"], "paid_date": TODAY, "currency": "USD", "amount": 10,
                                            "exchange_rate": 1, "method": "Efectivo USD", "attempt_id": f"tes-{RUN}"}),
   "pago $10 en efectivo")
check("el pago sale solo de la caja USD (120)", balance(cash_usd["id"]) == 120, balance(cash_usd["id"]))

print("Gastos")
expense = ok(c.post("/tesoreria/gastos", json={"account_id": cash_usd["id"], "spent_date": TODAY, "currency": "USD", "amount": 15,
                                               "exchange_rate": 1, "category": "Limpieza", "description": "Aseo del local"}),
             "gasto $15 en la caja USD")
check("el gasto baja la caja USD (105)", balance(cash_usd["id"]) == 105, balance(cash_usd["id"]))
ok(c.put(f"/tesoreria/gastos/{expense['id']}", json={"account_id": cash_usd["id"], "spent_date": TODAY, "currency": "USD", "amount": 18,
                                                     "exchange_rate": 1, "category": "Limpieza", "description": "Aseo del local (corregido)"}),
   "editar gasto a $18")
check("la edición refleja (102)", balance(cash_usd["id"]) == 102, balance(cash_usd["id"]))
ok(c.post(f"/tesoreria/gastos/{expense['id']}/anular"), "anular gasto")
check("la anulación repone (120)", balance(cash_usd["id"]) == 120, balance(cash_usd["id"]))

print("Cierre de caja")
day = ok(c.get(f"/tesoreria/cierre?account_id={cash_usd['id']}&day={TODAY}"), "resumen del día")
check("saldo esperado al cierre = 120", day["expected_end"] == 120, day["expected_end"])
closed = ok(c.post("/tesoreria/cierre", json={"account_id": cash_usd["id"], "closing_date": TODAY, "counted_amount": 118}),
            "cerrar la caja con 118 contados")
check("diferencia de −2", closed["difference"] == -2, closed)
again = ok(c.post("/tesoreria/cierre", json={"account_id": cash_usd["id"], "closing_date": TODAY, "counted_amount": 999}),
           "reintento del mismo día")
check("el cierre es idempotente (mismo id y conteo)", again["already_closed"] and again["id"] == closed["id"] and again["counted_amount"] == 118, again)
refused(c.post("/tesoreria/cierre", json={"account_id": bank["id"], "closing_date": TODAY, "counted_amount": 0}),
        "cierre rechazado en cuenta bancaria")
check("un cierre guardado en la lista", len(c.get(f"/tesoreria/cierres?account_id={cash_usd['id']}").json()["closings"]) == 1)

print("Ambigüedad de cajas")
cash_usd_b = ok(c.post("/tesoreria/cuentas", json={"name": f"Caja {RUN} B", "kind": "cash", "currency": "USD"}), "segunda caja USD")
before = (balance(cash_usd["id"]), balance(cash_usd_b["id"]))
ok(c.post("/cxc/cobros", json={"customer_id": customer["id"], "paid_date": TODAY, "currency": "USD", "amount": 7, "exchange_rate": 1,
                               "method": "Efectivo USD"}), "cobro con dos cajas USD")
check("con dos cajas el cobro queda sin asignar", (balance(cash_usd["id"]), balance(cash_usd_b["id"])) == before,
      (balance(cash_usd["id"]), balance(cash_usd_b["id"])))
ok(c.put(f"/tesoreria/cuentas/{cash_usd_b['id']}", json={"is_active": False}), "desactivar la segunda caja USD")
ok(c.post("/cxc/cobros", json={"customer_id": customer["id"], "paid_date": TODAY, "currency": "USD", "amount": 7, "exchange_rate": 1,
                               "method": "Efectivo USD"}), "cobro con una sola caja USD activa")
check("vuelve a entrar solo a la caja principal", balance(cash_usd["id"]) == 127, balance(cash_usd["id"]))

print("Reintentos y validaciones")
g_attempt = f"gasto-{RUN}"
g1 = ok(c.post("/tesoreria/gastos", json={"account_id": cash_usd["id"], "spent_date": TODAY, "currency": "USD", "amount": 5,
                                         "exchange_rate": 1, "description": "Reintento de gasto", "attempt_id": g_attempt}),
        "gasto con intento")
g2 = ok(c.post("/tesoreria/gastos", json={"account_id": cash_usd["id"], "spent_date": TODAY, "currency": "USD", "amount": 5,
                                         "exchange_rate": 1, "description": "Reintento de gasto", "attempt_id": g_attempt}),
        "reintento del mismo gasto")
check("el reintento devuelve el mismo gasto", g1["id"] == g2["id"], (g1, g2))
refused(c.post("/tesoreria/gastos", json={"account_id": cash_usd["id"], "spent_date": TODAY, "currency": "USD", "amount": 9,
                                         "exchange_rate": 1, "description": "otro gasto", "attempt_id": g_attempt}),
        "mismo intento de gasto con otro monto rechazado")
refused(c.post("/cxc/cobros", json={"customer_id": customer["id"], "paid_date": (date.today() + timedelta(days=1)).isoformat(),
                                    "currency": "USD", "amount": 5, "exchange_rate": 1, "method": "Efectivo USD"}),
        "cobro futuro rechazado")
refused(c.post("/tesoreria/cuentas", json={"name": f"caja {RUN}".upper(), "kind": "cash", "currency": "USD"}),
        "nombre de cuenta que solo cambia mayúsculas rechazado")
bank_before = balance(bank["id"])
ok(c.post("/cxc/cobros", json={"customer_id": customer["id"], "paid_date": TODAY, "currency": "VES", "amount": 939.56,
                               "exchange_rate": rate, "method": "Pago móvil", "bank": "Banco no registrado"}),
   "cobro Bs con banco sin cuenta registrada")
check("un banco sin coincidencia queda sin asignar", balance(bank["id"]) == bank_before, balance(bank["id"]))

print("Depósito de financiadora")
deposit_bank = ok(c.post("/tesoreria/cuentas", json={"name": f"Banco LIQ {RUN}", "kind": "bank", "currency": "VES",
                                                    "opening_balance": 0}), "banco exclusivo para depósitos")["id"]
provider = ok(c.post("/financiamiento/proveedores", json={"name": f"Cashea {RUN}", "commission_pct": 5,
                                                         "down_payment_pct": 20, "installments": 2, "interval_days": 14}),
              "financiadora de prueba")
sale = ok(c.post("/financiamiento/ventas", json={
    "provider_id": provider["id"], "customer_name": f"Tesoro {RUN}", "sale_date": TODAY, "down_payment": 20,
    "installments": 2, "lines": [{"product_name": "Equipo", "quantity": 1, "unit_price": 100, "unit_cost": 70}]}),
    "venta manual con dos cuotas")
detail = ok(c.get(f"/financiamiento/ventas/{sale['id']}"), "consultar cuotas")
ids = [item["id"] for item in detail["installments"] if item["number"] > 0]
check("dos cuotas sin la inicial", len(ids) == 2, ids)
deposit = ok(c.post("/depositos", json={"provider_id": provider["id"], "deposit_date": TODAY, "account_id": deposit_bank,
                                       "amount_bs": 1000, "reference": RUN, "installment_ids": ids}), "depositar Bs 1.000")
if deposit:
    history_url = f"/tesoreria/cuentas/{deposit_bank}/movimientos"
    day_url = f"/tesoreria/cierre?account_id={deposit_bank}&day={TODAY}"
    history = ok(c.get(history_url), "historial del depósito")
    book = ok(c.get(day_url), "cierre del día del depósito")
    label = f"Depósito {provider['name']} LIQ-{deposit['number']:05d}"
    for source, rows in (("historial", history["movements"]), ("cierre", book["movements"])):
        check(f"un solo ingreso neto en {source}", len(rows) == 1 and rows[0]["label"] == label
              and rows[0]["kind"] == "income" and rows[0]["amount"] == 1000 and rows[0]["detail"] == RUN, rows)
    balances = (balance(deposit_bank), history["balance"], book["expected_end"])
    check("saldo, historial y cierre suman Bs 1.000", balances == (1000, 1000, 1000), balances)
    ok(c.post(f"/depositos/{deposit['id']}/anular", json={"reason": "Prueba de tesorería"}), "anular depósito")
    book = ok(c.get(day_url), "cierre tras anular")
    history = ok(c.get(history_url), "historial tras anular")
    check("anular retira el ingreso y restablece los saldos", not book["movements"] and not history["movements"]
          and balance(deposit_bank) == history["balance"] == book["expected_end"] == 0, (history, book))

print("Aislamiento entre empresas")
other = httpx.Client(base_url=API, timeout=120)
ok(other.post("/auth/login", json={"email": "dueno@techcore.kortex.com", "password": os.environ.get("KORTEX_PASSWORD", "Demo1234!")}),
   "login de la otra empresa")
their_accounts = other.get("/tesoreria/cuentas").json()["accounts"]
check("la otra empresa no ve estas cuentas", all(RUN not in item["name"] for item in their_accounts), their_accounts)
check("cuenta de otra empresa no accesible", other.get(f"/tesoreria/cuentas/{cash_usd['id']}/movimientos").status_code == 404)

if failures:
    print(f"\n{len(failures)} fallas: {', '.join(failures)}")
    sys.exit(1)
print("\nTodo bien.")
