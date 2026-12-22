"""Prueba de punta a punta de los módulos de Operación contra una API local con datos de demostración.

Uso (con la API corriendo y DEMO_ENABLED en una base de prueba):
    python scripts/smoke_operations.py
Variables: KORTEX_API (por defecto http://localhost:3000/api, con el frontend corriendo), KORTEX_EMAIL, KORTEX_PASSWORD.
Crea sus propios productos y clientes con un sufijo único, así se puede repetir sin limpiar la base.
"""
import os
import sys
import uuid
from pathlib import Path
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


import atexit
from urllib.parse import urlparse
archived_accounts: list[str] = []
LOCAL_API = urlparse(API).hostname in ("localhost", "127.0.0.1")
EMAIL = os.environ.get("KORTEX_EMAIL", "direccion@demo.kortex.invalid")

# Antes de cualquier escritura (incluido el login): API local, base local y empresa de demostración.
# El smoke crea ventas, desactiva cajas y simula históricos: nunca debe apuntar a un entorno real.
if not LOCAL_API:
    raise SystemExit("smoke_operations.py es destructivo: ejecútalo solo contra la demo local (KORTEX_API en localhost o 127.0.0.1).")
if not EMAIL.endswith("@demo.kortex.invalid"):
    raise SystemExit("El smoke solo puede ejecutarse con la empresa de demostración (usuario @demo.kortex.invalid).")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    from app.core.db import engine as check_engine
    if check_engine.url.host not in ("localhost", "127.0.0.1"):
        raise SystemExit("La base configurada no es local: el smoke solo corre contra la base de demostración local.")
finally:
    sys.path.pop(0)

ok(c.post("/auth/login", json={"email": EMAIL, "password": os.environ.get("KORTEX_PASSWORD", "Demo1234!")}), "login")

# La empresa autenticada debe ser la demo y existir en la base local que usan los fixtures directos.
me = ok(c.get("/auth/me"), "datos de la sesión")
DEMO_TENANT = (me.get("tenant") or {}).get("id")
if not (me.get("tenant") or {}).get("is_demo"):
    raise SystemExit("La empresa autenticada no es la de demostración: el smoke solo puede correr contra la demo local.")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    import asyncio
    from sqlalchemy import select
    from app.core.db import Session as CheckSession
    from app.models import Tenant

    async def tenant_exists():
        async with CheckSession() as db:
            result = await db.scalar(select(Tenant.id).where(Tenant.id == DEMO_TENANT))
        await check_engine.dispose()  # el pool no puede reutilizar conexiones entre distintos asyncio.run
        return result

    if asyncio.run(tenant_exists()) is None:
        raise SystemExit("La empresa autenticada no existe en la base local configurada: la API apunta a otro entorno.")
finally:
    sys.path.pop(0)


def restore_accounts():
    pending = []
    while archived_accounts:
        account_id = archived_accounts.pop()
        try:
            response = c.put(f"/tesoreria/cuentas/{account_id}", json={"is_active": True})
            if not response.is_success:
                pending.append(account_id)
        except Exception:
            pending.append(account_id)
    archived_accounts.extend(pending)  # conserva las fallidas para el reintento de atexit
    for account_id in pending:
        check(f"restaurar cuenta {account_id}", False, "la caja quedó desactivada; reactívala en Tesorería")


atexit.register(restore_accounts)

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

