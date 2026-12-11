"""Prueba de punta a punta de Compras, Cuentas por pagar y Valuación (FIFO/LIFO/Promedio).

Uso (con la API y el frontend corriendo en KORTEX_SURFACE=client):
    python scripts/smoke_purchases.py
Para verificar el aislamiento del portal de administración (frontend en KORTEX_SURFACE=admin):
    python scripts/smoke_purchases.py --check-admin-surface
"""
import os
import sys
import uuid
from datetime import date, timedelta
from decimal import Decimal

import httpx

API = os.environ.get("KORTEX_API", "http://localhost:3000/api")
RUN = uuid.uuid4().hex[:6].upper()
TODAY = date.today().isoformat()
failures: list[str] = []


def check(label: str, condition: bool, detail=""):
    print(("  ok  " if condition else "  FALLA ") + label + ("" if condition else f" → {detail}"))
    if not condition:
        failures.append(label)


def ok(response: httpx.Response, label: str):
    check(label, response.is_success, f"{response.status_code} {response.text[:200]}")
    return response.json() if response.is_success and response.content else {}


def refused(response: httpx.Response, label: str, codes=(404, 409, 422)):
    check(label, response.status_code in codes, f"{response.status_code} {response.text[:200]}")


def close(a, b, tol=0.001):
    return abs(float(a) - float(b)) <= tol


if "--check-admin-surface" in sys.argv:
    c = httpx.Client(base_url=API, timeout=60)
    refused(c.get("/compras/proveedores"), "API de compras bloqueada en portal admin", codes=(404,))
    web = httpx.Client(base_url=os.environ.get("KORTEX_WEB", "http://localhost:3000"), timeout=60)
    check("página /compras bloqueada en portal admin", web.get("/compras").status_code == 404)
    refused(c.post("/auth/login", json={"email": "direccion@demo.kortex.invalid", "password": "Demo1234!"}),
            "login de empresa bloqueado en portal admin", codes=(403,))
    print("\nTodo bien." if not failures else f"{len(failures)} fallas: " + "; ".join(failures))
    sys.exit(1 if failures else 0)

c = httpx.Client(base_url=API, timeout=120)
ok(c.post("/auth/login", json={"email": os.environ.get("KORTEX_EMAIL", "direccion@demo.kortex.invalid"),
                               "password": os.environ.get("KORTEX_PASSWORD", "Demo1234!")}), "login demo")
other = httpx.Client(base_url=API, timeout=60)
ok(other.post("/auth/login", json={"email": "dueno@techcore.kortex.com", "password": "Demo1234!"}), "login segunda empresa")
ok(c.put("/settings/inventory", json={"valuation_method": "average"}), "valuación inicial en promedio")

stores = {item["name"]: item["id"] for item in c.get("/almacen/almacenes").json()}
store = stores.get("Prueba compras") or ok(c.post("/almacen/almacenes", json={"name": "Prueba compras"}), "crear almacén")["id"]
rate = c.get("/facturacion/tasa").json()["bcv"]

print("Proveedores")
sup = ok(c.post("/compras/proveedores", json={"name": f"Óptica López {RUN}", "tax_id": f"J-{RUN}", "credit_days": 15}), "crear proveedor")
refused(c.post("/compras/proveedores", json={"name": f"optica lopez {RUN}"}), "nombre equivalente rechazado")
refused(other.get(f"/compras/proveedores/{sup['id']}"), "otra empresa no ve el proveedor (404)")
refused(other.put(f"/compras/proveedores/{sup['id']}", json={"name": "Intruso"}), "otra empresa no edita el proveedor (404)")
ok(c.put(f"/compras/proveedores/{sup['id']}", json={"name": f"Óptica López {RUN}", "credit_days": 15}), "editar proveedor sin tocar costos")

prod = ok(c.post("/almacen/productos", json={"sku": f"P-{RUN}", "name": f"Producto {RUN}", "unit_cost": 0, "price": 30, "tax_rate": 16}), "crear producto")
pid = prod["id"]


def stock_of(product_id, client=c):
    return next(row for row in client.get("/almacen/productos").json() if row["id"] == product_id)


def purchase(client, supplier_id, lines, method="credit", warehouse_id=store, **extra):
    return ok(client.post("/compras/documentos", json={"supplier_id": supplier_id, "warehouse_id": warehouse_id, "doc_date": TODAY,
                                                       "payment_method": method, "lines": lines, **extra}), f"crear compra ({method})")


