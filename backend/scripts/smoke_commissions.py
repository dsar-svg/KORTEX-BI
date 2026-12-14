"""Prueba de punta a punta del tabulador y cálculo de Comisiones.

Uso (con API y frontend corriendo): python scripts/smoke_commissions.py
Crea sus propios productos, almacén, vendedor, ventas y devolución con un sufijo único.
"""
import os
import sys
import uuid
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import httpx

API = os.environ.get("KORTEX_API", "http://localhost:3000/api")
RUN = uuid.uuid4().hex[:6].upper()
TODAY = datetime.now(ZoneInfo("America/Caracas")).date()
YESTERDAY = TODAY - timedelta(days=1)
failures = []
c = httpx.Client(base_url=API, timeout=120)


def check(label, condition, detail=""):
    print(("  ok  " if condition else "  FALLA ") + label + ("" if condition else f" → {detail}"))
    if not condition:
        failures.append(label)


def ok(response, label):
    check(label, response.is_success, f"{response.status_code} {response.text[:250]}")
    return response.json() if response.is_success and response.content else {}


def refused(response, label, code=None):
    expected = (code,) if code is not None else (403, 404, 409, 422)
    check(label, response.status_code in expected, f"{response.status_code} {response.text[:250]}")


def calculation(start, end=TODAY, seller=None):
    seller = seller or SELLER
    return ok(c.get(f"/comisiones/calculo?start={start}&end={end}&salesperson={seller}"), f"cálculo {start} a {end}")


def close(actual, expected):
    return abs(float(actual) - expected) < 0.005


if "--check-admin-surface" in sys.argv:
    refused(c.get("/comisiones/planes"), "API de Comisiones bloqueada en portal admin", 404)
    pages = httpx.Client(base_url=API.removesuffix("/api"), timeout=120)
    refused(pages.get("/comisiones"), "página de Comisiones bloqueada en portal admin", 404)
    refused(pages.get("/comisiones/tabulador"), "tabulador bloqueado en portal admin", 404)
    if failures:
        sys.exit(1)
    print("\nTodo bien.")
    sys.exit(0)


ok(c.post("/auth/login", json={"email": os.environ.get("KORTEX_EMAIL", "direccion@demo.kortex.invalid"),
                               "password": os.environ.get("KORTEX_PASSWORD", "Demo1234!")}), "login")
store_name = f"Comisiones {RUN}"
store = ok(c.post("/almacen/almacenes", json={"name": store_name, "channel": "retail"}), "almacén")["id"]
products = {}
for code, cost, price in (("A", 10, 20), ("B", 15, 20), ("C", 30, 20)):
    product = ok(c.post("/almacen/productos", json={"sku": f"COM-{code}-{RUN}", "name": f"Producto {code} {RUN}",
                                                    "unit_cost": cost, "price": price}), f"producto {code}")
    products[code] = product
    ok(c.post("/almacen/ajustes", json={"product_id": product["id"], "warehouse_id": store, "kind": "entry",
                                       "quantity": 20, "unit_cost": cost}), f"inventario {code}")
products["D"] = ok(c.post("/almacen/productos", json={"sku": f"COM-D-{RUN}", "name": f"Producto D {RUN}",
                                                    "unit_cost": 0.075, "price": 0.15}), "producto D para redondeo")
ok(c.post("/almacen/ajustes", json={"product_id": products["D"]["id"], "warehouse_id": store, "kind": "entry",
                                   "quantity": 20, "unit_cost": 0.075}), "inventario D")
customer = ok(c.post("/facturacion/clientes", json={"name": f"Cliente Comisiones {RUN}"}), "cliente")["id"]
SELLER = f"Vendedor {RUN}"
rules = [{"min_margin_pct": 0, "commission_pct": 2}, {"min_margin_pct": 30, "commission_pct": 5},
         {"min_margin_pct": 40, "commission_pct": 10}]
plan = ok(c.post("/comisiones/planes", json={"salesperson": SELLER, "valid_from": "2020-01-01", "rules": rules}), "crear tabulador")
check("tres tramos ordenados", len(plan.get("rules", [])) == 3, plan)
refused(c.post("/comisiones/planes", json={"salesperson": SELLER, "valid_from": "2020-01-01", "rules": rules}),
        "misma vigencia duplicada rechazada", 409)
