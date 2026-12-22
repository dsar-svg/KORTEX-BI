"""Limpia de la empresa demo los datos que dejaron corridas de pruebas (smoke).

Uso (desde backend/, con el venv activado):
    python scripts/clean_demo_test_data.py            # modo de prueba: solo cuenta lo que borraría
    python scripts/clean_demo_test_data.py --apply    # borra en UNA transacción

Solo corre cuando DATABASE_URL apunta a 127.0.0.1/locahost y solo toca DEMO_TENANT_ID
(la empresa «Grupo Horizonte · Demo KÓRTEX»). No toca «Cashea» ni «Krece», ni las ventas
DEMO-FIN- de demo_service, ni ningún otro tenant.
"""
import argparse
import asyncio
import sys

from sqlalchemy import delete, func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import settings
from app.models.accounts import DEMO_TENANT_ID

HEX_SUFFIX = r" [0-9A-Fa-f]{6}$"  # financiadoras de prueba: «Cashea 334E35», «Todo 05DA34»
TOKEN = r"(^|[^0-9A-Fa-f])[0-9A-Fa-f]{6}([^0-9A-Fa-f]|$)"  # productos/clientes con sufijo de corrida
KEEP_PROVIDERS = ("Cashea", "Krece")


def guard():
    url = make_url(settings().database_url)
    if url.host not in ("127.0.0.1", "localhost", "::1"):
        raise SystemExit(f"DATABASE_URL apunta a {url.host}: este script solo corre contra 127.0.0.1.")
    return url


async def collect(conn):
    """Calcula los conjuntos de ids de prueba y los conteos por tabla. Nada borra."""
    tenant = DEMO_TENANT_ID
    company = await conn.scalar(text("select company_name from tenants where id = :t"), {"t": tenant})
    if company is None:
        raise SystemExit(f"No existe el tenant demo {tenant}.")
    rows = {}

    p_rows = (await conn.execute(text(
        "select id, name from financing_providers where tenant_id = :t and name ~ :re and name <> all(:keep)"
    ), {"t": tenant, "re": HEX_SUFFIX, "keep": list(KEEP_PROVIDERS)})).all()
    p_ids = [row.id for row in p_rows]
    rows["financing_providers"] = len(p_ids)

    s_rows = (await conn.execute(text(
        "select id, reference from financed_sales where tenant_id = :t and provider_id = any(:ids)"
    ), {"t": tenant, "ids": p_ids})).all() if p_ids else []
    s_ids = [row.id for row in s_rows]
    rows["financed_sales (de esas financiadoras)"] = len(s_ids)
    sales_total = await conn.scalar(text(
        "select count(*) from financed_sales where tenant_id = :t"), {"t": tenant})
    demo_fin = await conn.scalar(text(
        "select count(*) from financed_sales where tenant_id = :t and reference like 'DEMO-FIN-%'"), {"t": tenant})
    rows["financed_sales (otras, se conservan: DEMO-FIN-)"] = f"{demo_fin} de {sales_total}"

    d_ids = [row.id for row in (await conn.execute(text(
        "select id from financing_deposits where tenant_id = :t and provider_id = any(:ids)"
    ), {"t": tenant, "ids": p_ids})).all()] if p_ids else []
    rows["financing_deposits"] = len(d_ids)
    dep_lines = await conn.scalar(text(
        "select count(*) from financing_deposit_lines where deposit_id = any(:d) or sale_id = any(:s)"),
        {"d": d_ids or [None], "s": s_ids or [None]})
    rows["financing_deposit_lines (inmutables: no se borran)"] = dep_lines
    kept_dep = await conn.scalar(text(
        "select count(*) from financing_providers where id = any(:p) and id in (select provider_id from financing_deposits)"),
        {"p": p_ids or [None]})
    rows["financing_providers con depósitos (quedan, el detalle es inmutable)"] = kept_dep

    c_rows = (await conn.execute(text(
        "select id, name from customers where tenant_id = :t and name ~ :re"
    ), {"t": tenant, "re": TOKEN})).all()
    c_ids = [row.id for row in c_rows]
    rows["customers"] = len(c_ids)

    pr_rows = (await conn.execute(text(
        "select id from products where tenant_id = :t and (name ~ :re or sku ~ :re)"
    ), {"t": tenant, "re": TOKEN})).all()
    pr_ids = [row.id for row in pr_rows]
    rows["products"] = len(pr_ids)

    doc_filter = ("tenant_id = :t and (financed_sale_id = any(:s) or provider_id = any(:p) or customer_id = any(:c)) "
                  "and not exists (select 1 from payment_allocations pa where pa.document_id = sales_documents.id) "
                  "and not exists (select 1 from return_allocations ra where ra.document_id = sales_documents.id) "
                  "and not exists (select 1 from returns r where r.invoice_id = sales_documents.id)")
    doc_params = {"t": tenant, "s": s_ids or [None], "p": p_ids or [None], "c": c_ids or [None]}
    all_doc_ids = [row.id for row in (await conn.execute(text(
        "select id from sales_documents where tenant_id = :t and (financed_sale_id = any(:s)"
        " or provider_id = any(:p) or customer_id = any(:c))"), doc_params)).all()]
    doc_ids = [row.id for row in (await conn.execute(text(
        f"select id from sales_documents where {doc_filter}"), doc_params)).all()]
    rows["sales_documents (ligados)"] = len(doc_ids)
    rows["sales_documents conservados (con cobros/devoluciones)"] = len(all_doc_ids) - len(doc_ids)

    def count(sql, params):
        return conn.scalar(text(sql), params)

    rows["sales_document_lines"] = await count(
        "select count(*) from sales_document_lines where document_id = any(:ids)", {"ids": doc_ids or [None]})
    rows["financed_installments"] = await count(
        "select count(*) from financed_installments where sale_id = any(:ids)", {"ids": s_ids or [None]})
    rows["financed_sale_lines"] = await count(
        "select count(*) from financed_sale_lines where sale_id = any(:ids)", {"ids": s_ids or [None]})
    rows["history_entries ligadas (financed_id)"] = await count(
        "select count(*) from history_entries where tenant_id = :t and financed_id = any(:ids)",
        {"t": tenant, "ids": s_ids or [None]})
    rows["history_entries ligadas (opening_id a documentos)"] = await count(
        "select count(*) from history_entries where tenant_id = :t and opening_id = any(:ids)",
        {"t": tenant, "ids": doc_ids or [None]})
    # Lo que bloquearía el borrado por RESTRICT tras quitar documentos/líneas (se conserva y se reporta)
    blocked_customers = await count(
        "select count(*) from customers where id = any(:c) and (id in (select customer_id from payments)"
        " or id in (select customer_id from returns) or id in (select customer_id from sales_documents))",
        {"c": c_ids or [None]})
    rows["customers con pagos/devoluciones/documentos conservados (quedan)"] = blocked_customers
    blocked_products = await count(
        "select count(*) from products where id = any(:p) and (id in (select product_id from purchase_lines)"
        " or id in (select product_id from return_lines) or id in (select product_id from sales_document_lines))",
        {"p": pr_ids or [None]})
    rows["products con compras/devoluciones/líneas conservadas (quedan)"] = blocked_products
    return company, rows, {"p": p_ids, "s": s_ids, "d": d_ids, "c": c_ids, "pr": pr_ids, "doc": doc_ids}