def confirm(client, purchase_id):
    return ok(client.post(f"/compras/documentos/{purchase_id}/confirmar"), f"confirmar compra {purchase_id[:8]}")


print("Compra a crédito, costo promedio e idempotencia de pagos")
p1 = purchase(c, sup["id"], [{"product_id": pid, "quantity": 10, "unit_price": 10}, {"product_id": pid, "quantity": 10, "unit_price": 14}])
confirm(c, p1["id"])
detail = ok(c.get(f"/compras/documentos/{p1['id']}"), "detalle de compra")
check("total compra 240 + 16% = 278,40", close(detail["total"], 278.40), detail.get("total"))
check("vence a los 15 días del proveedor", detail["due_date"] == (date.today() + timedelta(days=15)).isoformat(), detail.get("due_date"))
check("existencia sube a 20", stock_of(pid)["on_hand"] == 20)
check("costo promedio = 12", close(stock_of(pid)["unit_cost"], 12), stock_of(pid).get("unit_cost"))
refused(other.get(f"/compras/documentos/{p1['id']}"), "otra empresa no ve la compra (404)")
refused(c.put(f"/compras/documentos/{p1['id']}", json={"supplier_id": sup["id"], "warehouse_id": store, "doc_date": TODAY,
                                                       "lines": [{"product_id": pid, "quantity": 1, "unit_price": 10}]}),
        "no se edita una compra confirmada (409)")
attempt = f"pago-{RUN}"
pay = ok(c.post("/compras/por-pagar/pagos", json={"supplier_id": sup["id"], "paid_date": TODAY, "currency": "USD", "amount": 300,
                                                  "exchange_rate": rate, "method": "Zelle", "bank": "Chase", "reference": "A1",
                                                  "attempt_id": attempt}), "pago de $300 (deja anticipo a favor)")
again = ok(c.post("/compras/por-pagar/pagos", json={"supplier_id": sup["id"], "paid_date": TODAY, "currency": "USD", "amount": 300,
                                                    "exchange_rate": rate, "method": "Zelle", "bank": "Chase", "reference": "A1",
                                                    "attempt_id": attempt}), "reintento idempotente del pago")
check("el reintento devuelve el mismo pago", again["id"] == pay["id"])
refused(c.post("/compras/por-pagar/pagos", json={"supplier_id": sup["id"], "paid_date": TODAY, "currency": "USD", "amount": 310,
                                                 "exchange_rate": rate, "method": "Zelle", "bank": "Chase", "attempt_id": attempt}),
        "mismo intento con otro monto rechazado (409)", codes=(409,))
zero_ves = c.post("/compras/por-pagar/pagos", json={"supplier_id": sup["id"], "paid_date": TODAY, "currency": "VES", "amount": 1,
                                                     "exchange_rate": 1000, "method": "Efectivo Bs", "attempt_id": f"zero-{RUN}"})
check("pago VES que redondea a USD 0 rechazado por dominio (422)", zero_ves.status_code == 422 and "redondea a cero" in zero_ves.text, zero_ves.text)
refused(c.post("/compras/por-pagar/pagos", json={"supplier_id": sup["id"], "paid_date": TODAY, "currency": "VES", "amount": 10_000_000_000,
                                                 "exchange_rate": 0.000001, "method": "Efectivo Bs", "attempt_id": f"huge-{RUN}"}),
        "equivalente USD desbordado rechazado (422)", codes=(422,))
refused(other.post("/compras/por-pagar/pagos", json={"supplier_id": sup["id"], "paid_date": TODAY, "currency": "USD", "amount": 10,
                                                     "exchange_rate": rate, "method": "Zelle", "bank": "Chase", "attempt_id": f"otro-{RUN}",
                                                     "allocations": [{"purchase_id": p1["id"], "amount_usd": 10}]}),
        "otra empresa no abona a la compra (404)", codes=(404,))
