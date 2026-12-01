import json
import re
from uuid import UUID

from sqlalchemy.exc import DBAPIError
from sqlglot import ErrorLevel, exp, parse
from sqlglot.errors import SqlglotError

from app.core.access import company_scope, scoped_warehouses
from app.core.db import Session, engine
from app.core.sales_channels import SalesChannel
from app.models import Role, Tenant, User

SCHEMA = {
    "unified_products": {
        "id": "UUID", "tenant_id": "UUID", "external_id": "Identificador ERP", "sku": "SKU", "name": "Producto",
        "category": "Categoría", "cost_price": "Costo unitario", "sale_price": "Precio unitario",
        "current_stock": "Existencias disponibles en los almacenes autorizados",
        "last_sale_date": "Última venta dentro del alcance",
    },
    "unified_invoices": {
        "id": "UUID", "tenant_id": "UUID", "external_id": "Identificador ERP", "invoice_number": "Factura",
        "customer_name": "Cliente", "salesperson_name": "Vendedor", "warehouse_name": "Almacén",
        "invoice_date": "Fecha de emisión", "due_date": "Fecha de vencimiento",
        "total_amount": "Total contabilizado", "amount_due": "Saldo por cobrar", "total_margin": "Margen de la factura",
        "status": "paid, open u overdue según saldo y fecha de corte", "erp_company_id": "Razón social",
    },
    "unified_receivables": {
        "id": "UUID", "erp_company_id": "Razón social", "invoice_number": "Factura", "customer_name": "Cliente",
        "warehouse_name": "Almacén", "invoice_date": "Fecha de emisión", "due_date": "Fecha de vencimiento",
        "amount_due": "Saldo por cobrar, incluidas las transacciones internas permitidas", "status": "open u overdue",
    },
    "unified_invoice_lines": {
        "id": "UUID", "tenant_id": "UUID", "invoice_id": "FK unified_invoices.id",
        "product_id": "FK unified_products.id", "quantity": "Unidades",
        "unit_price": "Precio unitario", "unit_cost": "Costo unitario", "subtotal": "Venta neta de impuestos",
        "line_margin": "Margen de la línea",
    },
}

FORBIDDEN = re.compile(
    r"\b(?:insert|update|delete|drop|alter|truncate|grant|copy)\b|pg_|information_schema|;|--|/\*",
    re.IGNORECASE,
)
NODES = frozenset("""
    select from table tablealias identifier column alias star distinct literal null boolean
    where group having order ordered limit offset join subquery paren and or not eq neq
    gt gte lt lte between in is like ilike add sub mul div mod neg case if cast datatype
    currentdate interval var count sum avg min max abs round coalesce nullif date_trunc
    timestamptrunc datepart extract lower upper trim length greatest least anonymous
    union exists filter
""".split())
CUSTOM_FUNCTIONS = {"TO_CHAR", "DATE_TRUNC", "BTRIM", "CEIL", "FLOOR"}
CASTS = {"DATE", "TIMESTAMP", "TIMESTAMPTZ", "INT", "BIGINT", "DECIMAL", "DOUBLE", "TEXT", "VARCHAR", "BOOLEAN"}


def get_schema_context(user: User):
    return {
        "tables": SCHEMA,
        "money": "Los montos están en la moneda base de la empresa. Usa SUM(subtotal) para ventas netas y unified_receivables para cartera contable.",
        "permissions": "Costos y márgenes visibles." if user.can_view_margins else "Costos y márgenes enmascarados.",
        "limits": "SELECT con tablas sin esquema, máximo 50 filas. Emplea fechas ISO y alias distintos.",
    }


def validated_select(query: str) -> str:
    if len(query) > 12000 or FORBIDDEN.search(query):
        raise ValueError("Usa una sola consulta SELECT sobre el esquema permitido.")
    try:
        statements = parse(query, read="postgres", error_level=ErrorLevel.RAISE)
        if len(statements) != 1 or not isinstance(statements[0], (exp.Select, exp.Union)):
            raise ValueError("Se requiere un SELECT.")
        tree = statements[0]
        nodes = list(tree.walk())
        if len(nodes) > 600 or not any(isinstance(node, exp.Table) for node in nodes):
            raise ValueError("La consulta debe referirse a los datos unificados y tener una complejidad acotada.")
        for node in nodes:
            if node.key not in NODES:
                raise ValueError("La consulta contiene una operación SQL fuera del conjunto permitido.")
            if isinstance(node, exp.Table) and (
                node.db or node.catalog or not isinstance(node.this, exp.Identifier) or node.name not in SCHEMA
            ):
                raise ValueError("Solo se permiten las tablas unificadas, sin calificar el esquema.")
            if isinstance(node, exp.Anonymous) and node.name.upper() not in CUSTOM_FUNCTIONS:
                raise ValueError("Función SQL fuera del conjunto permitido.")
            if isinstance(node, exp.DataType) and (node.this.name not in CASTS or node.expressions):
                raise ValueError("Conversión SQL fuera del conjunto permitido.")
            if isinstance(node, exp.Limit) and node.args.get("limit_options"):
                raise ValueError("Usa LIMIT sin opciones adicionales.")
        return tree.sql(dialect="postgres", unsupported_level=ErrorLevel.RAISE, comments=False)
    except SqlglotError:
        raise ValueError("La herramienta requiere SQL PostgreSQL válido.") from None