refused(c.post("/comisiones/planes", json={"salesperson": "Otro", "valid_from": "2020-01-01",
                                          "rules": [rules[0], rules[0]]}), "tramos duplicados rechazados", 422)
check("vendedor disponible para facturar", SELLER in c.get("/facturacion/vendedores").json())

print("Venta anterior y devolución en el período siguiente")
old = ok(c.post("/facturacion/documentos", json={"kind": "invoice", "customer_id": customer, "warehouse_id": store,
                                                "doc_date": str(YESTERDAY), "payment_method": "credit", "salesperson": SELLER,
                                                "lines": [{"product_id": products["A"]["id"], "quantity": 2, "unit_price": 20}]}),
         "venta de ayer: 2 A, margen 50 %")
ok(c.post(f"/facturacion/documentos/{old['id']}/confirmar"), "confirmar venta anterior")
yesterday = calculation(YESTERDAY, YESTERDAY)
check("ayer: venta neta 40, utilidad 20 y comisión 4",
      close(yesterday["totals"]["net"], 40) and close(yesterday["totals"]["profit"], 20) and close(yesterday["totals"]["commission"], 4), yesterday["totals"])
line_id = ok(c.get(f"/facturacion/devoluciones/{old['id']}"), "línea devolvible")["lines"][0]["id"]
ok(c.post("/facturacion/devoluciones", json={"invoice_id": old["id"], "doc_date": str(TODAY), "refund_method": "credit",
                                             "lines": [{"source_line_id": line_id, "quantity": 1}]}), "devolver 1 A hoy")
today_return = calculation(TODAY, TODAY)
check("hoy: reverso de venta 20, utilidad 10 y comisión 2",
      close(today_return["totals"]["net"], -20) and close(today_return["totals"]["profit"], -10)
      and close(today_return["totals"]["commission"], -2), today_return["totals"])
check("el reverso conserva margen y tasa de la venta original",
      today_return["entries"][0]["kind"] == "return" and close(today_return["entries"][0]["margin_pct"], 50)
      and close(today_return["entries"][0]["commission_pct"], 10), today_return["entries"])
unchanged = calculation(YESTERDAY, YESTERDAY)
check("el cálculo de ayer no cambia por la devolución de hoy", close(unchanged["totals"]["commission"], 4), unchanged["totals"])

print("Tramos por producto y venta rápida")
current = ok(c.post("/facturacion/documentos", json={"kind": "invoice", "customer_id": customer, "warehouse_id": store,
                                                    "doc_date": str(TODAY), "payment_method": "credit", "salesperson": SELLER,
                                                    "lines": [{"product_id": products["A"]["id"], "quantity": 1, "unit_price": 20},
                                                              {"product_id": products["B"]["id"], "quantity": 1, "unit_price": 20},
                                                              {"product_id": products["C"]["id"], "quantity": 1, "unit_price": 20}]}),
             "venta actual: margen 50 %, 25 % y −50 %")
ok(c.post(f"/facturacion/documentos/{current['id']}/confirmar"), "confirmar venta actual")
quick = ok(c.post("/facturacion/venta-rapida", json={"customer_id": customer, "warehouse_id": store, "salesperson": SELLER,
                                                    "currency": "USD", "method": "Efectivo USD", "attempt_id": f"com-{RUN}",
                                                    "lines": [{"product_id": products["B"]["id"], "quantity": 1, "unit_price": 20}]}),
           "venta rápida con vendedor")
check("la venta rápida guarda el vendedor", c.get(f"/facturacion/documentos/{quick['id']}").json().get("salesperson") == SELLER)
quick_retry = ok(c.post("/facturacion/venta-rapida", json={"customer_id": customer, "warehouse_id": store, "salesperson": SELLER.upper(),
                                                          "currency": "USD", "method": "Efectivo USD", "attempt_id": f"com-{RUN}",
                                                          "lines": [{"product_id": products["B"]["id"], "quantity": 1, "unit_price": 20}]}),
                 "reintento con otra grafía del mismo vendedor")
