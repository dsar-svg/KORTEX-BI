"""Prueba de punta a punta de las ventas financiadas por niveles (Cashea y similares) contra una API local de prueba.

Uso (con la API y el frontend corriendo): python scripts/smoke_financing.py
Variables: KORTEX_API (por defecto http://localhost:3000/api), KORTEX_EMAIL, KORTEX_PASSWORD.
Crea su propia financiadora, cuenta, producto y cliente con un sufijo único.
Depósitos requiere un dueño con cupo para crear dos usuarios de prueba.
"""
import os
import re
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from io import BytesIO
from pathlib import Path
from threading import Barrier

import httpx
from openpyxl import load_workbook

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


EMAIL = os.environ.get("KORTEX_EMAIL")
if not EMAIL:
    raise SystemExit("Define KORTEX_EMAIL con un usuario del seed: este smoke no usa la empresa demo por defecto.")
ok(c.post("/auth/login", json={"email": EMAIL, "password": os.environ.get("KORTEX_PASSWORD", "Demo1234!")}), "login")

print("Financiadora con niveles")
LEVELS = [{"name": "Nivel 1 · Semilla", "down_payment_pct": 60, "installments": [3]},
          {"name": "Nivel 3 · Hoja", "down_payment_pct": 40, "installments": [12, 3, 6, 9, 6]}]
base = {"name": "Cashea Smoke", "commission_pct": 5, "down_payment_pct": 60, "installments": 3, "interval_days": 14}
refused(c.post("/financiamiento/proveedores", json={**base, "levels": [LEVELS[0], LEVELS[0]]}), "niveles con el mismo nombre rechazados")
refused(c.post("/financiamiento/proveedores", json={**base, "levels": [{**LEVELS[0], "installments": [0]}]}), "cuotas fuera de 1 a 24 rechazadas")
refused(c.post("/financiamiento/proveedores", json={**base, "levels": [{**LEVELS[0], "name": "   "}]}), "nivel sin nombre rechazado")


def upsert_provider(name, levels, label):
    payload = {**base, "name": name, "levels": levels}
    existing = next((item for item in c.get("/financiamiento/proveedores").json() if item["name"] == name), None)
    if existing:
        ok(c.put(f"/financiamiento/proveedores/{existing['id']}", json=payload), f"actualizar {name}")
        return next(item for item in c.get("/financiamiento/proveedores").json() if item["name"] == name)
    return ok(c.post("/financiamiento/proveedores", json=payload), label)


everything = upsert_provider("Todo Smoke", [{"name": "Todas", "down_payment_pct": 0, "installments": list(range(24, 0, -1))}],
                             "nivel con las 24 cuotas posibles")
check("las 24 cuotas quedan ordenadas", everything.get("levels", [{}])[0].get("installments") == list(range(1, 25)), everything)
provider = upsert_provider("Cashea Smoke", LEVELS, "crear financiadora con 2 niveles")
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
stale = {"kind": "invoice", "customer_id": customer["id"], "warehouse_id": store, "doc_date": TODAY, "payment_method": "financed",
         "provider_id": provider["id"], "financing_terms": {"level": "Nivel borrado", "down_payment": 30, "installments": 3},
         "lines": [{"product_id": product["id"], "quantity": 1, "unit_price": 100}]}
refused(c.post("/facturacion/documentos", json=stale), "borrador con un nivel que ya no existe rechazado al guardar")
refused(c.post("/financiamiento/ventas", json={
    "provider_id": provider["id"], "customer_name": f"Enorme {RUN}", "sale_date": TODAY, "installments": 3,
    "lines": [{"product_name": "Exceso", "quantity": 1, "unit_price": 100000000000000, "unit_cost": 0}]}),
    "venta con total fuera de rango rechazada sin error 500")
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
manual_body = {
    "provider_id": provider["id"], "customer_name": f"Manual {RUN}", "sale_date": TODAY, "down_payment": 20, "installments": 4,
    "level": "Nivel 3 · Hoja", "provider_ref": f"M-{RUN}", "lines": [{"product_name": "Equipo", "quantity": 1, "unit_price": 100, "unit_cost": 70}]}
refused(c.post("/financiamiento/ventas", json=manual_body), "4 cuotas no es una opción del nivel Hoja")
refused(c.post("/financiamiento/ventas", json={**manual_body, "level": "Nivel que no existe"}), "nivel inexistente rechazado")
manual = ok(c.post("/financiamiento/ventas", json={**manual_body, "installments": 6, "down_payment": 40}),
            "venta manual con inicial de $40 en 6 cuotas")
ok(c.delete(f"/financiamiento/ventas/{ok(c.post('/financiamiento/ventas', json={**manual_body, 'level': None, 'installments': 1, 'down_payment': 0, 'lines': [{'product_name': 'Tornillo', 'quantity': 0.5, 'unit_price': 0.01, 'unit_cost': 0}]}), 'venta de medio céntimo')['id']}"),
   "borrar la venta de medio céntimo")