print("IVA opcional y serie propia de la caja")
vat_prod = ok(c.post("/almacen/productos", json={"sku": f"V-{RUN}", "name": f"Iva {RUN}", "unit_cost": 60, "price": 100, "tax_rate": 16}), "producto con IVA 16 %")
ok(c.post("/almacen/ajustes", json={"product_id": vat_prod["id"], "warehouse_id": detal, "kind": "entry", "quantity": 10, "unit_cost": 60}), "existencia")
vat_body = {"warehouse_id": detal, "lines": [{"product_id": vat_prod["id"], "quantity": 1}], "currency": "USD", "method": "Efectivo USD"}
with_vat = ok(c.post("/facturacion/venta-rapida", json={**vat_body, "total": 116}), "venta con IVA por defecto")
no_vat_body = {**vat_body, "charge_vat": False, "total": 100, "attempt_id": f"sin-iva-{RUN}"}
no_vat = ok(c.post("/facturacion/venta-rapida", json=no_vat_body), "venta sin IVA")
detail = doc(no_vat["id"])
check("sin IVA: total 100, impuesto 0 y línea al 0 %", no_vat.get("total") == 100 and detail["tax"] == 0 and detail["lines"][0]["tax_rate"] == 0, detail)
check("el producto conserva su 16 %", next(row for row in c.get("/almacen/productos").json() if row["id"] == vat_prod["id"])["tax_rate"] == 16)
check("reintento sin IVA devuelve la misma venta", c.post("/facturacion/venta-rapida", json=no_vat_body).json().get("id") == no_vat["id"])
refused(c.post("/facturacion/venta-rapida", json={**no_vat_body, "charge_vat": True, "total": 116}), "mismo intento con IVA rechazado")
untotaled = {key: value for key, value in no_vat_body.items() if key != "total"}
refused(c.post("/facturacion/venta-rapida", json={**untotaled, "charge_vat": True}), "mismo intento con IVA rechazado aunque no envíe total")
exempt = ok(c.post("/almacen/productos", json={"sku": f"E-{RUN}", "name": f"Exento {RUN}", "unit_cost": 5, "price": 10, "tax_rate": 0}), "producto exento")
ok(c.post("/almacen/ajustes", json={"product_id": exempt["id"], "warehouse_id": detal, "kind": "entry", "quantity": 5, "unit_cost": 5}), "existencia del exento")
exempt_body = {**vat_body, "lines": [{"product_id": exempt["id"], "quantity": 1}], "attempt_id": f"exento-{RUN}"}
exempt_sale = ok(c.post("/facturacion/venta-rapida", json=exempt_body), "venta exenta con IVA activado")
check("reintento exento devuelve la misma venta", c.post("/facturacion/venta-rapida", json=exempt_body).json().get("id") == exempt_sale["id"])
refused(c.post("/facturacion/venta-rapida", json={**exempt_body, "charge_vat": False}), "mismo intento exento con otra elección de IVA rechazado")
refused(c.post("/facturacion/venta-rapida", json={**vat_body, "charge_vat": False, "total": 116}), "sin IVA con el total que lo incluye rechazado")
if providers:
    # La inicial de caja es la mitad: debe salir del total sin IVA y las cuotas sumar ese mismo total.
    no_vat_financed = ok(c.post("/facturacion/venta-rapida", json={**vat_body, "charge_vat": False, "total": 100, "provider_id": provider["id"],
        "financing": {"down_payment": 50, "installments": 3}, "currency": "VES", "method": "Pago móvil", "bank": "Banesco"}), "financiada sin IVA")
    parts = c.get(f"/financiamiento/ventas/{no_vat_financed.get('financed_sale_id')}").json().get("installments", [])
    check("las cuotas suman el total sin IVA", round(sum(part["amount_usd"] for part in parts), 2) == 100, parts)
    # Dos productos, uno exento, con IVA: $126 al cliente, de los que $16 son IVA y $65 costo.
    product_margin = lambda: {row["sku"]: row["expected_margin"] for row in c.get(f"/financiamiento/ventas?start={TODAY}&end={TODAY}").json()["by_product"]}  # noqa: E731
    before = product_margin()
    vat_financed = ok(c.post("/facturacion/venta-rapida", json={**vat_body, "lines": [*vat_body["lines"], {"product_id": exempt["id"], "quantity": 1}],
        "total": 126, "provider_id": provider["id"], "financing": {"down_payment": 63, "installments": 3}, "currency": "VES",
        "method": "Pago móvil", "bank": "Banesco"}), "financiada con IVA y un exento")
    sale = c.get(f"/financiamiento/ventas/{vat_financed.get('financed_sale_id')}").json()
    fee = 126 * sale["commission_pct"] / 100
    check("el IVA no cuenta como margen de la venta", (sale["price"], sale["tax"]) == (126, 16) and abs(sale["expected_margin"] - (45 - fee)) < 0.01, sale)
    plain = c.get(f"/financiamiento/ventas/{no_vat_financed.get('financed_sale_id')}").json()
    check("sin IVA el margen no cambia", plain["tax"] == 0 and abs(plain["expected_margin"] - (40 - plain["commission_pct"])) < 0.01, plain)
    after = product_margin()
    check("por producto, cada uno resta solo su IVA", abs(after.get(vat_prod["sku"], 0) - before.get(vat_prod["sku"], 0) - (40 - fee * 116 / 126)) < 0.01
          and abs(after.get(exempt["sku"], 0) - (5 - fee * 10 / 126)) < 0.01, (before.get(vat_prod["sku"]), after.get(vat_prod["sku"]), after.get(exempt["sku"])))
check("la caja numera en su serie VD y consecutiva", with_vat["number"].startswith("VD-") and int(no_vat["number"][3:]) == int(with_vat["number"][3:]) + 1,
      (with_vat["number"], no_vat["number"]))
note = ok(c.post("/facturacion/documentos", json={"kind": "invoice", "customer_id": retail["id"], "warehouse_id": mayor, "doc_date": TODAY,
                                                  "payment_method": "credit", "lines": [{"product_id": vat_prod["id"], "quantity": 1, "unit_price": 100}]}), "nota de entrega")
till_list = {row["id"]: row for row in c.get("/facturacion/documentos?kind=invoice&retail=true").json()}
note_list = {row["id"]: row for row in c.get("/facturacion/documentos?kind=invoice&retail=false").json()}
check("la última venta de caja encabeza la lista, sobre las NE del mismo día", next(iter(till_list.values()))["number"].startswith("VD-"))
check("una venta de caja sin intento también es al detal", quick["id"] in till_list)
check("la venta de caja sale solo en Ventas al detal", no_vat["id"] in till_list and no_vat["id"] not in note_list)
check("la nota de entrega sale solo en su lista, con número NE", note["id"] in note_list and note["id"] not in till_list and doc(note["id"])["number"].startswith("NE-"))
check("ningún documento está en las dos listas", not set(till_list) & set(note_list) and all(row["retail"] for row in till_list.values()))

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
    archived_accounts.append(extra["id"])
bs_account = next(a["id"] for a in accounts() if a["name"] == "Banesco")
# El banco USD se prepara antes del primer caso que lo necesita, aunque la base no tenga ninguno.
usd_bank_mix = next((a for a in accounts() if a["is_active"] and a["currency"] == "USD" and a["kind"] == "bank"), None)
if usd_bank_mix is None:
    usd_bank_mix = ok(c.post("/tesoreria/cuentas", json={"name": f"Banco Mix USD {RUN}", "kind": "bank", "currency": "USD"}), "banco USD para mixto")


def balances():
    rows = {a["id"]: Decimal(str(a["balance"])) for a in accounts()}
    return rows[usd_account], rows[bs_account]


def mobile(dollars, adjustment="0"):
    amount = (Decimal(dollars) * Decimal(str(rate))).quantize(Decimal(".01"), ROUND_HALF_UP) + Decimal(adjustment)
    return {"method": "Pago móvil", "amount": str(amount), "bank": "Banesco", "reference": RUN}


def dollars(amount):
    return {"method": "Efectivo USD", "amount": amount}