check("el reintento devuelve la venta original", quick_retry.get("id") == quick["id"], quick_retry)
result = calculation(YESTERDAY, TODAY)
# Ayer +4; devolución −2; hoy A $2, B $0,40, C $0; venta rápida B $0,40.
check("total neto de todos los movimientos = 4,80", close(result["totals"]["commission"], 4.8), result["totals"])
by_sku = {}
for entry in result["entries"]:
    by_sku.setdefault(entry["sku"], []).append(entry)
check("A con margen 50 % cobra 10 %", any(close(row["commission"], 2) for row in by_sku.get(products["A"]["sku"], []) if row["kind"] == "sale"), by_sku)
check("B con margen 25 % cobra 2 %", len(by_sku.get(products["B"]["sku"], [])) == 2
      and all(close(row["commission_pct"], 2) for row in by_sku[products["B"]["sku"]]), by_sku)
check("C con margen negativo no genera comisión", len(by_sku.get(products["C"]["sku"], [])) == 1
      and all(close(row["commission"], 0) and close(row["commission_pct"], 0) for row in by_sku[products["C"]["sku"]]), by_sku)
check("los detalles suman el resumen", close(sum(float(row["commission"]) for row in result["entries"]), float(result["totals"]["commission"])))
future = ok(c.post("/comisiones/planes", json={"salesperson": SELLER, "valid_from": str(TODAY + timedelta(days=1)),
                                              "rules": [{"min_margin_pct": 0, "commission_pct": 100}]}), "vigencia futura")
check("una vigencia futura no altera ventas anteriores", close(calculation(YESTERDAY, TODAY)["totals"]["commission"], 4.8))
updated_rules = [dict(rule) for rule in rules]
updated_rules[-1]["commission_pct"] = 12
refused(c.put(f"/comisiones/planes/{plan['id']}", json={"salesperson": SELLER, "valid_from": "2020-01-01", "rules": updated_rules}),
        "tabulador con ventas calculadas no se puede reescribir", 409)
ok(c.put(f"/comisiones/planes/{future['id']}", json={"salesperson": SELLER, "valid_from": str(TODAY + timedelta(days=1)),
                                                    "rules": [{"min_margin_pct": 0, "commission_pct": 99}]}),
   "tabulador futuro sin ventas sí se puede editar")
edited = calculation(YESTERDAY, TODAY)
check("los intentos de edición no alteran la comisión fijada", close(edited["totals"]["commission"], 4.8), edited["totals"])

print("Devoluciones retrofechadas con redondeo acumulativo")
cents_invoice = ok(c.post("/facturacion/documentos", json={"kind": "invoice", "customer_id": customer, "warehouse_id": store,
                                                          "doc_date": str(YESTERDAY), "payment_method": "credit", "salesperson": SELLER,
                                                          "lines": [{"product_id": products["D"]["id"], "quantity": 3, "unit_price": 0.15}]}),
                   "venta de 3 × $0,15 al 10 %")
ok(c.post(f"/facturacion/documentos/{cents_invoice['id']}/confirmar"), "confirmar venta de centavos")
cent_line = c.get(f"/facturacion/devoluciones/{cents_invoice['id']}").json()["lines"][0]["id"]
first_return = ok(c.post("/facturacion/devoluciones", json={"invoice_id": cents_invoice["id"], "doc_date": str(TODAY),
                                                           "refund_method": "credit", "lines": [{"source_line_id": cent_line, "quantity": 1}]}),
                  "primera NC registrada, fechada hoy")
second_return = ok(c.post("/facturacion/devoluciones", json={"invoice_id": cents_invoice["id"], "doc_date": str(YESTERDAY),
                                                            "refund_method": "credit", "lines": [{"source_line_id": cent_line, "quantity": 1}]}),
                   "segunda NC registrada, retrofechada a ayer")
entries = calculation(YESTERDAY, TODAY)["entries"]
first_entry = next(row for row in entries if row["number"] == first_return["number"])
second_entry = next(row for row in entries if row["number"] == second_return["number"])
check("la primera NC conserva su reverso de 0,02 aunque la segunda sea retrofechada", close(first_entry["commission"], -0.02), first_entry)
check("la segunda NC recibe el delta acumulado de 0,01 en ayer", close(second_entry["commission"], -0.01), second_entry)