detail = c.get(f"/financiamiento/ventas/{manual.get('id')}").json()
check("venta manual con sus condiciones", [item["amount_usd"] for item in detail["installments"]] == [40, 10, 10, 10, 10, 10, 10]
      and detail["level"] == "Nivel 3 · Hoja", detail["installments"])
ok(c.patch(f"/financiamiento/cuotas/{detail['installments'][0]['id']}", json={"paid_date": TODAY, "payment_method": "Transferencia Bs", "bank": f"Banco F{RUN}"}),
   "cobrar la inicial de la venta manual")
refused(c.delete(f"/financiamiento/ventas/{manual['id']}"), "no se borra una venta manual con cobros")
ok(c.patch(f"/financiamiento/cuotas/{detail['installments'][0]['id']}", json={"paid_date": None}), "deshacer ese cobro")
ok(c.delete(f"/financiamiento/ventas/{manual['id']}"), "borrar la venta manual sin cobros")


def frozen_margin():
    # Simular una corrección del BCV sin modificar el histórico compartido.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    try:
        from app.services.financing import Installment, margin
    finally:
        sys.path.pop(0)

    day = date.today()
    item = Installment(1, day, Decimal(100), Decimal(9000), day, Decimal(10000),
                       currency="VES", withheld_bs=Decimal(400), deposit_rate=Decimal(100))
    for current in (100, 150):
        result = margin(Decimal(100), Decimal(70), Decimal(5), Decimal(90), day, [item],
                        lambda _: Decimal(current), lambda _: Decimal(120), today=day)
        summary = result["summary"]
        check(f"BCV consultado a {current}: margen $26 y pérdida Binance $16 sobre el neto a tasa congelada",
              result["installments"][0]["bcv_rate"] == 100 and summary["commission_withheld"] == 4
              and summary["margin_bcv"] == 26 and summary["exchange_loss_binance"] == 16
              and summary["margin_binance"] == 10, summary)


TEAM_BACKUPS: dict[str, dict] = {}


def member_password(slug):
    if os.environ.get("KORTEX_SMOKE_MEMBER_PASSWORD"):
        return os.environ["KORTEX_SMOKE_MEMBER_PASSWORD"]
    import hashlib
    import tempfile
    key = hashlib.sha256(API.encode()).hexdigest()[:10]
    secret_file = Path(tempfile.gettempdir()) / f"kortex-smoke-{key}-{slug}.txt"
    if secret_file.exists():
        return secret_file.read_text().strip()
    secret = uuid.uuid4().hex + "A1!"
    secret_file.write_text(secret)
    return secret


def login_member(client, role, modules, slug=None):
    from urllib.parse import urlparse
    host = urlparse(API).hostname or ""
    if host not in ("localhost", "127.0.0.1") and os.environ.get("KORTEX_SMOKE_ALLOW_TEAM") != "1":
        check(f"entorno local para crear {role}", False, f"API={API} (define KORTEX_SMOKE_ALLOW_TEAM=1 solo en pruebas)")
        return None
    companies = c.get("/auth/me").json().get("companies", [])
    slug = slug or ("cobranzas" if role == "area_manager" else "vendedor")
    credentials = {"email": f"finanzas-{slug}-{RUN}@demo.kortex.invalid", "password": member_password(slug)}
    member = {**credentials, "full_name": f"Prueba {role}", "role": role, "allowed_modules": modules,
              "can_view_margins": False, "company_warehouses": {str(row["id"]): [] for row in companies} or None}
    if role == "sales_rep":
        member["erp_salesperson_name"] = "Vendedor de prueba"
    created = c.post("/team", json=member)
    if created.status_code == 201:
        user = created.json()
    else:
        existing = next((row for row in c.get("/team").json() if row["email"] == credentials["email"]), None)
        check(f"crear o reutilizar {role}", existing is not None, f"{created.status_code} {created.text[:200]}")
        if existing is None:
            return None
        if not client.post("/auth/login", json=credentials).is_success:
            check(f"credenciales propias de {role} antes de modificar", False)
            return None
        if existing["id"] not in TEAM_BACKUPS:
            TEAM_BACKUPS[existing["id"]] = {key: existing.get(key) for key in (
                "full_name", "role", "allowed_modules", "allowed_warehouses", "can_view_margins", "company_warehouses", "erp_salesperson_name")}
        updated = c.patch(f"/team/{existing['id']}", json={key: value for key, value in member.items() if key not in ("email", "password")})
        check(f"actualizar permisos de {role}", updated.status_code == 200, updated.text[:200])
        user = existing
    ok(client.post("/auth/login", json=credentials), f"login {role}")
    return user


def restore_members():
    members = {row["id"]: row for row in c.get("/team").json()}
    for member_id, config in TEAM_BACKUPS.items():
        if member_id in members and all(members[member_id].get(k) == v for k, v in config.items()):
            continue
        ok(c.patch(f"/team/{member_id}", json=config), "restaurar permisos originales del usuario de prueba")