def bs_money(usd_value):
    # Primera etapa del servidor: el saldo en Bs se fija a centésimas antes de aplicar el paso.
    return (Decimal(usd_value) * Decimal(str(rate))).quantize(Decimal(".01"), ROUND_HALF_UP)


def bs_round(usd_value, step):
    target = bs_money(usd_value)
    step = Decimal(step)
    return (target / step).quantize(Decimal("1"), ROUND_HALF_UP) * step


def rounding_usd_of(target_bs, rounded_bs, other_bs=Decimal(0)):
    # Ajuste contable por diferencia de equivalentes acumulados en Bs, derivado de la tasa real.
    dec_rate = Decimal(str(rate))
    return (((Decimal(other_bs) + Decimal(rounded_bs)) / dec_rate).quantize(Decimal(".01"), ROUND_HALF_UP)
            - ((Decimal(other_bs) + Decimal(target_bs)) / dec_rate).quantize(Decimal(".01"), ROUND_HALF_UP))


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
ok(c.post("/almacen/ajustes", json={"product_id": exempt["id"], "warehouse_id": detal, "kind": "entry", "quantity": 30, "unit_cost": 10}), "existencia exenta para redondeo")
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

free_attempt = f"free-{RUN}"
free = ok(c.post(url, json={"warehouse_id": detal, "lines": [{"product_id": exempt["id"], "quantity": 1, "unit_price": 50, "discount_pct": 100}],
                            "payments": [], "attempt_id": free_attempt}), "venta bonificada al 100 % sin cobro")
free_doc = doc(free["id"])
check("la venta al 100 % mueve inventario y queda saldada en $0",
      free_doc["total"] == 0 and all(row["id"] != free["id"] for row in c.get("/cxc/resumen").json()["invoices"]), free_doc)
free_again = ok(c.post(url, json={"warehouse_id": detal, "lines": [{"product_id": exempt["id"], "quantity": 1, "unit_price": 50, "discount_pct": 100}],
                                  "payments": [], "attempt_id": free_attempt}), "reintento idempotente de la venta bonificada")
check("el reintento de la bonificación devuelve la misma nota", free_again.get("id") == free["id"])
check("precio cero manual sin descuento del 100 % rechazado",
      c.post(url, json={"warehouse_id": detal, "lines": [{"product_id": exempt["id"], "quantity": 1, "unit_price": 0}], "payments": []}).status_code == 422)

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
retry_rounded = ok(c.post(url, json={"warehouse_id": detal, "lines": [{"product_id": exempt["id"], "quantity": 1, "unit_price": "10.02"}],
                                     "cash_rounding": "0.05", "payments": [dollars("10.00")], "attempt_id": round_attempt}),
                   "reintento idéntico de venta redondeada a la baja")
check("el reintento idéntico de la venta redondeada devuelve la misma nota", retry_rounded.get("id") == rounded_usd.get("id"), retry_rounded)
check("cambiar solo el paso de redondeo en el reintento devuelve 409",
      c.post(url, json={"warehouse_id": detal, "lines": [{"product_id": exempt["id"], "quantity": 1, "unit_price": "10.02"}],
                        "cash_rounding": "0.5", "payments": [dollars("10.00")], "attempt_id": round_attempt}).status_code == 409)
igtf_round_attempt = f"round-igtf-{RUN}"
igtf_rounded = ok(c.post(url, json={"warehouse_id": detal, "lines": [{"product_id": exempt["id"], "quantity": 1, "unit_price": "10.04"}],
                                    "igtf": True, "cash_rounding": "0.05", "payments": [dollars("10.35")], "attempt_id": igtf_round_attempt}),
                  "redondeo en efectivo USD con IGTF y ajuste +$0,01")
igtf_retry = ok(c.post(url, json={"warehouse_id": detal, "lines": [{"product_id": exempt["id"], "quantity": 1, "unit_price": "10.04"}],
                                   "igtf": True, "cash_rounding": "0.05", "payments": [dollars("10.35")], "attempt_id": igtf_round_attempt}),
                "reintento idéntico con IGTF y redondeo")
check("el efectivo USD con IGTF y redondeo cobra $10,35 y es idempotente",
      igtf_rounded["total"] == 10.35 and doc(igtf_rounded["id"])["cash_rounding"] == 0.01 and igtf_retry.get("id") == igtf_rounded.get("id"),
      (igtf_rounded, igtf_retry))
check("bonificación al 100 % con formato anterior de pago rechazada",
      c.post(url, json={"warehouse_id": detal, "lines": [{"product_id": exempt["id"], "quantity": 1, "unit_price": 50, "discount_pct": 100}],
                        "method": "Efectivo USD"}).status_code == 422)
bank_usd_name = usd_bank_mix["name"]
same_curr_mix = ok(c.post(url, json={"warehouse_id": detal, "lines": [{"product_id": exempt["id"], "quantity": 1, "unit_price": "10.04"}],
                                     "payments": [{"method": "Zelle", "amount": 5, "bank": bank_usd_name}, dollars("5.35")],
                                     "igtf": True, "cash_rounding": "0.05"}),
                   "pago mixto misma moneda Zelle + efectivo USD con IGTF y redondeo")
check("el mixto en USD con IGTF descuenta solo el saldo restante en efectivo ($5 + $5,35)",
      same_curr_mix["total"] == 10.35 and all(row["id"] != same_curr_mix["id"] for row in c.get("/cxc/resumen").json()["invoices"]), same_curr_mix)
check("paso de redondeo no autorizado rechazado",
      c.post(url, json={"warehouse_id": detal, "lines": [{"product_id": exempt["id"], "quantity": 1, "unit_price": "10.02"}],
                        "cash_rounding": "0.03", "payments": [dollars("10.02")]}).status_code == 422)