print("Tabulador retroactivo sobre una NC ya registrada (COMM-01)")
LATE = f"Vendedor tardío {RUN}"
odd = ok(c.post("/facturacion/documentos", json={"kind": "invoice", "customer_id": customer, "warehouse_id": store,
                                                "doc_date": str(YESTERDAY), "payment_method": "credit", "salesperson": LATE,
                                                "lines": [{"product_id": products["D"]["id"], "quantity": 1, "unit_price": 0.335},
                                                          {"product_id": products["D"]["id"], "quantity": 1, "unit_price": 0.335}]}),
         "venta sin tabulador: dos líneas de $0,335")
ok(c.post(f"/facturacion/documentos/{odd['id']}/confirmar"), "confirmar venta sin tabulador")
odd_lines = c.get(f"/facturacion/devoluciones/{odd['id']}").json()["lines"]
late_returns = [ok(c.post("/facturacion/devoluciones", json={"invoice_id": odd["id"], "doc_date": str(TODAY), "refund_method": "credit",
                                                             "lines": [{"source_line_id": row["id"], "quantity": 1}]}), f"NC de la línea {index}")
                for index, row in enumerate(odd_lines, start=1)]
ok(c.post("/comisiones/planes", json={"salesperson": LATE, "valid_from": "2020-01-01",
                                      "rules": [{"min_margin_pct": 0, "commission_pct": 10}]}), "primer tabulador, retroactivo")
late_entries = calculation(YESTERDAY, TODAY, LATE)["entries"]
for item in late_returns:
    entry = next(row for row in late_entries if row["number"] == item["number"] and row["kind"] == "return")
    check(f"{item['number']} conserva su neto oficial {item['subtotal']} tras el tabulador",
          close(entry["net"], -float(item["subtotal"])) and float(entry["commission_pct"]) > 0, (entry, item["subtotal"]))

print("Anulaciones como contra-movimientos")
ok(c.post(f"/facturacion/devoluciones/{second_return['id']}/anular"), "anular hoy la NC retrofechada")
yesterday_after = calculation(YESTERDAY, YESTERDAY)["entries"]
check("la NC anulada conserva su movimiento original en ayer",
      any(row["number"] == second_return["number"] and row["kind"] == "return" and close(row["commission"], -0.01)
          for row in yesterday_after), yesterday_after)
today_after = calculation(TODAY, TODAY)["entries"]
check("la anulación repone 0,01 hoy sin borrar ayer",
      any(row["number"] == second_return["number"] and row["kind"] == "return_cancellation" and close(row["commission"], 0.01)
          for row in today_after), today_after)
cancelled_sale = ok(c.post("/facturacion/documentos", json={"kind": "invoice", "customer_id": customer, "warehouse_id": store,
                                                            "doc_date": str(YESTERDAY), "payment_method": "credit", "salesperson": SELLER,
                                                            "lines": [{"product_id": products["A"]["id"], "quantity": 1, "unit_price": 20}]}),
                    "venta de ayer que se anulará hoy")
ok(c.post(f"/facturacion/documentos/{cancelled_sale['id']}/confirmar"), "confirmar venta a anular")
ok(c.post(f"/facturacion/documentos/{cancelled_sale['id']}/anular"), "anular venta hoy")
yesterday_sale = calculation(YESTERDAY, YESTERDAY)["entries"]
today_sale = calculation(TODAY, TODAY)["entries"]
check("la venta anulada conserva su comisión original en ayer",
      any(row["document_id"] == cancelled_sale["id"] and row["kind"] == "sale" and close(row["commission"], 2)
          for row in yesterday_sale), yesterday_sale)
check("la anulación de venta revierte 2 hoy",
      any(row["document_id"] == cancelled_sale["id"] and row["kind"] == "sale_cancellation" and close(row["commission"], -2)
          for row in today_sale), today_sale)
draft = ok(c.post("/facturacion/documentos", json={"kind": "invoice", "customer_id": customer, "warehouse_id": store,
                                                  "doc_date": str(YESTERDAY), "payment_method": "credit", "salesperson": SELLER,
                                                  "lines": [{"product_id": products["A"]["id"], "quantity": 1, "unit_price": 20}]}),
           "borrador de ayer que nunca se confirmó")