p2 = purchase(c, sup["id"], [{"product_id": pid, "quantity": 1, "unit_price": 50, "tax_rate": 0}])
confirm(c, p2["id"])
app1 = f"apl-{RUN}-1"
first_apply = ok(c.post(f"/compras/por-pagar/pagos/{pay['id']}/aplicar", json={"purchase_id": p2["id"], "amount_usd": 10, "attempt_id": app1}), "aplicar $10 del saldo a favor")
retry_apply = ok(c.post(f"/compras/por-pagar/pagos/{pay['id']}/aplicar", json={"purchase_id": p2["id"], "amount_usd": 10, "attempt_id": app1}), "reintento idempotente de aplicación (200)")
check("el reintento de aplicación devuelve el mismo registro", retry_apply.get("application_id") == first_apply.get("application_id"))
after = ok(c.get(f"/compras/por-pagar/pagos/{pay['id']}"), "detalle tras reintento de aplicación")
applied_total = sum(item["amount_usd"] for item in after["allocations"])
check("aplicar dos veces con el mismo intento no duplica el abono", close(applied_total, 288.40), applied_total)
again2 = ok(c.post("/compras/por-pagar/pagos", json={"supplier_id": sup["id"], "paid_date": TODAY, "currency": "USD", "amount": 300,
                                                     "exchange_rate": rate, "method": "Zelle", "bank": "Chase", "reference": "A1",
                                                     "attempt_id": attempt}), "reintento del alta tras aplicar saldo")
check("reintento del alta tras aplicar devuelve el pago original", again2["id"] == pay["id"])
pay_detail = ok(c.get(f"/compras/por-pagar/pagos/{pay['id']}"), "detalle antes de editar")
ok(c.put(f"/compras/por-pagar/pagos/{pay['id']}", json={"supplier_id": sup["id"], "paid_date": TODAY, "currency": "USD", "amount": 280,
                                                        "exchange_rate": rate, "method": "Zelle", "bank": "Chase", "reference": "EDITADO",
                                                        "base_version": pay_detail["version"]}), "editar pago dentro de 72 h")
again3 = ok(c.post("/compras/por-pagar/pagos", json={"supplier_id": sup["id"], "paid_date": TODAY, "currency": "USD", "amount": 300,
                                                     "exchange_rate": rate, "method": "Zelle", "bank": "Chase", "reference": "A1",
                                                     "attempt_id": attempt}), "reintento del alta tras editar el pago")
check("reintento del alta tras editar devuelve el monto original ($300)", again3["id"] == pay["id"] and close(again3["amount_usd"], 300))
over_pay = c.post("/compras/por-pagar/pagos", json={"supplier_id": sup["id"], "paid_date": TODAY, "currency": "USD", "amount": 400,
                                                    "exchange_rate": rate, "method": "Zelle", "bank": "Chase", "attempt_id": f"over-{RUN}",
                                                    "allocations": [{"purchase_id": p2["id"], "amount_usd": 300}]})
check("abono mayor al saldo rechazado por dominio (422)", over_pay.status_code == 422 and "supera su saldo" in over_pay.text, over_pay.text)
zelle_no_bank = c.post("/compras/por-pagar/pagos", json={"supplier_id": sup["id"], "paid_date": TODAY, "currency": "USD", "amount": 10,
                                                         "exchange_rate": rate, "method": "zelle", "attempt_id": f"zb-{RUN}"})
check("variante 'zelle' sin banco rechazada (422)", zelle_no_bank.status_code == 422 and "banco" in zelle_no_bank.text, zelle_no_bank.text)
manual_attempt = f"manual-{RUN}"
manual_1 = ok(c.post("/compras/por-pagar/pagos", json={"supplier_id": sup["id"], "paid_date": TODAY, "currency": "USD", "amount": 15,
                                                       "exchange_rate": rate, "method": "Zelle", "bank": "Chase", "attempt_id": manual_attempt,
                                                       "allocations": [{"purchase_id": p2["id"], "amount_usd": 15}]}), "pago con abono manual")
manual_2 = ok(c.post("/compras/por-pagar/pagos", json={"supplier_id": sup["id"], "paid_date": TODAY, "currency": "USD", "amount": 15.00,
                                                       "exchange_rate": rate, "method": "Zelle ", "bank": "Chase", "attempt_id": manual_attempt,
                                                       "allocations": [{"purchase_id": p2["id"], "amount_usd": 15}]}),
              "reintento idempotente con abono manual")
check("reintento con abono manual devuelve el mismo pago", manual_1["id"] == manual_2["id"])
refused(c.post("/compras/por-pagar/pagos", json={"supplier_id": sup["id"], "paid_date": TODAY, "currency": "USD", "amount": 5,
                                                 "exchange_rate": rate, "method": "Contado", "attempt_id": f"contado-{RUN}"}),
        "método manual 'Contado' rechazado (422)", codes=(422,))