check("monto manipulado con paso válido rechazado",
      c.post(url, json={"warehouse_id": detal, "lines": [{"product_id": exempt["id"], "quantity": 1, "unit_price": "10.02"}],
                        "cash_rounding": "0.05", "payments": [dollars("9.95")]}).status_code == 422)
up_rounded = ok(c.post(url, json={"warehouse_id": detal, "lines": [{"product_id": exempt["id"], "quantity": 1, "unit_price": "10.03"}],
                                  "cash_rounding": "0.05", "payments": [dollars("10.05")]}), "redondeo al alza a $0,05")
check("el redondeo al alza cobra $10,05 y guarda el ajuste de +$0,02",
      up_rounded["total"] == 10.05 and doc(up_rounded["id"])["cash_rounding"] == 0.02, up_rounded)
# El total en Bs de una venta con efectivo USD redondeado es la conversión del total final cobrado, al céntimo.
for label, sale in [("a la baja", rounded_usd), ("al alza", up_rounded), ("mixto con IGTF", same_curr_mix)]:
    expected_bs = (Decimal(str(sale["total"])) * Decimal(str(rate))).quantize(Decimal(".01"), ROUND_HALF_UP)
    check(f"el total en Bs de la venta {label} equivale a los USD cobrados",
          abs(Decimal(str(doc(sale["id"])["total_bs"])) - expected_bs) < Decimal("0.0001"), doc(sale["id"])["total_bs"])
two_rounded = ok(c.post(url, json={"warehouse_id": detal, "lines": [{"product_id": exempt["id"], "quantity": 2, "unit_price": "5.01"}],
                                  "cash_rounding": "0.05", "payments": [dollars("10.00")]}), "venta redondeada de dos unidades")
returnable_two = ok(c.get(f"/facturacion/devoluciones/{two_rounded['id']}"), "líneas")["lines"]
preview = ok(c.post("/facturacion/devoluciones/previsualizar",
                    json={"invoice_id": two_rounded["id"], "lines": [{"source_line_id": returnable_two[0]["id"], "quantity": 1}]}),
             "previsualizar devolución parcial")
partial = ok(c.post("/facturacion/devoluciones",
                    json={"invoice_id": two_rounded["id"], "doc_date": TODAY,
                          "lines": [{"source_line_id": returnable_two[0]["id"], "quantity": 1}],
                          "refund_method": "credit"}), "devolución parcial de venta redondeada")
check("la devolución parcial no supera lo cobrado ($5,00) y la consulta sugiere el total cobrado",
      partial["total"] == 5.00 and ok(c.get(f"/facturacion/devoluciones/{two_rounded['id']}"), "consulta devoluciones")["total"] == 10.00, partial)
check("la previsualización coincide con la NC registrada y su crédito",
      preview["total"] == partial["total"] and preview["credit_amount"] == partial["credit_amount"] == 5.00, (preview, partial))
returnable = ok(c.get(f"/facturacion/devoluciones/{rounded_usd['id']}"), "líneas devolvibles de la venta redondeada")
refunded = ok(c.post("/facturacion/devoluciones",
                     json={"invoice_id": rounded_usd["id"], "doc_date": TODAY,
                           "lines": [{"source_line_id": returnable["lines"][0]["id"], "quantity": 1}],
                           "refund_method": "cash", "refund_currency": "USD", "refund_amount": 10.00, "refund_rate": rate}), "devolución total de venta redondeada")
check("la devolución total revierte también el redondeo", refunded.get("total") == 10.00, refunded)