def set_legacy_installment(installment_id, **fields):
    """Simula el almacenamiento anterior a 0029 o los cobros congelados de una migración."""
    import asyncio
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    try:
        from sqlalchemy import update
        from app.core.db import Session, engine
        from app.models import FinancedInstallment
    finally:
        sys.path.pop(0)

    async def run():
        async with Session() as db:
            await db.execute(update(FinancedInstallment).where(FinancedInstallment.id == installment_id).values(**fields))
            await db.commit()
        await engine.dispose()

    asyncio.run(run())


def link_historical_entry(sale_id):
    """Crea la entrada historicas vinculada con una línea de 3.000 × (1/30) USD y su lote de financiación."""
    import asyncio
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    try:
        from sqlalchemy import select
        from app.core.db import Session, engine
        from app.models import FinancedSale, HistoryBatch, HistoryEntry, Tenant, User
    finally:
        sys.path.pop(0)

    async def run():
        async with Session() as db:
            sale = await db.get(FinancedSale, sale_id)
            tenant = await db.get(Tenant, sale.tenant_id)
            admin = await db.scalar(select(User.id).where(User.tenant_id == tenant.id).limit(1))
            batch_id = uuid.uuid4()
            db.add(HistoryBatch(id=batch_id, tenant_id=tenant.id, kind="financiadas", source="Smoke", cutoff=date.today(),
                                digest="smoke", author=admin, summary={}))
            db.add(HistoryEntry(tenant_id=tenant.id, batch_id=batch_id, source="Smoke", kind="historicas", external_id=f"HIST-{RUN}",
                                document=sale.reference or "LEG-1", sale_date=sale.sale_date,
                                data={"Fecha": TODAY, "Documento": "LEG-1", "Cliente": sale.customer_name, "Financiada": "SI", "Estado": "VENTA",
                                      "Moneda": "VES", "Tasa": "30", "TotalUSD": "100.00", "CostoUSD": "70.00", "SaldoUSD": "80.00",
                                      "lines": [{"Venta": f"HIST-{RUN}", "Linea": "1", "SKU": "H-3000", "Cantidad": "3000", "Precio": "1",
                                                 "Costo": "0.7", "Descuento": "0", "Impuesto": "0", "Moneda": "VES", "Tasa": "30"}]}))
            db.add(HistoryEntry(tenant_id=tenant.id, batch_id=batch_id, source="Smoke", kind="financiadas", external_id=f"HIST-{RUN}",
                                document=sale.reference or "LEG-1", sale_date=sale.sale_date, financed_id=sale.id,
                                data={"quotas": []}))
            await db.commit()
        await engine.dispose()

    asyncio.run(run())


def unlink_historical_entry(sale_id):
    import asyncio
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    try:
        from sqlalchemy import delete, select
        from app.core.db import Session, engine
        from app.models import HistoryBatch, HistoryEntry
    finally:
        sys.path.pop(0)

    async def run():
        async with Session() as db:
            entry = await db.scalar(select(HistoryEntry).where(HistoryEntry.financed_id == sale_id, HistoryEntry.source == "Smoke"))
            if entry:
                batch_id = entry.batch_id
                await db.execute(delete(HistoryEntry).where(HistoryEntry.batch_id == batch_id))
                await db.execute(delete(HistoryBatch).where(HistoryBatch.id == batch_id))
                await db.commit()
        await engine.dispose()

    asyncio.run(run())