ok(c.post(f"/facturacion/documentos/{draft['id']}/anular"), "anular borrador")
all_entries = calculation(YESTERDAY, TODAY)["entries"]
check("el borrador anulado no genera venta ni reverso", all(row["document_id"] != draft["id"] for row in all_entries))
future = ok(c.post("/facturacion/documentos", json={"kind": "invoice", "customer_id": customer, "warehouse_id": store,
                                                   "doc_date": str(TODAY + timedelta(days=2)), "payment_method": "credit", "salesperson": SELLER,
                                                   "lines": [{"product_id": products["A"]["id"], "quantity": 1, "unit_price": 20}]}),
           "borrador futuro permitido")
refused(c.post(f"/facturacion/documentos/{future['id']}/confirmar"), "confirmación futura rechazada", 422)
ok(c.post(f"/facturacion/documentos/{future['id']}/anular"), "anular borrador futuro")

print("Precisión del margen y cuadre con el subtotal")
precision_seller = f"Precisión {RUN}"
ok(c.post("/comisiones/planes", json={"salesperson": precision_seller, "valid_from": "2020-01-01",
                                     "rules": [{"min_margin_pct": 0, "commission_pct": 2},
                                               {"min_margin_pct": 20.05, "commission_pct": 9}]}), "tabulador con tramo 20,05 %")
for code, cost, price in (("E", 8.004, 10.005), ("F", 0, 0.335)):
    products[code] = ok(c.post("/almacen/productos", json={"sku": f"COM-{code}-{RUN}", "name": f"Producto {code} {RUN}",
                                                          "unit_cost": cost, "price": price, "tax_rate": 0}), f"producto {code}")
    ok(c.post("/almacen/ajustes", json={"product_id": products[code]["id"], "warehouse_id": store, "kind": "entry",
                                       "quantity": 10, "unit_cost": cost}), f"inventario {code}")
exact_invoice = ok(c.post("/facturacion/documentos", json={"kind": "invoice", "customer_id": customer, "warehouse_id": store,
                                                          "doc_date": str(TODAY), "payment_method": "credit", "salesperson": precision_seller,
                                                          "lines": [{"product_id": products["E"]["id"], "quantity": 1, "unit_price": 10.005,
                                                                     "tax_rate": 0}]}), "venta con margen exacto 20 %")
ok(c.post(f"/facturacion/documentos/{exact_invoice['id']}/confirmar"), "confirmar margen exacto")
shares_invoice = ok(c.post("/facturacion/documentos", json={"kind": "invoice", "customer_id": customer, "warehouse_id": store,
                                                           "doc_date": str(TODAY), "payment_method": "credit", "salesperson": precision_seller,
                                                           "lines": [{"product_id": products["F"]["id"], "quantity": 1, "unit_price": 0.335, "tax_rate": 0},
                                                                     {"product_id": products["F"]["id"], "quantity": 1, "unit_price": 0.335, "tax_rate": 0}]}),
                    "dos líneas de 0,335 cuyo subtotal es 0,67")
ok(c.post(f"/facturacion/documentos/{shares_invoice['id']}/confirmar"), "confirmar reparto de centavos")
precision_entries = calculation(TODAY, TODAY, precision_seller)["entries"]
exact_entry = next(row for row in precision_entries if row["document_id"] == exact_invoice["id"])
check("el margen exacto 20 % queda en el tramo 2 %, no en 20,05 %",
      close(exact_entry["margin_pct"], 20) and close(exact_entry["commission_pct"], 2) and close(exact_entry["commission"], 0.20), exact_entry)
share_entries = [row for row in precision_entries if row["document_id"] == shares_invoice["id"]]
check("el detalle de las dos líneas suma exactamente 0,67",
      len(share_entries) == 2 and close(sum(float(row["net"]) for row in share_entries), 0.67), share_entries)
share_line = c.get(f"/facturacion/devoluciones/{shares_invoice['id']}").json()["lines"][0]["id"]
share_return = ok(c.post("/facturacion/devoluciones", json={"invoice_id": shares_invoice["id"], "doc_date": str(TODAY),
                                                           "refund_method": "credit", "lines": [{"source_line_id": share_line, "quantity": 1}]}),
                  "devolver la primera línea repartida")
return_entry = next(row for row in calculation(TODAY, TODAY, precision_seller)["entries"]
                    if row["number"] == share_return["number"] and row["kind"] == "return")
check("el neto revertido cuadra con el subtotal oficial de la NC", close(-return_entry["net"], share_return["subtotal"]),
      (return_entry, share_return))