print("Contado, total cero y redondeo VES")
before_zero = stock_of(pid)["on_hand"]
p_zero = purchase(c, sup["id"], [{"product_id": pid, "quantity": 1, "unit_price": 0, "tax_rate": 0}], method="cash")
confirm(c, p_zero["id"])
check("compra bonificada de contado confirma sin pago", stock_of(pid)["on_hand"] == before_zero + 1 and c.get(f"/compras/documentos/{p_zero['id']}").json()["payment_id"] is None)
p_cash = purchase(c, sup["id"], [{"product_id": pid, "quantity": 1, "unit_price": 10.01, "tax_rate": 0}], method="cash",
                  payment_currency="VES", rate_source="custom", exchange_rate=0.10)
confirm(c, p_cash["id"])
cash_detail = ok(c.get(f"/compras/documentos/{p_cash['id']}"), "compra de contado en VES")
check("pago de contado en VES conserva USD 10,01", cash_detail["payment_id"] is not None and close(cash_detail["total"], 10.01))
cash_pay = ok(c.get(f"/compras/por-pagar/pagos/{cash_detail['payment_id']}"), "detalle del pago automático en VES")
check("monto persistido del pago VES = 1,00 Bs y amount_usd = 10,01", close(cash_pay["amount"], 1.00) and close(cash_pay["amount_usd"], 10.01), cash_pay)
refused(c.post(f"/compras/por-pagar/pagos/{cash_detail['payment_id']}/anular"), "no se anula el pago automático sin anular la compra (422)", codes=(422,))
stmt_sup = ok(c.get(f"/compras/por-pagar/proveedores/{sup['id']}"), "estado de cuenta con pagos")
cash_event = next((e for e in stmt_sup["events"] if e["document"] == cash_pay["number"]), None)
check("estado de cuenta abona el pago completo ($10,01) y no solo el saldo sin usar", cash_event and close(cash_event["credit"], 10.01), cash_event)

print("Resumen y exportación")
summary = ok(c.get("/compras/por-pagar/resumen"), "resumen de cuentas por pagar")
check("resumen incluye la compra abierta p2 y p1 ya saldada", any(row["id"] == p2["id"] for row in summary["purchases"])
      and all(row["id"] != p1["id"] for row in summary["purchases"]))
book = c.post("/compras/exportar", json={"title": "Estado de cuenta: Óptica", "company": "Demo",
                                         "columns": [{"label": "Concepto"}, {"label": "Monto", "align": "right"}],
                                         "rows": [["Compra", "$10,00"]], "totals": [{"label": "Total", "value": "$10,00"}]})
check("exportar con ':' en el título genera XLSX", book.is_success and book.content[:2] == b"PK", book.status_code)
refused(c.post("/compras/exportar", json={"title": "Prueba", "company": "Demo", "columns": [{"label": "A"}], "rows": [["a", "b"]]}),
        "fila con más celdas que columnas rechazada (422)", codes=(422,))
big = "x" * 1_050_000
refused(c.post("/compras/exportar", json={"title": "Prueba", "company": "Demo", "columns": [{"label": "A"}], "rows": [[big]]}),
        "cuerpo mayor de 1 MB rechazado (413)", codes=(413,))

print("Estado de cuenta con 501 movimientos en la misma fecha")
bulk_sup = ok(c.post("/compras/proveedores", json={"name": f"Volumen {RUN}"}), "proveedor de volumen")
bulk_p = purchase(c, bulk_sup["id"], [{"product_id": pid, "quantity": 1, "unit_price": 5000, "tax_rate": 0}])
confirm(c, bulk_p["id"])
created_500 = True
for index in range(500):
    response = c.post("/compras/por-pagar/pagos", json={"supplier_id": bulk_sup["id"], "paid_date": TODAY, "currency": "USD", "amount": 1,
                                                        "exchange_rate": rate, "method": "Efectivo USD", "attempt_id": f"bulk-{RUN}-{index}"})
    created_500 = created_500 and response.is_success
check("500 pagos registrados en la misma fecha", created_500)
stmt = ok(c.get(f"/compras/por-pagar/proveedores/{bulk_sup['id']}"), "estado de cuenta de volumen")
check("501 movimientos en una fecha sin duplicados", len(stmt["events"]) == 501 and len({e["document"] for e in stmt["events"]}) == 501,
      len(stmt["events"]))