def statement_exports(collections, no_margins):
    print("Estado de cuenta de la venta financiada")
    mixed_sale = ok(c.post("/facturacion/venta-rapida", json={
        "warehouse_id": store, "customer_id": customer["id"], "lines": [{"product_id": product["id"], "quantity": 2}],
        "provider_id": provider["id"], "rate": rate, "igtf": True,
        "payments": [{"currency": "USD", "method": "Zelle", "amount": 30.90, "bank": f"USD {RUN}", "reference": "Z-MIX"},
                     {"currency": "VES", "method": "Pago móvil", "amount": round(30 * rate, 2), "bank": f"Banco F{RUN}", "reference": "PM-MIX"}],
        "financing": {"level": "Nivel 1 · Semilla", "down_payment": 60, "installments": 3},
    }), "venta rápida con inicial mixta (USD + VES) e IGTF")
    doc_id = mixed_sale["id"]
    sale_id = mixed_sale["financed_sale_id"]
    path = f"/financiamiento/ventas/{sale_id}"
    detail = ok(c.get(path), "detalle de la venta mixta")
    check("el detalle expone origen de tasa, corte e IGTF",
          detail.get("rate_source") == "bcv" and detail.get("as_of") == TODAY and detail.get("bcv_today") == rate
          and Decimal(str(detail.get("igtf_usd", 0))) == Decimal("0.90"), detail.get("igtf_usd"))
    initial = detail["installments"][0]
    check("la inicial muestra sus dos partes y reconoce el cobro en divisas",
          len(initial["payments"]) == 2 and initial["payments"][0]["currency"] == "USD"
          and initial["payments"][0]["bank"] == f"USD {RUN}" and initial["payments"][1]["currency"] == "VES",
          initial["payments"])
    direct_bs = initial["payments"][1]["amount"]
    ok(c.patch(f"/financiamiento/cuotas/{detail['installments'][1]['id']}",
               json={"paid_date": TODAY, "payment_method": "Transferencia Bs", "bank": f"Banco F{RUN}"}),
       "cobrar la cuota 1 directo en Bs")
    detail = c.get(path).json()
    direct_bs += detail["installments"][1]["paid_bs"]
    account = ok(c.post("/tesoreria/cuentas", json={"name": f"Banco Mix {RUN}", "kind": "bank", "currency": "VES"}), "banco depósito mixto")
    gross = (Decimal(str(detail["installments"][2]["amount_usd"])) * Decimal(str(rate))).quantize(Decimal("0.01"), ROUND_HALF_UP)
    received = round(float(gross - Decimal("100")), 2)
    deposit = ok(c.post("/depositos", json={"provider_id": provider["id"], "account_id": account["id"], "deposit_date": TODAY,
                                            "amount_bs": received, "reference": f"MIX-{RUN}",
                                            "installment_ids": [detail["installments"][2]["id"]]}), "depósito con retención sobre venta mixta")
    detail = ok(c.get(path), "detalle tras depósito")
    expected_gross = Decimal(str(direct_bs)) + gross
    check("el bruto en Bs suma solo VES reales y el neto descuenta la retención del depósito",
          abs(Decimal(str(detail["gross_bs_total"])) - expected_gross) < Decimal("0.02")
          and abs(Decimal(str(detail["net_bs_received"])) - expected_gross + Decimal("100")) < Decimal("0.02"),
          (detail["gross_bs_total"], expected_gross, detail["net_bs_received"]))

    def printable(chunk_index=0, **overrides):
        doc = {"title": "Estado de cuenta de venta financiada", "number": "VF-MIX", "company": "Demo",
               "columns": [{"label": "Concepto / Cuota"}, {"label": "Detalle"}, {"label": "Fecha / Cant.", "align": "right"},
                           {"label": "Monto USD", "align": "right"}, {"label": "Cobro / Importe", "align": "right"}, {"label": "Estado / Notas"}],
               "rows": [["PRODUCTOS VENDIDOS", "", "", "", "", ""], [product["sku"], product["name"], "2", "$100,00", "$200,00", ""],
                        ["CALENDARIO DE CUOTAS", "", "", "", "", ""], ["Inicial", "Zelle + Pago móvil", TODAY, "$60,00", "Bs 7.000,00 + $30,00", "Cobrada"],
                        ["IGTF (3%)", "Incluido en la inicial", "", "$0,90", "", ""]],
               "totals": [{"label": "Total de la venta (USD)", "value": "$200,00", "strong": True},
                          {"label": "Comisión retenida estimada", "value": "$4,00"}],
               "filename": "estado-financiado-parte-1-de-2"}
        doc.update(overrides)
        return doc

    exported = c.post("/financiamiento/exportar", json=printable())
    check("exportar XLSX devuelve 200 con contenido Excel", exported.status_code == 200 and exported.content[:2] == b"PK",
          f"{exported.status_code} {exported.text[:200]}")
    if exported.status_code == 200:
        check("el nombre de archivo conserva la parte numerada",
              'filename="estado-financiado-parte-1-de-2.xlsx"' in exported.headers.get("Content-Disposition", ""))
        sheet = load_workbook(BytesIO(exported.content)).active
        values = [cell.value for row in sheet.iter_rows() for cell in row if cell.value is not None]
        check("el XLSX incluye las secciones, el IGTF separado y los totales como números",
              "PRODUCTOS VENDIDOS" in values and "CALENDARIO DE CUOTAS" in values and "IGTF (3%)" in values
              and 200 in values and 4 in values, values[:20])
    part2_rows = [["CALENDARIO DE CUOTAS", "", "", "", "", ""], ["Cuota 4", "Pendiente", TODAY, "$46,66", "—", "Pendiente"]]
    part2 = c.post("/financiamiento/exportar", json=printable(rows=part2_rows, filename="estado-financiado-parte-2-de-2", totals=[]))
    check("la parte 2 se exporta con otras filas y sin totales repetidos",
          part2.status_code == 200 and 'parte-2-de-2.xlsx' in part2.headers.get("Content-Disposition", "")
          and "Cuota 4" in [cell.value for row in load_workbook(BytesIO(part2.content)).active.iter_rows() for cell in row])
    check("exportar exige permiso de márgenes aunque tenga módulo Finanzas",
          no_margins.post("/financiamiento/exportar", json=printable()).status_code == 403)
    check("detalle de venta exige permiso de márgenes aunque tenga módulo Finanzas", no_margins.get(path).status_code == 403)
    check("exportar rechaza bloques cuya celda combinada supera 500 caracteres",
          c.post("/financiamiento/exportar", json=printable(blocks=[{"label": "Largo", "lines": ["A" * 200] * 3}])).status_code == 422)
    check("exportar rechaza notas de más de 500 caracteres",
          c.post("/financiamiento/exportar", json=printable(notes="N" * 501)).status_code == 422)
    check("exportar rechaza filas con ancho distinto a columnas",
          c.post("/financiamiento/exportar", json=printable(rows=[["Solo una celda"]])).status_code == 422)
    check("exportar rechaza caracteres de control",
          c.post("/financiamiento/exportar", json=printable(company="Demo\x07")).status_code == 422)
    check("exportar rechaza más de 500 filas",
          c.post("/financiamiento/exportar", json=printable(rows=[["A"] * 6] * 501)).status_code == 422)
    check("exportar rechaza celdas de más de 500 caracteres",
          c.post("/financiamiento/exportar", json=printable(rows=[["X" * 501, "", "", "", "", ""]])).status_code == 422)
    check("exportar rechaza cuerpos de más de 1 MB",
          c.post("/financiamiento/exportar", content=b" " * 1_000_001, headers={"Content-Type": "application/json"}).status_code == 413)
    ok(c.post(f"/depositos/{deposit['id']}/anular", json={"reason": "Limpieza de prueba"}), "anular el depósito de la prueba mixta")
    ok(c.patch(f"/financiamiento/cuotas/{detail['installments'][1]['id']}", json={"paid_date": None}), "deshacer la cuota directa mixta")
    ok(c.patch(f"/financiamiento/cuotas/{detail['installments'][0]['id']}", json={"paid_date": None}), "deshacer la inicial mixta")
    ok(c.post(f"/facturacion/documentos/{doc_id}/anular"), "anular la venta rápida mixta")

    reversed_sale = ok(c.post("/facturacion/venta-rapida", json={
        "warehouse_id": store, "customer_id": customer["id"], "lines": [{"product_id": product["id"], "quantity": 2}],
        "provider_id": provider["id"], "rate": rate,
        "payments": [{"currency": "VES", "method": "Pago móvil", "amount": round(30 * rate, 2), "bank": f"Banco F{RUN}", "reference": "PM-1"},
                     {"currency": "USD", "method": "Zelle", "amount": 30, "bank": f"USD {RUN}", "reference": "Z-2"}],
        "financing": {"level": "Nivel 1 · Semilla", "down_payment": 60, "installments": 3},
    }), "venta rápida con inicial mixta en orden VES→USD")
    rev_detail = ok(c.get(f"/financiamiento/ventas/{reversed_sale['financed_sale_id']}"), "detalle de inicial mixta VES→USD")
    rev_parts = rev_detail["installments"][0]["payments"]
    check("cuando el Bs va primero no duplica la inicial en Bs y cada parte conserva su importe",
          rev_parts[0]["currency"] == "VES" and rev_parts[0]["amount"] == round(30 * rate, 2)
          and rev_parts[1]["currency"] == "USD" and rev_parts[1]["amount"] == 30
          and rev_detail["gross_bs_total"] == round(30 * rate, 2), (rev_parts, rev_detail["gross_bs_total"]))
    ok(c.patch(f"/financiamiento/cuotas/{rev_detail['installments'][0]['id']}", json={"paid_date": None}), "deshacer la inicial mixta VES→USD")
    ok(c.post(f"/facturacion/documentos/{reversed_sale['id']}/anular"), "anular la venta mixta VES→USD")

    # Cuota pre-0029 (Zelle guardado como VES con equivalente en Bs) y migrada en USD vs. VES con sobrante.
    legacy = ok(c.post("/financiamiento/ventas", json={
        "provider_id": provider["id"], "customer_name": f"Legado {RUN}", "sale_date": TODAY, "down_payment": 20, "installments": 3,
        "lines": [{"product_name": "Equipo", "quantity": 1, "unit_price": 100, "unit_cost": 70}]}), "venta para cuotas antiguas e históricas")
    legacy_path = f"/financiamiento/ventas/{legacy['id']}"
    legacy_detail = c.get(legacy_path).json()
    old_zelle = legacy_detail["installments"][0]
    ok(c.patch(f"/financiamiento/cuotas/{old_zelle['id']}", json={"paid_date": TODAY, "payment_method": "Zelle", "bank": f"USD {RUN}"}),
       "cobrar inicial en Zelle")
    paid_bs = c.get(legacy_path).json()["installments"][0]["paid_bs"]
    set_legacy_installment(old_zelle["id"], currency="VES", paid_amount=paid_bs)
    reconstructed = c.get(legacy_path).json()
    part = reconstructed["installments"][0]["payments"][0]
    check("Zelle anterior a 0029 se reconstruye en USD y no cuenta como efectivo en Bs",
          part["currency"] == "USD" and part["amount"] == 20 and part["reconstructed"] is True
          and reconstructed["gross_bs_total"] == 0, part)
    q1, q2 = legacy_detail["installments"][1], legacy_detail["installments"][2]
    for qid, moneda in [(q1["id"], "USD"), (q2["id"], "VES")]:
        ok(c.patch(f"/financiamiento/cuotas/{qid}", json={"paid_date": TODAY, "payment_method": "Zelle" if moneda == "USD" else "Pago móvil",
                                                         "bank": f"USD {RUN}" if moneda == "USD" else f"Banco F{RUN}"}),
           f"cobrar cuota histórica en {moneda}")
    q2_bs = c.get(legacy_path).json()["installments"][2]["paid_bs"]
    set_legacy_installment(q1["id"], historical_rate=rate, currency="USD", paid_amount=23.33, paid_bs=round(23.33 * rate, 2))
    set_legacy_installment(q2["id"], historical_rate=rate, currency="VES", paid_amount=q2_bs, historical_withheld_bs=-50)
    hist = ok(c.get(legacy_path), "detalle con cuotas históricas en USD y VES")
    check("el histórico en USD no suma Bs ficticios y el sobrante en VES aumenta el neto",
          hist["gross_bs_total"] == q2_bs and hist["net_bs_received"] == round(q2_bs + 50, 2)
          and hist["surplus_bs"] == 50, (hist["gross_bs_total"], q2_bs, hist["net_bs_received"], hist["surplus_bs"]))
    link_historical_entry(legacy["id"])
    recovered = ok(c.get(legacy_path), "detalle vinculado a la venta histórica")
    check("recupera el desglose real de 3.000 × (1/30) USD sin caer en saldo de apertura",
          recovered["products"] == [{"sku": "H-3000", "product_name": "H-3000", "quantity": 3000, "unit_price": 1 / 30,
                                     "amount_usd": 100, "unit_cost": 0.0233}], recovered["products"])
    unlink_historical_entry(legacy["id"])
    set_legacy_installment(q1["id"], historical_rate=None, historical_withheld_bs=None)
    set_legacy_installment(q2["id"], historical_rate=None, historical_withheld_bs=None)
    for item in (q1, q2):
        ok(c.patch(f"/financiamiento/cuotas/{item['id']}", json={"paid_date": None}), "deshacer cuota legada")
    ok(c.patch(f"/financiamiento/cuotas/{old_zelle['id']}", json={"paid_date": None}), "deshacer Zelle legado")
    ok(c.delete(legacy_path), "eliminar venta de prueba legada")