print("Orden de líneas y margen extremo")
order_seller = f"Orden {RUN}"
ok(c.post("/comisiones/planes", json={"salesperson": order_seller, "valid_from": "2020-01-01",
                                     "rules": [{"min_margin_pct": 0, "commission_pct": 0},
                                               {"min_margin_pct": 100, "commission_pct": 100}]}), "tabulador de orden")
for code, cost in (("H", 0), ("I", 0.005)):
    products[code] = ok(c.post("/almacen/productos", json={"sku": f"COM-{code}-{RUN}", "name": f"Producto {code} {RUN}",
                                                          "unit_cost": cost, "price": 0.005, "tax_rate": 0}), f"producto {code}")
    ok(c.post("/almacen/ajustes", json={"product_id": products[code]["id"], "warehouse_id": store, "kind": "entry",
                                       "quantity": 10, "unit_cost": cost}), f"inventario {code}")
order_totals = []
for number, lines in enumerate((("H", "I"), ("I", "H")), start=1):
    invoice = ok(c.post("/facturacion/documentos", json={"kind": "invoice", "customer_id": customer, "warehouse_id": store,
                                                        "doc_date": str(TODAY), "payment_method": "credit", "salesperson": order_seller,
                                                        "lines": [{"product_id": products[code]["id"], "quantity": 1, "unit_price": 0.005,
                                                                   "tax_rate": 0} for code in lines]}), f"venta con orden {number}")
    ok(c.post(f"/facturacion/documentos/{invoice['id']}/confirmar"), f"confirmar orden {number}")
    order_entries = calculation(TODAY, TODAY, order_seller)["entries"]
    order_totals.append(sum(float(row["commission"]) for row in order_entries if row["document_id"] == invoice["id"]))
check("reordenar líneas no cambia la comisión total", close(order_totals[0], order_totals[1]))
products["G"] = ok(c.post("/almacen/productos", json={"sku": f"COM-G-{RUN}", "name": f"Margen extremo {RUN}",
                                                    "unit_cost": 10000, "price": 0.0001, "tax_rate": 0}), "producto de margen extremo")
ok(c.post("/almacen/ajustes", json={"product_id": products["G"]["id"], "warehouse_id": store, "kind": "entry",
                                   "quantity": 1, "unit_cost": 10000}), "inventario de margen extremo")
extreme = ok(c.post("/facturacion/documentos", json={"kind": "invoice", "customer_id": customer, "warehouse_id": store,
                                                    "doc_date": str(TODAY), "payment_method": "credit", "salesperson": SELLER,
                                                    "lines": [{"product_id": products["G"]["id"], "quantity": 1, "unit_price": 0.0001,
                                                               "discount_pct": 99.999, "tax_rate": 0}]}), "venta de margen extremo")
ok(c.post(f"/facturacion/documentos/{extreme['id']}/confirmar"), "confirmar margen extremo sin desbordar")
extreme_entry = next(row for row in calculation(TODAY, TODAY)["entries"] if row["document_id"] == extreme["id"])
check("el margen extremo queda registrado y sin comisión", extreme_entry["margin_pct"] < -9999999999999 and close(extreme_entry["commission"], 0), extreme_entry)
products["J"] = ok(c.post("/almacen/productos", json={"sku": f"COM-J-{RUN}", "name": f"Monto grande {RUN}",
                                                    "unit_cost": 1, "price": 1000000, "tax_rate": 0}), "producto de monto grande")
ok(c.post("/almacen/ajustes", json={"product_id": products["J"]["id"], "warehouse_id": store, "kind": "entry",
                                   "quantity": 10000000000, "unit_cost": 1}), "inventario de monto grande")
large = ok(c.post("/facturacion/documentos", json={"kind": "invoice", "customer_id": customer, "warehouse_id": store,
                                                  "doc_date": str(TODAY), "payment_method": "credit", "salesperson": SELLER,
                                                  "lines": [{"product_id": products["J"]["id"], "quantity": 10000000000,
                                                             "unit_price": 1000000, "tax_rate": 0}]}), "venta con monto derivado grande")