chunks = [stmt["events"][i:i + 500] for i in range(0, len(stmt["events"]), 500)]
check("partes de 500 encadenan el saldo", chunks[0][-1]["balance"] == stmt["events"][499]["balance"]
      and len(chunks) == 2 and len(chunks[1]) == 1)
from openpyxl import load_workbook  # noqa: E402
from io import BytesIO  # noqa: E402
excel_parts = []
for part_index, chunk in enumerate(chunks):
    opening = 0 if part_index == 0 else chunks[part_index - 1][-1]["balance"]
    book = c.post("/compras/exportar", json={"title": f"Estado de cuenta (parte {part_index + 1})", "number": bulk_sup["name"],
                                             "filename": f"estado-proveedor-parte-{part_index + 1}-de-2",
                                             "company": "Demo", "blocks": [{"label": "Saldo inicial", "lines": [f"${opening:,.2f}"]}],
                                             "columns": [{"label": "Documento"}, {"label": "Saldo", "align": "right"}],
                                             "rows": [[e["document"], f"${e['balance']:,.2f}"] for e in chunk]})
    check(f"descargar Excel parte {part_index + 1} con nombre único",
          book.is_success and book.content[:2] == b"PK" and f"parte-{part_index + 1}-de-2.xlsx" in book.headers.get("content-disposition", ""),
          book.headers.get("content-disposition"))
    sheet = load_workbook(BytesIO(book.content)).active
    excel_parts.append([cell.value for cell in sheet["A"] if isinstance(cell.value, str) and cell.value.startswith(("COM-", "PAG-"))])
check("los dos Excel descargados cubren los 501 movimientos exactamente una vez",
      len(excel_parts[0]) == 500 and len(excel_parts[1]) == 1 and len(set(excel_parts[0] + excel_parts[1])) == 501)
ok(c.post("/compras/por-pagar/pagos", json={"supplier_id": bulk_sup["id"], "paid_date": TODAY, "currency": "USD", "amount": 4500,
                                            "exchange_rate": rate, "method": "Efectivo USD", "attempt_id": f"bulk-final-{RUN}"}),
   "saldar por completo el proveedor de volumen")
tech_sup = ok(other.post("/compras/proveedores", json={"name": f"Prov Tech {RUN}"}), "proveedor en segunda empresa")
tech_store = ok(other.post("/almacen/almacenes", json={"name": f"Almacén Tech {RUN}"}), "almacén en segunda empresa")["id"]
tech_prod = ok(other.post("/almacen/productos", json={"sku": f"T-{RUN}", "name": f"Tech {RUN}", "unit_cost": 0, "price": 20}), "producto en segunda empresa")
tech_p = purchase(other, tech_sup["id"], [{"product_id": tech_prod["id"], "quantity": 1, "unit_price": 25, "tax_rate": 0}], warehouse_id=tech_store)
confirm(other, tech_p["id"])
ok(other.post("/compras/por-pagar/pagos", json={"supplier_id": tech_sup["id"], "paid_date": TODAY, "currency": "USD", "amount": 25,
                                                "exchange_rate": rate, "method": "Efectivo USD", "attempt_id": f"tech-{RUN}"}), "pago en segunda empresa")
tech_sum = ok(other.get("/compras/por-pagar/resumen"), "resumen de segunda empresa sin compras abiertas")
check("empresa aislada con 0 compras abiertas y pago del mes", tech_sum["purchases"] == []
      and tech_sum["month_paid"]["count"] >= 1 and tech_sum["month_paid"]["amount_usd"] >= 25, tech_sum)

print("Anticipo aplicado después de 72 h")
import asyncio  # noqa: E402
from app.core.db import Session  # noqa: E402
from app.models import SupplierPayment  # noqa: E402
from sqlalchemy import func, select, update  # noqa: E402
from datetime import datetime, timedelta, UTC  # noqa: E402

async def backdate(payment_id):
    from app.core.db import engine

    async with Session() as session:
        await session.execute(update(SupplierPayment).where(SupplierPayment.id == uuid.UUID(payment_id))
                              .values(created_at=datetime.now(UTC) - timedelta(hours=80)))
        await session.commit()
    await engine.dispose()