round_bs = bs_round("10.02", 1)
ve_cash = [a for a in accounts() if a["is_active"] and a["currency"] == "VES" and a["kind"] == "cash"]
try:
    for extra in ve_cash[1:]:
        ok(c.put(f"/tesoreria/cuentas/{extra['id']}", json={"is_active": False}), "archivar caja Bs adicional")
        archived_accounts.append(extra["id"])
    cash_ves = ve_cash[0] if ve_cash else ok(c.post("/tesoreria/cuentas", json={"name": f"Caja Bs redondeo {RUN}", "kind": "cash", "currency": "VES"}), "caja Bs para redondeo")
    before_bs = next(a["balance"] for a in accounts() if a["id"] == cash_ves["id"])
    rounded_ves = ok(c.post(url, json={"warehouse_id": detal, "lines": [{"product_id": exempt["id"], "quantity": 1, "unit_price": "10.02"}],
                                       "cash_rounding": "1", "payments": [{"method": "Efectivo Bs", "amount": str(round_bs)}]}),
                     "redondeo en efectivo Bs a bolívares enteros")
    receipt_bs = next(row for row in c.get("/cxc/cobros").json() if row["id"] == rounded_ves["payment_id"])
    check("el total en Bs de la nota, el cobro y Tesorería coinciden con los Bs redondeados",
          rounded_ves["total_bs"] == float(round_bs) and receipt_bs["amount"] == float(round_bs)
          and abs(next(a["balance"] for a in accounts() if a["id"] == cash_ves["id"]) - before_bs - float(round_bs)) < 0.01
          and all(row["id"] != rounded_ves["id"] for row in c.get("/cxc/resumen").json()["invoices"]), (rounded_ves, receipt_bs))
    zelle_part = {"method": "Zelle", "amount": 5, "bank": usd_bank_mix["name"]}
    cash_due_bs = bs_round("5.02", 1)
    mixed_rounded = ok(c.post(url, json={"warehouse_id": detal, "lines": [{"product_id": exempt["id"], "quantity": 1, "unit_price": "10.02"}],
                                         "cash_rounding": "1", "payments": [zelle_part, {"method": "Efectivo Bs", "amount": str(cash_due_bs)}]}),
                       "pago mixto Zelle + efectivo Bs redondeado")
    mixed_expected = Decimal("10.02") + rounding_usd_of(bs_money("5.02"), cash_due_bs)
    check("el pago mixto con redondeo en efectivo Bs queda saldado",
          abs(Decimal(str(mixed_rounded["total"])) - mixed_expected) < Decimal("0.0001")
          and all(row["id"] != mixed_rounded["id"] for row in c.get("/cxc/resumen").json()["invoices"]), mixed_rounded)
    # Efectivo Bs con IGTF: el IGTF solo grava los $5 de Zelle ($5,15), y el efectivo Bs cubre solo los $5 restantes.
    cash_bs_only_principal = bs_round("5.00", 1)
    ves_igtf = ok(c.post(url, json={"warehouse_id": detal, "lines": [{"product_id": exempt["id"], "quantity": 1, "unit_price": "10.00"}],
                                    "igtf": True, "cash_rounding": "1",
                                    "payments": [{"method": "Zelle", "amount": "5.15", "bank": usd_bank_mix["name"]},
                                                 {"method": "Efectivo Bs", "amount": str(cash_bs_only_principal)}]}),
                  "pago mixto Zelle + efectivo Bs con IGTF solo en divisas")
    ves_igtf_expected = Decimal("10.15") + rounding_usd_of(bs_money("5.00"), cash_bs_only_principal)
    check("el IGTF en mixto con efectivo Bs se cobra solo en la parte en USD",
          abs(Decimal(str(ves_igtf["total"])) - ves_igtf_expected) < Decimal("0.0001")
          and all(row["id"] != ves_igtf["id"] for row in c.get("/cxc/resumen").json()["invoices"]), ves_igtf)
    # Los $51,50 de Zelle ya incluyen el impuesto de $50 de principal: la base es $50 y el IGTF $1,50 (no $1,55).
    big_cash_bs = bs_round("50", 1)
    big_ves_igtf = ok(c.post(url, json={"warehouse_id": detal, "lines": [{"product_id": exempt["id"], "quantity": 1, "unit_price": "100.00"}],
                                        "igtf": True, "cash_rounding": "1",
                                        "payments": [{"method": "Zelle", "amount": "51.50", "bank": usd_bank_mix["name"]},
                                                     {"method": "Efectivo Bs", "amount": str(big_cash_bs)}]}),
                      "mixto con el IGTF ya incluido en el pago Zelle")
    big_doc = doc(big_ves_igtf["id"])
    big_expected = Decimal("101.50") + rounding_usd_of(bs_money("50"), big_cash_bs)
    check("la base del IGTF es el principal en divisas ($50) y el impuesto $1,50",
          big_doc.get("igtf") == 1.5 and abs(Decimal(str(big_ves_igtf["total"])) - big_expected) < Decimal("0.0001")
          and all(row["id"] != big_ves_igtf["id"] for row in c.get("/cxc/resumen").json()["invoices"]), big_doc)
    # Un pago en divisas que no corresponde a ningún principal + IGTF exacto se rechaza, no deja un céntimo en CxC.
    refused(c.post(url, json={"warehouse_id": detal, "lines": [{"product_id": exempt["id"], "quantity": 1, "unit_price": "10.17"}],
                              "igtf": True, "cash_rounding": "1",
                              "payments": [{"method": "Zelle", "amount": "0.17", "bank": usd_bank_mix["name"]},
                                           {"method": "Efectivo Bs", "amount": str(bs_round("10.00", 1))}]}),
            "pago en divisas no representable con su IGTF rechazado")
    # El múltiplo más cercano puede ser cero: se rechaza con un motivo claro en vez de cuadrar mal la nota.
    refused(c.post(url, json={"warehouse_id": detal, "lines": [{"product_id": exempt["id"], "quantity": 1, "unit_price": "0.02"}],
                              "cash_rounding": "0.05", "payments": [dollars("0.00")]}), "redondeo que dejaría el efectivo en cero rechazado")
    # Otro pago pequeño en Bs junto al efectivo redondeado (2 céntimos de USD para que siempre aplique al menos uno):
    # ningún orden puede dejar un pago en cero ni cambiar el total.
    tiny_other = (Decimal(str(rate)) * Decimal("0.02")).quantize(Decimal(".01"), ROUND_HALF_UP)
    tiny_target = bs_money("10.00") - tiny_other
    tiny_rounded = tiny_target.quantize(Decimal("1"), ROUND_HALF_UP)
    tiny_mobile = {"method": "Pago móvil", "amount": str(tiny_other), "bank": "Banesco", "reference": RUN}
    tiny_expected = Decimal("10.00") + rounding_usd_of(tiny_target, tiny_rounded, tiny_other)
    for order_name, payments in [
        ("efectivo primero", [{"method": "Efectivo Bs", "amount": str(tiny_rounded)}, tiny_mobile]),
        ("pago móvil primero", [tiny_mobile, {"method": "Efectivo Bs", "amount": str(tiny_rounded)}]),
    ]:
        tiny = ok(c.post(url, json={"warehouse_id": detal, "lines": [{"product_id": exempt["id"], "quantity": 1, "unit_price": "10.00"}],
                                    "cash_rounding": "1", "payments": payments}), f"mixto en Bs con pago pequeño ({order_name})")
        check(f"el orden {order_name} con otro pago en Bs pequeño queda saldado",
              abs(Decimal(str(tiny["total"])) - tiny_expected) < Decimal("0.0001")
              and all(row["id"] != tiny["id"] for row in c.get("/cxc/resumen").json()["invoices"]), tiny)
    # Límite de la revisión: un pago en Bs de un solo céntimo junto al efectivo redondeado, en ambos órdenes.
    cent_other = (Decimal(str(rate)) * Decimal("0.0067")).quantize(Decimal(".01"), ROUND_HALF_UP)
    cent_target = bs_money("1.67") - cent_other
    cent_rounded = (cent_target / 5).quantize(Decimal("1"), ROUND_HALF_UP) * 5
    cent_mobile = {"method": "Pago móvil", "amount": str(cent_other), "bank": "Banesco", "reference": RUN}
    cent_expected = Decimal("1.67") + rounding_usd_of(cent_target, cent_rounded, cent_other)
    for order_name, payments in [
        ("efectivo primero", [{"method": "Efectivo Bs", "amount": str(cent_rounded)}, cent_mobile]),
        ("pago móvil primero", [cent_mobile, {"method": "Efectivo Bs", "amount": str(cent_rounded)}]),
    ]:
        cent_sale = ok(c.post(url, json={"warehouse_id": detal, "lines": [{"product_id": exempt["id"], "quantity": 1, "unit_price": "1.67"}],
                                         "cash_rounding": "5", "payments": payments}), f"efectivo Bs con pago de un céntimo ({order_name})")
        check(f"el pago de un céntimo conserva su asignación ({order_name})",
              abs(Decimal(str(cent_sale["total"])) - cent_expected) < Decimal("0.0001")
              and all(row["id"] != cent_sale["id"] for row in c.get("/cxc/resumen").json()["invoices"]), cent_sale)
    # Permutaciones de tres abonos en Bs: el reparto de céntimos no depende del orden (restos mayores).
    ok(c.post("/almacen/ajustes", json={"product_id": exempt["id"], "warehouse_id": detal, "kind": "entry", "quantity": 20, "unit_cost": 10}),
       "existencia para los casos límite en Bs")
    abono_a = (Decimal(str(rate)) * Decimal("0.006")).quantize(Decimal(".01"), ROUND_HALF_UP)
    abono_c = (Decimal(str(rate)) * Decimal("0.016")).quantize(Decimal(".01"), ROUND_HALF_UP)
    abonos_total = abono_a * 2 + abono_c
    multi_target = bs_money("1.00") - abonos_total
    multi_rounded = (multi_target / 5).quantize(Decimal("1"), ROUND_HALF_UP) * 5
    multi_expected = Decimal("1.00") + rounding_usd_of(multi_target, multi_rounded, abonos_total)

    def abono(amount):
        return {"method": "Pago móvil", "amount": str(amount), "bank": "Banesco", "reference": RUN}

    multi_cash = {"method": "Efectivo Bs", "amount": str(multi_rounded)}
    for permutation in [[abono_a, abono_a, abono_c], [abono_a, abono_c, abono_a], [abono_c, abono_a, abono_a]]:
        for cash_first in (False, True):
            parts = [abono(value) for value in permutation]
            payments = ([multi_cash] + parts) if cash_first else (parts + [multi_cash])
            multi = ok(c.post(url, json={"warehouse_id": detal, "lines": [{"product_id": exempt["id"], "quantity": 1, "unit_price": "1.00"}],
                                         "cash_rounding": "5", "payments": payments}),
                       f"tres abonos en Bs (efectivo primero={cash_first})")
            check("los tres abonos aplican al menos un céntimo y la venta queda saldada",
                  abs(Decimal(str(multi["total"])) - multi_expected) < Decimal("0.0001")
                  and all(row["id"] != multi["id"] for row in c.get("/cxc/resumen").json()["invoices"]), multi)
    # Efectivo en Bs pequeño redondeado junto a un abono grande: su céntimo no puede desaparecer por el residual.
    small_cash = max(Decimal(5), ((Decimal(str(rate)) * Decimal("0.0056")) / 5).quantize(Decimal("1"), ROUND_HALF_UP) * 5)
    small_target = small_cash - 1
    small_other = bs_money("1.00") - small_target
    small_expected = Decimal("1.00") + rounding_usd_of(small_target, small_cash, small_other)
    small_mobile = {"method": "Pago móvil", "amount": str(small_other), "bank": "Banesco", "reference": RUN}
    for order_name, payments in [
        ("efectivo primero", [{"method": "Efectivo Bs", "amount": str(small_cash)}, small_mobile]),
        ("pago móvil primero", [small_mobile, {"method": "Efectivo Bs", "amount": str(small_cash)}]),
    ]:
        small = ok(c.post(url, json={"warehouse_id": detal, "lines": [{"product_id": exempt["id"], "quantity": 1, "unit_price": "1.00"}],
                                     "cash_rounding": "5", "payments": payments}), f"efectivo Bs pequeño con abono grande ({order_name})")
        check(f"el efectivo pequeño conserva su céntimo ({order_name})",
              abs(Decimal(str(small["total"])) - small_expected) < Decimal("0.0001")
              and all(row["id"] != small["id"] for row in c.get("/cxc/resumen").json()["invoices"]), small)
    # Efectivo USD redondeado con tres abonos en Bs: el reparto también aplica a este tipo de efectivo.
    usd_cash_target = Decimal("1.00") - (abonos_total / Decimal(str(rate))).quantize(Decimal(".01"), ROUND_HALF_UP)
    usd_cash = (usd_cash_target / Decimal("0.05")).quantize(Decimal("1"), ROUND_HALF_UP) * Decimal("0.05")
    usd_expected = Decimal("1.00") + (usd_cash - usd_cash_target).quantize(Decimal(".01"), ROUND_HALF_UP)
    for label, permutation, cash_first in [("6,6,16 al final", [abono_a, abono_a, abono_c], False),
                                           ("6,16,6 al final", [abono_a, abono_c, abono_a], False),
                                           ("6,6,16 efectivo primero", [abono_a, abono_a, abono_c], True)]:
        parts = [abono(value) for value in permutation]
        payments = ([dollars(str(usd_cash))] + parts) if cash_first else (parts + [dollars(str(usd_cash))])
        usd_mix = ok(c.post(url, json={"warehouse_id": detal, "lines": [{"product_id": exempt["id"], "quantity": 1, "unit_price": "1.00"}],
                                       "cash_rounding": "0.05", "payments": payments}), f"efectivo USD redondeado con abonos Bs ({label})")
        check(f"los abonos en Bs conservan su céntimo ({label})",
              abs(Decimal(str(usd_mix["total"])) - usd_expected) < Decimal("0.0001")
              and all(row["id"] != usd_mix["id"] for row in c.get("/cxc/resumen").json()["invoices"]), usd_mix)
    # Seis pagos válidos llegan hasta Tesorería (register_payment admite el reparto).
    six_abono = (Decimal(str(rate)) * Decimal("0.02")).quantize(Decimal(".01"), ROUND_HALF_UP)
    six_other = six_abono * 5
    six_target = bs_money("1.02") - six_other
    six_cash = (six_target / 5).quantize(Decimal("1"), ROUND_HALF_UP) * 5
    six_expected = Decimal("1.02") + rounding_usd_of(six_target, six_cash, six_other)
    six = ok(c.post(url, json={"warehouse_id": detal, "lines": [{"product_id": exempt["id"], "quantity": 1, "unit_price": "1.02"}],
                               "cash_rounding": "5",
                               "payments": [abono(six_abono) for _ in range(5)] + [{"method": "Efectivo Bs", "amount": str(six_cash)}]}),
             "seis pagos con redondeo llegan a Tesorería")
    check("los seis recibos quedan aplicados sin saldo",
          abs(Decimal(str(six["total"])) - six_expected) < Decimal("0.0001") and len(six["payment_ids"]) == 6
          and all(row["id"] != six["id"] for row in c.get("/cxc/resumen").json()["invoices"]), six)
    # Reparto unitario con los importes exactos de la revisión, sin depender de la tasa del día.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    try:
        from itertools import permutations
        from app.api.operations import split_bs_equivalents
        for permutation in sorted(set(permutations([Decimal("6"), Decimal("6"), Decimal("16")]))):
            shares = split_bs_equivalents(list(permutation), Decimal("1000"), Decimal("0.03"))
            check(f"reparto unitario de tres abonos {permutation}", shares == [Decimal("0.01")] * 3, shares)
        shares = split_bs_equivalents([Decimal("896"), Decimal("5")], Decimal("900"), Decimal("1.00"))
        check("reparto unitario con efectivo pequeño en Bs", shares == [Decimal("0.99"), Decimal("0.01")], shares)
        # Seis pagos sin reparto válido: la desviación superaría lo que register_payment admite.
        check("reparto imposible de seis pagos se detecta",
              split_bs_equivalents([Decimal("5")] * 5 + [Decimal("995")], Decimal("1000"), Decimal("1.02")) is None)
    finally:
        sys.path.pop(0)
    for order_name, payments in [
        ("efectivo primero", [dollars("5.35"), {"method": "Zelle", "amount": 5, "bank": usd_bank_mix["name"]}]),
        ("efectivo último", [{"method": "Zelle", "amount": 5, "bank": usd_bank_mix["name"]}, dollars("5.35")]),
    ]:
        both_orders = ok(c.post(url, json={"warehouse_id": detal, "lines": [{"product_id": exempt["id"], "quantity": 1, "unit_price": "10.04"}],
                                            "igtf": True, "cash_rounding": "0.05", "payments": payments}),
                         f"pago mixto USD con IGTF ({order_name})")
        check(f"el orden {order_name} cobra $10,35 sin duplicar el IGTF", both_orders["total"] == 10.35, both_orders)
    # Reintentos históricos y transición de devoluciones antiguas: escriben directo en la base, solo si API y base son locales.
    patched = []
    restore_rows = None
    if LOCAL_API:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        try:
            import asyncio
            from sqlalchemy import select, update
            from app.core.db import Session as DbSession, engine as db_engine
            from app.models import Payment, Return, SalesDocument

            if db_engine.url.host not in ("localhost", "127.0.0.1"):
                # La URL del proxy no basta: se valida el destino real de la conexión antes de escribir.
                print("  omitido: la base configurada no es local; no se simulan históricos")
            else:
                async def patch_row(model, row_id, values):
                    async with DbSession() as db:
                        row = await db.scalar(select(model).where(model.id == row_id))
                        patched.append((model, row_id, {key: getattr(row, key) for key in values}))
                        await db.execute(update(model).where(model.id == row_id).values(**values))
                        await db.commit()
                    await db_engine.dispose()

                async def restore_rows():
                    # Al terminar, las ventas y recibos de prueba vuelven a sus valores coherentes originales.
                    async with DbSession() as db:
                        for model, row_id, values in reversed(patched):
                            await db.execute(update(model).where(model.id == row_id).values(**values))
                        await db.commit()
                    await db_engine.dispose()
                    patched.clear()

                # $0,10: 10,02 redondea a 10,00 igual que con $0,05, así que solo cambia el paso guardado.
                legacy_attempt = f"legacy-round-{RUN}"
                legacy_round = ok(c.post(url, json={"warehouse_id": detal, "lines": [{"product_id": exempt["id"], "quantity": 1, "unit_price": "10.02"}],
                                                   "cash_rounding": "0.05", "payments": [dollars("10.00")], "attempt_id": legacy_attempt}), "venta para paso histórico")
                asyncio.run(patch_row(SalesDocument, legacy_round["id"], {"cash_rounding_step": Decimal("0.1")}))
                legacy_retry = ok(c.post(url, json={"warehouse_id": detal, "lines": [{"product_id": exempt["id"], "quantity": 1, "unit_price": "10.02"}],
                                                    "cash_rounding": "0.1", "payments": [dollars("10.00")], "attempt_id": legacy_attempt}),
                                  "reintento de paso histórico $0,10")
                check("el reintento con paso histórico persistido no devuelve 409", legacy_retry.get("id") == legacy_round["id"])

                # Bs 50, paso de la primera versión: se guarda la venta tal como la habría dejado esa versión.
                dec_rate = Decimal(str(rate))
                target_bs = bs_money("10.02")
                rounded50 = (target_bs / 50).quantize(Decimal("1"), ROUND_HALF_UP) * 50
                rounding50_usd = rounding_usd_of(target_bs, rounded50)
                ves50_attempt = f"legacy-ves50-{RUN}"
                ves50 = ok(c.post(url, json={"warehouse_id": detal, "lines": [{"product_id": exempt["id"], "quantity": 1, "unit_price": "10.02"}],
                                             "cash_rounding": "1", "payments": [{"method": "Efectivo Bs", "amount": str(round_bs)}], "attempt_id": ves50_attempt}),
                           "venta para paso histórico Bs 50")
                asyncio.run(patch_row(SalesDocument, ves50["id"], {"cash_rounding_step": Decimal("50"), "cash_rounding": rounding50_usd,
                                                                   "cash_rounding_bs": rounded50 - target_bs}))
                # El recibo histórico también fue por el múltiplo de Bs 50 que cobró esa versión.
                asyncio.run(patch_row(Payment, ves50["payment_id"], {"amount": rounded50}))
                ves50_retry = ok(c.post(url, json={"warehouse_id": detal, "lines": [{"product_id": exempt["id"], "quantity": 1, "unit_price": "10.02"}],
                                                   "cash_rounding": "50", "payments": [{"method": "Efectivo Bs", "amount": str(rounded50)}], "attempt_id": ves50_attempt}),
                                 "reintento de paso histórico Bs 50")
                check("el paso histórico Bs 50 conserva la misma nota", ves50_retry.get("id") == ves50["id"], ves50_retry)

                # La versión anterior validaba el equivalente en USD: admitía cobros en Bs que no son múltiplo del paso.
                odd_attempt = f"legacy-odd-{RUN}"
                odd = ok(c.post(url, json={"warehouse_id": detal, "lines": [{"product_id": exempt["id"], "quantity": 1, "unit_price": "10.00"}],
                                           "cash_rounding": "1", "payments": [{"method": "Efectivo Bs", "amount": str(bs_round("10.00", 1))}],
                                           "attempt_id": odd_attempt}), "venta para cobro histórico en Bs")
                odd_cash = bs_money("10.00") - Decimal("0.40")
                asyncio.run(patch_row(SalesDocument, odd["id"], {"cash_rounding": Decimal("0"), "cash_rounding_bs": Decimal("-0.40")}))
                asyncio.run(patch_row(Payment, odd["payment_id"], {"amount": odd_cash}))
                odd_retry = ok(c.post(url, json={"warehouse_id": detal, "lines": [{"product_id": exempt["id"], "quantity": 1, "unit_price": "10.00"}],
                                                 "cash_rounding": "1", "payments": [{"method": "Efectivo Bs", "amount": str(odd_cash)}], "attempt_id": odd_attempt}),
                               "reintento de cobro histórico que no es múltiplo del paso")
                check("el cobro histórico en Bs se reconoce sin recalcular la fórmula", odd_retry.get("id") == odd["id"], odd_retry)

                # Transición: una devolución parcial de la versión anterior no descontaba el ajuste de redondeo.
                hist = ok(c.post(url, json={"warehouse_id": detal, "lines": [{"product_id": exempt["id"], "quantity": 1, "unit_price": "10.20"},
                                                                            {"product_id": exempt["id"], "quantity": 1, "unit_price": "0.04"}],
                                            "cash_rounding": "0.5", "payments": [dollars("10.00")]}), "venta para devolución histórica")
                hist_lines = ok(c.get(f"/facturacion/devoluciones/{hist['id']}"), "líneas de la venta histórica")["lines"]
                first_nc = ok(c.post("/facturacion/devoluciones", json={"invoice_id": hist["id"], "doc_date": TODAY,
                                                                        "lines": [{"source_line_id": hist_lines[0]["id"], "quantity": 1}], "refund_method": "credit"}),
                              "devolución parcial previa")
                check("la devolución parcial nueva prorratea el ajuste ($9,96)", first_nc.get("total") == 9.96, first_nc)
                asyncio.run(patch_row(Return, first_nc["id"], {"total": Decimal("10.20")}))
                final_nc = c.post("/facturacion/devoluciones", json={"invoice_id": hist["id"], "doc_date": TODAY,
                                                                     "lines": [{"source_line_id": hist_lines[1]["id"], "quantity": 1}], "refund_method": "credit"})
                check("una nota con exceso histórico exige regularización antes de más devoluciones",
                      final_nc.status_code == 422 and "regulariza" in final_nc.text, final_nc.text[:200])
                refused(c.post("/facturacion/devoluciones/previsualizar",
                               json={"invoice_id": hist["id"], "lines": [{"source_line_id": hist_lines[1]["id"], "quantity": 1}]}),
                        "la previsualización también bloquea el exceso histórico")
                frozen = ok(c.get(f"/facturacion/devoluciones/detalle/{first_nc['id']}"), "detalle de la NC histórica")
                check("el exceso histórico queda congelado y marcado para regularización",
                      frozen["unapplied_credit"] == 0 and frozen["requires_regularization"] is True, frozen)
        finally:
            if restore_rows is not None and patched:
                asyncio.run(restore_rows())  # revierte los fixtures incluso si un caso falló a mitad
            sys.path.pop(0)
finally:
    restore_accounts()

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