ok(c.post(f"/facturacion/documentos/{large['id']}/confirmar"), "confirmar monto derivado grande sin desbordar")
large_entry = next(row for row in calculation(TODAY, TODAY)["entries"] if row["document_id"] == large["id"])
check("la instantánea admite el producto cantidad × precio", large_entry["net"] == 10000000000000000.00, large_entry)

print("Permisos y aislamiento entre empresas")
other = httpx.Client(base_url=API, timeout=120)
ok(other.post("/auth/login", json={"email": "dueno@techcore.kortex.com", "password": "Demo1234!"}), "login otra empresa")
other_plans = ok(other.get("/comisiones/planes"), "tabuladores de otra empresa")
check("la otra empresa no ve el vendedor de prueba", all(row["salesperson"] != SELLER for row in other_plans))
refused(other.put(f"/comisiones/planes/{plan['id']}", json={"salesperson": SELLER, "valid_from": "2020-01-01", "rules": rules}),
        "la otra empresa no edita este tabulador", 404)
other_calc = ok(other.get(f"/comisiones/calculo?start={YESTERDAY}&end={TODAY}&salesperson={SELLER}"), "cálculo aislado")
check("la otra empresa no ve movimientos del vendedor", other_calc["totals"]["sellers"] == 0, other_calc)
limited_email = "comisiones-sin-margenes@demo.kortex.invalid"
companies = c.get("/auth/me").json().get("companies", [])
member = {"email": limited_email, "password": "Demo1234!", "full_name": "Sin márgenes", "role": "area_manager",
          "allowed_modules": ["facturacion"], "allowed_warehouses": [], "can_view_margins": False,
          "company_warehouses": {str(company["id"]): [] for company in companies} if companies else None}
created = c.post("/team", json=member)
check("usuario sin márgenes disponible", created.status_code in (201, 409), created.text[:250])
limited = httpx.Client(base_url=API, timeout=120)
ok(limited.post("/auth/login", json={"email": limited_email, "password": "Demo1234!"}), "login sin márgenes")
refused(limited.get("/comisiones/planes"), "tabulador bloqueado sin permiso de márgenes", 403)
refused(limited.get(f"/comisiones/calculo?start={YESTERDAY}&end={TODAY}"), "cálculo bloqueado sin permiso de márgenes", 403)
legacy_seller = f"Primer tabulador {RUN}"
legacy = ok(c.post("/facturacion/documentos", json={"kind": "invoice", "customer_id": customer, "warehouse_id": store,
                                                   "doc_date": str(YESTERDAY), "payment_method": "credit", "salesperson": legacy_seller,
                                                   "lines": [{"product_id": products["B"]["id"], "quantity": 1, "unit_price": 20}]}),
           "venta anterior sin tabulador")
ok(c.post(f"/facturacion/documentos/{legacy['id']}/confirmar"), "confirmar venta sin regla")
check("antes del tabulador la comisión es cero", close(calculation(YESTERDAY, YESTERDAY, legacy_seller)["totals"]["commission"], 0))
ok(c.post("/comisiones/planes", json={"salesperson": legacy_seller, "valid_from": "2020-01-01",
                                     "rules": [{"min_margin_pct": 0, "commission_pct": 2}]}), "crear primer tabulador retroactivo")
check("el primer tabulador alcanza la venta anterior sin regla",
      close(calculation(YESTERDAY, YESTERDAY, legacy_seller)["totals"]["commission"], 0.4))
retroactive = ok(c.post("/comisiones/planes", json={"salesperson": SELLER, "valid_from": str(YESTERDAY),
                                                   "rules": [{"min_margin_pct": 0, "commission_pct": 100}]}),
                 "vigencia retroactiva posterior a ventas ya fijadas")
ok(c.put(f"/comisiones/planes/{retroactive['id']}", json={"salesperson": SELLER, "valid_from": str(YESTERDAY),
                                                               "rules": [{"min_margin_pct": 0, "commission_pct": 99}]}),
   "vigencia retroactiva que no fue usada sí puede editarse")
refused(c.put(f"/comisiones/planes/{plan['id']}", json={"salesperson": SELLER, "valid_from": "2020-01-01", "rules": rules}),
        "el tabulador original sigue protegido por su ID de instantánea", 409)

if failures:
    print(f"\n{len(failures)} fallas: {', '.join(failures)}")
    sys.exit(1)
print("\nTodo bien.")