asyncio.run(backdate(pay["id"]))
old_pay = ok(c.get(f"/compras/por-pagar/pagos/{pay['id']}"), "pago con más de 72 h")
check("el pago de más de 72 h ya no es editable", old_pay["editable"] is False)
stale_edit = c.put(f"/compras/por-pagar/pagos/{pay['id']}", json={"supplier_id": sup["id"], "paid_date": TODAY, "currency": "USD", "amount": 300,
                                                                   "exchange_rate": rate, "method": "Zelle", "bank": "Chase", "base_version": old_pay["version"]})
check("editar pago de más de 72 h rechazado por plazo (422)", stale_edit.status_code == 422 and "ya no se puede editar" in stale_edit.text, stale_edit.text)
adv_sup = ok(c.post("/compras/proveedores", json={"name": f"Anticipo {RUN}"}), "proveedor para anticipo")["id"]
ver_pay = ok(c.post("/compras/por-pagar/pagos", json={"supplier_id": adv_sup, "paid_date": TODAY, "currency": "USD", "amount": 5,
                                                      "exchange_rate": rate, "method": "Efectivo USD", "attempt_id": f"ver-{RUN}"}), "pago para versión optimista")
ver_detail = ok(c.get(f"/compras/por-pagar/pagos/{ver_pay['id']}"), "detalle para versión optimista")
refused(c.put(f"/compras/por-pagar/pagos/{ver_pay['id']}", json={"supplier_id": adv_sup, "paid_date": TODAY, "currency": "USD", "amount": 5,
                                                                 "exchange_rate": rate, "method": "Efectivo USD", "base_version": ver_detail["version"] + 1}),
        "edición con versión obsoleta rechazada (409)", codes=(409,))
asyncio.run(backdate(ver_pay["id"]))
p3 = purchase(c, adv_sup, [{"product_id": pid, "quantity": 1, "unit_price": 20, "tax_rate": 0}])
confirm(c, p3["id"])
ok(c.post(f"/compras/por-pagar/pagos/{ver_pay['id']}/aplicar", json={"purchase_id": p3["id"], "amount_usd": 5, "attempt_id": f"apl72-{RUN}"}),
   "aplicar anticipo de más de 72 h sigue permitido")

print("Valuación FIFO, LIFO y Promedio")
base_prod = ok(c.post("/almacen/productos", json={"sku": f"B-{RUN}", "name": f"Base {RUN}", "unit_cost": 5, "price": 10}), "producto para costo obsoleto")
bp = purchase(c, sup["id"], [{"product_id": base_prod["id"], "quantity": 5, "unit_price": 15, "tax_rate": 0}])
confirm(c, bp["id"])
refused(c.put(f"/almacen/productos/{base_prod['id']}", json={"sku": f"B-{RUN}", "name": f"Base {RUN}", "unit_cost": 9, "base_unit_cost": 5, "price": 10}),
        "corrección con base_unit_cost obsoleto rechazada (409)", codes=(409,))
store_b = ok(c.post("/almacen/almacenes", json={"name": f"Segundo {RUN}"}), "segundo almacén")["id"]
ok(c.post("/almacen/ajustes", json={"product_id": pid, "warehouse_id": store_b, "kind": "entry", "quantity": 4, "unit_cost": 12}), "4 u. en segundo almacén")
ok(c.put("/settings/inventory", json={"valuation_method": "fifo"}), "cambiar a FIFO con stock en dos almacenes")
check("capa base suma los dos almacenes (existencia total coincide)", stock_of(pid)["on_hand"] >= 25)
ok(c.post("/almacen/traslados", json={"product_id": pid, "from_warehouse_id": store_b, "to_warehouse_id": store, "quantity": 4}), "traslado en FIFO")
ok(c.post("/almacen/ajustes", json={"product_id": pid, "warehouse_id": store, "kind": "adjustment", "quantity": 3, "note": "conteo +3"}), "ajuste positivo en FIFO")
sale_adj = ok(c.post("/facturacion/venta-rapida", json={"warehouse_id": store, "lines": [{"product_id": pid, "quantity": 1}],
                                                      "currency": "USD", "method": "Efectivo USD"}), "venta tras traslado y ajuste en FIFO")
ok(c.post(f"/facturacion/documentos/{sale_adj['id']}/anular"), "anular venta tras ajuste FIFO")