async def apply(conn, ids):
    """Borra en una transacción (el caller hace commit). Devuelve filas borradas por tabla."""
    out = {}
    steps = [
        ("sales_document_lines",
         "delete from sales_document_lines where document_id = any(:doc)", {"doc": ids["doc"] or [None]}),
        ("sales_documents",
         "delete from sales_documents where id = any(:doc)", {"doc": ids["doc"] or [None]}),
        ("financed_installments", "delete from financed_installments where sale_id = any(:s)", {"s": ids["s"] or [None]}),
        ("financed_sale_lines", "delete from financed_sale_lines where sale_id = any(:s)", {"s": ids["s"] or [None]}),
        ("history_entries (financed_id)", "delete from history_entries where financed_id = any(:s)", {"s": ids["s"] or [None]}),
        ("financed_sales", "delete from financed_sales where id = any(:s)", {"s": ids["s"] or [None]}),
        ("customers", "delete from customers where id = any(:c) and id not in (select customer_id from payments)"
         " and id not in (select customer_id from returns) and id not in (select customer_id from sales_documents)",
         {"c": ids["c"] or [None]}),
        ("products", "delete from products where id = any(:p) and id not in (select product_id from purchase_lines)"
         " and id not in (select product_id from return_lines) and id not in (select product_id from sales_document_lines)",
         {"p": ids["pr"] or [None]}),
        ("financing_providers", "delete from financing_providers where id = any(:p)"
         " and not exists (select 1 from financing_deposits where provider_id = financing_providers.id)"
         " and not exists (select 1 from sales_documents where provider_id = financing_providers.id)",
         {"p": ids["p"] or [None]}),
    ]
    for label, sql, params in steps:
        result = await conn.execute(text(sql), params)
        out[label] = result.rowcount
    return out


async def main():
    parser = argparse.ArgumentParser(description="Limpia datos de pruebas de la empresa demo (solo 127.0.0.1).")
    parser.add_argument("--apply", action="store_true", help="Borra en una transacción (por defecto solo cuenta).")
    args = parser.parse_args()
    url = guard()
    engine = create_async_engine(url)
    try:
        async with engine.connect() as conn:
            company, rows, ids = await collect(conn)
        print(f"Empresa demo: {company} ({DEMO_TENANT_ID})")
        print(f"Base: {url.host}:{url.port}/{url.database}\n")
        mode = "BORRAR (--apply)" if args.apply else "MODO DE PRUEBA (sin --apply: solo cuenta)"
        print(f"== {mode} ==")
        for table, n in rows.items():
            print(f"  {table}: {n}")
        if not args.apply:
            print("\nRevisa los conteos. Si están bien, confirma y vuelve a correr con --apply.")
            return
        async with engine.begin() as conn:
            deleted = await apply(conn, ids)
        print("\nBorrado en una transacción:")
        for table, n in deleted.items():
            print(f"  {table}: {n}")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