def scoped_query(query: str) -> str:
    return f"""
        WITH authorized_invoices AS MATERIALIZED (
            SELECT id, tenant_id, external_id, invoice_number, customer_name, salesperson_name, warehouse_name, erp_company_id,
                   invoice_date, due_date, total_amount,
                   CASE WHEN $5 THEN amount_due END AS amount_due,
                   CASE WHEN $4 THEN total_margin END AS total_margin,
                   CASE WHEN $5 THEN
                       CASE WHEN amount_due <= 0 THEN 'paid'
                            WHEN due_date < CURRENT_DATE THEN 'overdue' ELSE 'open' END
                   END AS status,
                   (coalesce(erp_partner_id = ANY($11::int[]), false)
                    OR coalesce(erp_commercial_partner_id = ANY($11::int[]), false)
                    OR coalesce(erp_salesperson_partner_id = ANY($11::int[]), false)) AS excluded_sale
            FROM public.unified_invoices
            WHERE tenant_id = $1 AND erp_company_id = ANY($10::int[])
              AND ($2 OR jsonb_exists($3::jsonb -> erp_company_id::text, warehouse_name))
              AND ($8::text IS NULL OR warehouse_name = $8)
              AND ($9::text IS NULL OR sales_channel = $9)
              AND ($6 OR ($5 AND amount_due > 0 AND due_date < CURRENT_DATE))
        ),
        unified_invoices AS MATERIALIZED (
            SELECT id, tenant_id, external_id, invoice_number, customer_name, salesperson_name, warehouse_name,
                   erp_company_id, invoice_date, due_date, total_amount, amount_due, total_margin, status
            FROM authorized_invoices WHERE $6 AND NOT excluded_sale
        ),
        unified_receivables AS MATERIALIZED (
            SELECT id, erp_company_id, invoice_number, customer_name, warehouse_name, invoice_date,
                   due_date, amount_due, status FROM authorized_invoices WHERE $5 AND amount_due > 0
        ),
        unified_invoice_lines AS MATERIALIZED (
            SELECT l.id, l.tenant_id, l.invoice_id, l.product_id, l.quantity, l.unit_price,
                   CASE WHEN $4 THEN l.unit_cost END AS unit_cost, l.subtotal,
                   CASE WHEN $4 THEN l.line_margin END AS line_margin
            FROM public.unified_invoice_lines l JOIN unified_invoices i
              ON i.id = l.invoice_id AND i.tenant_id = l.tenant_id
            WHERE l.tenant_id = $1 AND $6
        ),
        unified_products AS MATERIALIZED (
            SELECT p.id, p.tenant_id, p.external_id, p.sku, p.name, p.category,
                   CASE WHEN $4 THEN p.cost_price END AS cost_price, p.sale_price,
                   CASE WHEN $7 THEN s.available END AS current_stock, h.last_sale_date
            FROM public.unified_products p
            LEFT JOIN LATERAL (
                SELECT SUM(available) AS available
                FROM public.warehouse_stock w
                WHERE w.tenant_id = $1 AND w.product_id = p.id
                  AND w.erp_company_id = ANY($10::int[])
                  AND ($2 OR jsonb_exists($3::jsonb -> w.erp_company_id::text, w.warehouse_name)) AND $7
                  AND ($8::text IS NULL OR w.warehouse_name = $8)
            ) s ON TRUE
            LEFT JOIN LATERAL (
                SELECT MAX(i.invoice_date) AS last_sale_date
                FROM public.unified_invoice_lines l JOIN authorized_invoices i
                  ON i.id = l.invoice_id AND i.tenant_id = l.tenant_id
                WHERE l.product_id = p.id AND $6
            ) h ON TRUE
            WHERE p.tenant_id = $1 AND (s.available IS NOT NULL OR h.last_sale_date IS NOT NULL)
        )
        SELECT * FROM ({query}) AS business_result LIMIT 50
    """


async def execute_safe_readonly_sql(query: str, tenant_id: str, user: User, *,
                                    warehouse: str | None = None, channel: SalesChannel | None = None,
                                    company_id: int | None = None) -> list[dict]:
    tenant_uuid = UUID(tenant_id)
    if user.tenant_id != tenant_uuid or user.role in {Role.SUPERADMIN, Role.SALES_REP}:
        raise ValueError("Usuario sin autorización para consultar estos datos.")
    async with Session() as db:
        tenant = await db.get(Tenant, tenant_uuid)
    if tenant is None:
        raise ValueError("Empresa no disponible.")
    companies = company_scope(tenant, user, company_id)
    owner = user.role == Role.OWNER_ADMIN
    modules = set(user.allowed_modules)
    params = (
        tenant_uuid, owner, json.dumps(scoped_warehouses(user, companies)), user.can_view_margins,
        owner or "finanzas" in modules, owner or "ventas" in modules, owner or "inventario" in modules, warehouse, channel,
        companies, tenant.sales_exclusion_ids,
    )
    sql = scoped_query(validated_select(query))
    try:
        async with engine.begin() as connection:
            await connection.exec_driver_sql("SET TRANSACTION READ ONLY")
            await connection.exec_driver_sql("SET LOCAL statement_timeout = '4s'")
            await connection.exec_driver_sql("SET LOCAL search_path = pg_catalog")
            await connection.exec_driver_sql("SET LOCAL TIME ZONE 'America/Caracas'")
            result = await connection.exec_driver_sql(sql, params)
            return [dict(row) for row in result.mappings()]
    except DBAPIError:
        raise ValueError("No se pudo completar el SELECT. Revisa columnas, tipos y alcance.") from None