async def layer_sum(product_id):
    from app.core.db import engine
    from app.models import InventoryLayer
    async with Session() as session:
        value = await session.scalar(select(func.coalesce(func.sum(InventoryLayer.remaining), 0))
                                     .where(InventoryLayer.product_id == uuid.UUID(product_id), InventoryLayer.active.is_(True)))
    await engine.dispose()
    return value


check("invariante FIFO exacta: stock global == capas activas tras traslado, ajuste y venta",
      close(stock_of(pid)["on_hand"], asyncio.run(layer_sum(pid)), 0.00001), (stock_of(pid)["on_hand"], asyncio.run(layer_sum(pid))))
refused(c.put(f"/almacen/productos/{pid}", json={"sku": f"P-{RUN}", "name": f"Producto {RUN}", "unit_cost": 25, "price": 30, "tax_rate": 16}),
        "no se edita el costo manualmente en FIFO (422)", codes=(422,))
fp = ok(c.post("/almacen/productos", json={"sku": f"F-{RUN}", "name": f"FIFO {RUN}", "unit_cost": 0, "price": 40, "tax_rate": 0}), "producto FIFO")
fid = fp["id"]
fa = purchase(c, sup["id"], [{"product_id": fid, "quantity": 10, "unit_price": 10, "tax_rate": 0}])
confirm(c, fa["id"])
fb = purchase(c, sup["id"], [{"product_id": fid, "quantity": 10, "unit_price": 14, "tax_rate": 0}])
confirm(c, fb["id"])
sale = ok(c.post("/facturacion/venta-rapida", json={"warehouse_id": store, "lines": [{"product_id": fid, "quantity": 12}],
                                                  "currency": "USD", "method": "Efectivo USD"}), "venta de 12 en FIFO")
sale_doc = ok(c.get(f"/facturacion/documentos/{sale['id']}"), "detalle de venta FIFO")
check("costo FIFO de la venta = (10×10 + 2×14)/12 = 10,6667", close(sale_doc["lines"][0]["unit_cost"], 10.6666667), sale_doc["lines"][0])
ok(c.put("/settings/inventory", json={"valuation_method": "lifo"}), "cambiar a LIFO conservando capas")
sale2 = ok(c.post("/facturacion/venta-rapida", json={"warehouse_id": store, "lines": [{"product_id": fid, "quantity": 4}],
                                                   "currency": "USD", "method": "Efectivo USD"}), "venta de 4 en LIFO")
sale2_doc = ok(c.get(f"/facturacion/documentos/{sale2['id']}"), "detalle de venta LIFO")
check("costo LIFO de la venta = 14", close(sale2_doc["lines"][0]["unit_cost"], 14), sale2_doc["lines"][0])
ok(c.put("/settings/inventory", json={"valuation_method": "average"}), "volver a Promedio")
ok(c.put("/settings/inventory", json={"valuation_method": "fifo"}), "volver a FIFO")
ok(c.post(f"/facturacion/documentos/{sale2['id']}/anular"), "anular venta de otro período FIFO")
ok(c.post(f"/facturacion/documentos/{sale['id']}/anular"), "anular primera venta FIFO")
fc_detail = ok(c.get(f"/compras/documentos/{fb['id']}"), "compra intacta en FIFO")
check("costo promedio tras devoluciones FIFO = 12", close(stock_of(fid)["unit_cost"], 12), stock_of(fid).get("unit_cost"))
refused(c.post(f"/compras/documentos/{fa['id']}/anular"), "anular compra con capa ya consumida (422)", codes=(422,))
untouched = purchase(c, sup["id"], [{"product_id": fid, "quantity": 5, "unit_price": 20, "tax_rate": 0}])
confirm(c, untouched["id"])
ok(c.post(f"/compras/documentos/{untouched['id']}/anular"), "anular compra íntegra en FIFO")
check("al anular compra íntegra el costo vuelve a 12", close(stock_of(fid)["unit_cost"], 12), stock_of(fid).get("unit_cost"))

print("Aislamiento en otra empresa")
techcore_products = other.get("/almacen/productos").json()
check("el producto de demo no existe en la otra empresa", all(row["id"] != pid for row in techcore_products))

c.put("/settings/inventory", json={"valuation_method": "average"})
print()
print("Todo bien." if not failures else f"{len(failures)} fallas: " + "; ".join(failures))
sys.exit(1 if failures else 0)