def reduced(response, label):
    def sensitive_keys(value):
        if isinstance(value, dict):
            for key, child in value.items():
                if key.startswith(("withheld", "expected_commission", "commission", "difference", "surplus", "margin", "gross", "bcv_rate")):
                    yield key
                yield from sensitive_keys(child)
        elif isinstance(value, list):
            for child in value:
                yield from sensitive_keys(child)

    data = ok(response, label)
    leaked = set(sensitive_keys(data))
    check(f"{label} sin datos de margen", response.status_code == 200 and not leaked, leaked)
    return data


def deposits(collections, seller, collector, vendor):
    name = f"Banco depósitos {RUN}".ljust(80, "X")
    refused(c.post("/tesoreria/cuentas", json={"name": name + "X", "kind": "bank", "currency": "VES"}),
            "nombre de cuenta de 81 caracteres rechazado: no cabría en el banco de un cobro")
    account = ok(c.post("/tesoreria/cuentas", json={"name": name, "kind": "bank", "currency": "VES",
                                                    "opening_balance": 0}), "cuenta VES de 80 caracteres")
    sale = ok(c.post("/financiamiento/ventas", json={
        "provider_id": provider["id"], "customer_name": f"Depósitos {RUN}", "reference": f"DEP-{RUN}",
        "sale_date": TODAY, "down_payment": 40, "installments": 3,
        "lines": [{"product_name": "Equipo", "quantity": 1, "unit_price": 100, "unit_cost": 70}]}),
        "venta de $100 con inicial de $40 y tres cuotas de $20")
    path = f"/financiamiento/ventas/{sale['id']}"
    initial, *parts = c.get(path).json()["installments"]
    ids = [part["id"] for part in parts]
    pending = f"/depositos/cuotas?provider_id={provider['id']}"

    def available(expected):
        rows = reduced(collections.get(pending), "cuotas de cobranzas")
        check("solo cuotas pendientes de la venta, sin inicial",
              sorted(row["id"] for row in rows if row["sale_id"] == sale["id"]) == sorted(expected)
              and all(row["number"] >= 1 for row in rows))

    options = reduced(collections.get("/depositos/opciones"), "opciones de cobranzas")
    if not options:
        return
    accounts = {row["id"]: row["name"] for row in options["accounts"]}
    check("opciones incluye la financiadora y el banco VES, excluye el USD",
          any(row["id"] == provider["id"] for row in options["providers"])
          and accounts.get(account["id"]) == name and usd_bank["id"] not in accounts)
    available(ids)
    cent = Decimal("0.01")
    bcv = Decimal(str(rate))
    gross = 2 * (20 * bcv).quantize(cent, ROUND_HALF_UP)
    fee = (2 * bcv).quantize(cent, ROUND_HALF_UP)
    received = gross - fee
    preview = {"provider_id": provider["id"], "deposit_date": TODAY, "amount_bs": str(received),
               "installment_ids": ids[:2]}
    body = {**preview, "account_id": account["id"], "reference": f"LIQ-{RUN}", "notes": "Prueba de depósito"}
    full = ok(c.post("/depositos/vista-previa", json=preview), "vista previa del dueño")
    check("bruto, diferencia y comisión configurada sobre dos de tres cuotas",
          full.get("total_usd") == 40 and full.get("bcv_rate") == rate and full.get("gross_bs") == float(gross)
          and full.get("received_bs") == float(received) and full.get("difference_bs") == float(fee)
          and abs(float(full.get("expected_commission_bs", -1)) - float(10 * bcv / 3)) <= 0.01
          and full.get("surplus_bs") == 0 and "difference_pct" in full, full)
    limited = reduced(collections.post("/depositos/vista-previa", json=preview), "vista previa de cobranzas")
    check("cobranzas ve USD y recibido", limited.get("total_usd") == 40 and limited.get("received_bs") == float(received))
    missing = c.post("/depositos", json={**body, "deposit_date": "2000-01-03"})
    check("sin tasa devuelve 422 con la fecha", missing.status_code == 422 and "03/01/2000" in missing.text, missing.text)
    for label, change in [
        ("cuenta USD", {"account_id": usd_bank["id"]}), ("inicial", {"installment_ids": [initial["id"]]}),
        ("otra financiadora", {"provider_id": everything["id"]}), ("monto cero", {"amount_bs": 0}),
        ("fecha futura", {"deposit_date": (date.today() + timedelta(days=1)).isoformat()}),
    ]:
        invalid = c.post("/depositos", json={**body, **change})
        check(f"rechaza {label}", invalid.status_code == 422, invalid.text)

    first = c.post("/depositos", json=body)
    check("depósito creado con número entero", first.status_code == 201 and type(first.json().get("number")) is int, first.text)
    if first.status_code != 201:
        return
    url = f"/depositos/{first.json()['id']}"
    original = ok(c.get(url), "detalle del depósito")
    lines = original["installments"]
    check("dos retenciones cuadran con la diferencia y se conserva el nombre completo del banco",
          original["account"] == name and sorted(row["number"] for row in lines) == [1, 2]
          and sum(Decimal(str(row.get("withheld_bs", -1))) for row in lines) == fee, original)
    check("solo ingresa el neto", balance(account["id"]) == float(received))
    paid = c.get(path).json()
    check("cobranzas no puede consultar márgenes desde la venta", collections.get(path).status_code == 403)
    check("cada cuota conserva banco abreviado, referencia y retención del detalle",
          all(row["bank"] == name[:80] and row["reference"] == body["reference"]
              and row["payment_method"] == "Depósito de financiadora"
              and row["withheld_bs"] == line["withheld_bs"]
              for row, line in zip(paid["installments"][1:3], sorted(lines, key=lambda x: x["number"]))))
    check("la venta identifica el depósito y registra el bruto de cada cuota",
          all(row.get("deposit_number") == first.json()["number"] and row["paid_date"] == TODAY
              and row["paid_bs"] == float(gross / 2) and row["currency"] == "VES"
              for row in paid["installments"][1:3]))
    check("margen BCV de las dos cuotas usa la retención real",
          abs(paid.get("commission_withheld", -1) - float(fee / bcv)) < 0.01
          and abs(paid.get("margin_bcv", -1) - float(received / bcv - 28)) < 0.01, paid)
    for selection in ([ids[0]], [ids[2], ids[0]]):
        conflict = c.post("/depositos", json={**body, "installment_ids": selection})
        check("cuota repetida devuelve 409 sin cobro parcial", conflict.status_code == 409, conflict.text)
    available(ids[2:])
    undo = c.patch(f"/financiamiento/cuotas/{ids[0]}", json={"paid_date": None})
    check("no se deshace una cuota en depósito", undo.status_code == 409, undo.text)
    repay = c.patch(f"/financiamiento/cuotas/{ids[0]}", json={
        "paid_date": TODAY, "payment_method": "Pago móvil", "bank": bank["name"]})
    check("tampoco se cobra individualmente una cuota en depósito", repay.status_code == 409, repay.text)
    check("no se borra una venta con depósito activo", c.delete(path).status_code == 409)
    reason = {"reason": f"Corrección {RUN}"}
    if vendor is not None:
        for endpoint, payload in [("/depositos", None), ("/depositos/opciones", None), (pending, None), (url, None),
                                  ("/depositos/vista-previa", preview), ("/depositos", body), (url + "/anular", reason)]:
            response = seller.get(endpoint) if payload is None else seller.post(endpoint, json=payload)
            check(f"vendedor bloqueado en {response.request.method} {endpoint}", response.status_code == 403, response.status_code)
    visible = reduced(collections.get(url), "detalle activo")
    check("cobranzas ve las dos cuotas", sorted(row["number"] for row in visible.get("installments", [])) == [1, 2])
    check("anular exige motivo", c.post(url + "/anular", json={"reason": "  "}).status_code == 422)
    check("cobranzas anula", collections.post(url + "/anular", json=reason).status_code == 204)
    available(ids)
    released = c.get(path).json()
    check("anular limpia cobros, retenciones y vínculos",
          all(row["paid_date"] is None and row["paid_bs"] is None and row.get("deposit_number") is None
              and row.get("withheld_bs") is None for row in released["installments"][1:3])
          and released.get("commission_withheld") == 0)
    check("anular revierte el ingreso", balance(account["id"]) == 0)

    # Dos sesiones distintas salen juntas y compiten por las mismas cuotas liberadas.
    gate = Barrier(2, timeout=10)

    def submit(client):
        gate.wait()
        return client.post("/depositos", json={**body, "amount_bs": str(gross), "reference": f"Re-{RUN}"})

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(submit, [c, collections]))
    codes = sorted(response.status_code for response in responses)
    check("dos depósitos simultáneos producen un 201 y un 409", codes == [201, 409], codes)
    if codes != [201, 409]:
        return
    second = next(response.json() for response in responses if response.status_code == 201)
    conflict = next(response for response in responses if response.status_code == 409)
    check("el conflicto identifica la cuota", bool(re.search(r"cuota\D*[12]\b", conflict.text, re.I)), conflict.text)
    check("nuevo número entero", type(second.get("number")) is int and second["number"] > first.json()["number"])
    check("solo suma el segundo depósito", balance(account["id"]) == float(gross))
    book = ok(c.get(f"/tesoreria/cierre?account_id={account['id']}&day={TODAY}"), "libro tras la concurrencia")
    movements = book.get("movements", [])
    check("un solo ingreso por el depósito ganador", len(movements) == 1 and movements[0]["kind"] == "income"
          and f"LIQ-{second['number']:05d}" in movements[0]["label"], movements)
    available(ids[2:])

    def history():
        for client, read, before in [(c, ok, original), (collections, reduced, visible)]:
            old = read(client.get(url), "historial anulado")
            check("conserva cuotas e importes originales", old.get("is_cancelled") is True
                  and old.get("received_bs") == float(received) and old.get("gross_bs") == before.get("gross_bs")
                  and (client is collections or old.get("difference_bs") == float(fee))
                  and sorted(old["installments"], key=lambda r: r["number"])
                  == sorted(before["installments"], key=lambda r: r["number"]), old)
            check("historial con motivo, fecha y responsable", old.get("cancellation_reason") == reason["reason"]
                  and old.get("cancelled_at") and old.get("cancelled_by") in (collector["id"], collector["full_name"]), old)

    history()
    for client, read in [(c, ok), (collections, reduced)]:
        listing = read(client.get("/depositos"), "listado con historial")
        rows = [row for row in listing if row["account"] == name]
        check("solo dos depósitos, uno anulado y uno vigente",
              sorted((row["is_cancelled"], row["installments"], row["received_bs"]) for row in rows)
              == [(False, 2, float(gross)), (True, 2, float(received))]
              and (client is collections or all("difference_bs" in row for row in rows)), rows)
    check("dueño anula el segundo depósito", c.post(f"/depositos/{second['id']}/anular", json=reason).status_code == 204)
    # El dueño puede ganar la carrera. Probar siempre el alta con permisos reducidos.
    third = collections.post("/depositos", json={**body, "reference": f"Cob-{RUN}"})
    check("cobranzas registra las cuotas liberadas", third.status_code == 201, third.text)
    if third.status_code != 201:
        return
    third_url = f"/depositos/{third.json()['id']}"
    check("el saldo refleja solo el depósito de cobranzas", balance(account["id"]) == float(received))
    check("cobranzas anula su propio depósito", collections.post(third_url + "/anular", json=reason).status_code == 204)
    check("saldo final sin ingresos de depósitos anulados", balance(account["id"]) == 0)
    ok(c.delete(path), "eliminar la venta manual liberada")
    history()


print("Depósitos")
frozen_margin()
try:
    with (httpx.Client(base_url=API, timeout=120) as collections, httpx.Client(base_url=API, timeout=120) as seller,
          httpx.Client(base_url=API, timeout=120) as no_margins):
        collector = login_member(collections, "area_manager", ["facturacion"])
        login_member(no_margins, "area_manager", ["finanzas"], slug="sin-margenes")
        vendor = login_member(seller, "sales_rep", ["finanzas"])
        statement_exports(collections, no_margins)
        deposits(collections, seller, collector, vendor)
finally:
    restore_members()

print("\nTodo bien." if not failures else f"\n{len(failures)} fallas: {failures}")
sys.exit(1 if failures else 0)
