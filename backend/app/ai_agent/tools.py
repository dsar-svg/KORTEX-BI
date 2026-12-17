import json
import re
from uuid import UUID

from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlglot import ErrorLevel, exp, parse
from sqlglot.errors import SqlglotError

from app.core.access import business_today, company_scope, scoped_warehouses
from app.core.db import Session, engine
from app.core.sales_channels import SalesChannel
from app.models import Role, Tenant, User
from app.services import operation_reports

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

PHYSICAL_TABLES = (
    "sales_documents", "customers", "warehouses", "returns", "return_lines", "history_entries",
    "sales_document_lines", "products", "stock", "inventory_layers", "tenants",
)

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


def get_schema_context(user: User, native: bool = False, end=None):
    tables = {name: dict(columns) for name, columns in SCHEMA.items()}
    if native:
        tables["unified_invoices"]["external_id"] = "sale (venta), opening (saldo de apertura) o adjustment (devolución NC)"
        tables["unified_invoices"]["origin"] = "KÓRTEX ERP o Histórico · sistema de origen"
        tables["unified_invoice_lines"].pop("id", None)
        tables["unified_invoice_lines"]["unit_price"] = "Precio unitario neto (subtotal / quantity)"
    cutoff = str(end) if end else "la fecha de corte del período"
    return {
        "source": "operations" if native else "connected",
        "tables": tables,
        "money": ("Montos en USD (KÓRTEX ERP e históricos). Ventas netas: SUM(subtotal) de unified_invoice_lines "
                  "(las devoluciones NC restan en su fecha y las aperturas no cuentan como ventas). "
                  "Ticket promedio (sobre unified_invoices, sin unir líneas): COALESCE(SUM(total_amount) / "
                  "NULLIF(COUNT(*) FILTER (WHERE external_id = 'sale'), 0), 0). "
                  f"Cartera: unified_receivables con invoice_date <= '{cutoff}' (saldo vigente al corte; incluye aperturas, "
                  "sin límite inferior de fecha y sin cuotas financiadas)."
                  if native else "Los montos están en la moneda base de la empresa. Usa SUM(subtotal) para ventas netas y unified_receivables para cartera contable."),
        "permissions": "Costos y márgenes visibles." if user.can_view_margins else "Costos y márgenes enmascarados.",
        "limits": "SELECT con tablas sin esquema, máximo 50 filas. Emplea fechas ISO y alias distintos.",
    }


def validated_select(query: str) -> str:
    # El modelo suele cerrar el SELECT con un único «;»; se admite solo al final, nunca entre sentencias.
    cleaned = query.strip().removesuffix(";").rstrip()
    if len(cleaned) > 12000 or FORBIDDEN.search(cleaned):
        raise ValueError("Usa una sola consulta SELECT sobre el esquema permitido.")
    try:
        statements = parse(cleaned, read="postgres", error_level=ErrorLevel.RAISE)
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


def native_scoped_query(query: str, schema: str = "public") -> str:
    """Misma autorización y enmascaramiento sobre Operación + históricos ($11=tenant, $12=balances, $13=channel).

    Las tablas físicas se califican con `schema` para que el sandbox pueda mantener `search_path = pg_catalog`.
    """
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", schema):
        raise ValueError("Esquema inválido.")
    from app.services.operation_reports import DOCUMENTS, LINES, PRODUCTS, STOCK

    def qualify(sql: str) -> str:
        sql = sql.replace(":tenant", "$11").replace(":balances", "$12").replace(":channel", "$13")
        for table in PHYSICAL_TABLES:
            sql = re.sub(rf"\b{table}\b", f'{schema}.{table}', sql)
        return sql

    ctes = ",\n".join(
        f"{name} AS MATERIALIZED ({qualify(sql)})"
        for name, sql in (("op_documents", DOCUMENTS), ("op_lines", LINES), ("op_products", PRODUCTS), ("op_stock", STOCK))
    )
    return f"""
        WITH {ctes},
        doc_totals AS MATERIALIZED (
            SELECT invoice_id, SUM(subtotal) AS total_amount, SUM(line_margin) AS total_margin
            FROM op_lines GROUP BY invoice_id
        ),
        authorized_invoices AS MATERIALIZED (
            SELECT d.id, d.tenant_id, d.external_id, d.invoice_number, d.customer_name, d.salesperson_name,
                   d.warehouse_name, d.erp_company_id, d.invoice_date, d.due_date, d.origin,
                   t.total_amount,
                   CASE WHEN $4 THEN t.total_margin END AS total_margin,
                   CASE WHEN $5 THEN d.amount_due END AS amount_due,
                   CASE WHEN $5 THEN
                       CASE WHEN d.amount_due <= 0 THEN 'paid'
                            WHEN d.due_date < CURRENT_DATE THEN 'overdue' ELSE 'open' END
                   END AS status
            FROM op_documents d
            LEFT JOIN doc_totals t ON t.invoice_id = d.id
            WHERE d.tenant_id = $1 AND d.erp_company_id = ANY($10::int[])
              AND ($2 OR jsonb_exists($3::jsonb -> d.erp_company_id::text, d.warehouse_name))
              AND ($8::text IS NULL OR d.warehouse_name = $8)
              AND ($9::text IS NULL OR d.sales_channel = $9)
        ),
        unified_invoices AS MATERIALIZED (
            SELECT id, tenant_id, external_id, invoice_number, customer_name, salesperson_name, warehouse_name,
                   erp_company_id, invoice_date, due_date, total_amount, amount_due, total_margin, status, origin
            FROM authorized_invoices WHERE $6 AND external_id <> 'opening'
        ),
        unified_receivables AS MATERIALIZED (
            SELECT id, erp_company_id, invoice_number, customer_name, warehouse_name, invoice_date,
                   due_date, amount_due, status FROM authorized_invoices WHERE $5 AND amount_due > 0
        ),
        unified_invoice_lines AS MATERIALIZED (
            SELECT l.invoice_id, l.tenant_id, l.product_id, l.quantity,
                   CASE WHEN $4 THEN l.unit_cost END AS unit_cost,
                   CASE WHEN l.quantity <> 0 THEN l.subtotal / l.quantity END AS unit_price,
                   l.subtotal, CASE WHEN $4 THEN l.line_margin END AS line_margin
            FROM op_lines l JOIN unified_invoices i
              ON i.id = l.invoice_id AND i.tenant_id = l.tenant_id
            WHERE l.tenant_id = $1 AND $6
        ),
        stock_totals AS MATERIALIZED (
            SELECT product_id, SUM(available) AS available
            FROM op_stock w
            WHERE w.tenant_id = $1 AND w.erp_company_id = ANY($10::int[])
              AND ($2 OR jsonb_exists($3::jsonb -> w.erp_company_id::text, w.warehouse_name))
              AND ($8::text IS NULL OR w.warehouse_name = $8) AND $7
            GROUP BY product_id
        ),
        sale_dates AS MATERIALIZED (
            SELECT l.product_id, MAX(i.invoice_date) AS last_sale_date
            FROM op_lines l JOIN unified_invoices i ON i.id = l.invoice_id AND i.tenant_id = l.tenant_id
            WHERE l.tenant_id = $1 AND i.external_id = 'sale' AND $6
            GROUP BY l.product_id
        ),
        unified_products AS MATERIALIZED (
            SELECT p.id, p.tenant_id, p.sku AS external_id, p.sku, p.name, p.category,
                   CASE WHEN $4 THEN p.cost_price END AS cost_price, p.sale_price,
                   s.available AS current_stock, h.last_sale_date
            FROM op_products p
            LEFT JOIN stock_totals s ON s.product_id = p.id
            LEFT JOIN sale_dates h ON h.product_id = p.id
            WHERE p.tenant_id = $1 AND (s.available IS NOT NULL OR h.last_sale_date IS NOT NULL)
        )
        SELECT * FROM ({query}) AS business_result LIMIT 50
    """


async def resolve_source(db, tenant: Tenant, user: User, company_id: int | None, source: str | None) -> bool:
    native = await operation_reports.native_source(db, tenant, company_id)
    if source == "operations" and not native:
        if (tenant.product_type != "erp" or tenant.is_demo or company_id is not None or user.role != Role.OWNER_ADMIN):
            raise ValueError("Operación no está disponible en este alcance.")
        native = True
    if native and user.role != Role.OWNER_ADMIN:
        if company_id is not None and company_id != 0:
            raise ValueError("Operación no está disponible en ese alcance.")
    return native


async def execute_safe_readonly_sql(query: str, tenant_id: str, user: User, *,
                                    warehouse: str | None = None, channel: SalesChannel | None = None,
                                    company_id: int | None = None, source: str | None = None,
                                    _schema: str = "public") -> list[dict]:
    tenant_uuid = UUID(tenant_id)
    if user.tenant_id != tenant_uuid or user.role in {Role.SUPERADMIN, Role.SALES_REP}:
        raise ValueError("Usuario sin autorización para consultar estos datos.")
    validated = validated_select(query)
    owner = user.role == Role.OWNER_ADMIN
    modules = set(user.allowed_modules)
    can_finance = owner or "finanzas" in modules
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", _schema):
        raise ValueError("Esquema inválido.")
    search_path = "public, pg_catalog" if _schema == "public" else f'"{_schema}", pg_catalog'
    try:
        async with engine.connect() as connection:
            await connection.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            await connection.exec_driver_sql("SET LOCAL statement_timeout = '4s'")
            await connection.exec_driver_sql(f"SET LOCAL search_path = {search_path}")
            await connection.exec_driver_sql("SET LOCAL TIME ZONE 'America/Caracas'")
            async with AsyncSession(bind=connection) as db:
                tenant = await db.get(Tenant, tenant_uuid)
                if tenant is None:
                    raise ValueError("Empresa no disponible.")
                native = await resolve_source(db, tenant, user, company_id, source)
                companies = [0] if native else company_scope(tenant, user, company_id)
                balances = (await operation_reports.open_balances(db, tenant_uuid, business_today())
                            if native and can_finance else {})
                warehouses = scoped_warehouses(user, companies)
                exclusions = [] if native else tenant.sales_exclusion_ids
            params = (
                tenant_uuid, owner, json.dumps(warehouses), user.can_view_margins,
                can_finance, owner or "ventas" in modules, owner or "inventario" in modules, warehouse, channel,
                companies, exclusions,
            )
            if native:
                params = (*params[:10], tenant_uuid, json.dumps(balances), channel.value if channel else None)
                sql = native_scoped_query(validated, schema=_schema)
            else:
                sql = scoped_query(validated)
            result = await connection.exec_driver_sql(sql, params)
            return [dict(row) for row in result.mappings()]
    except DBAPIError:
        raise ValueError("No se pudo completar el SELECT. Revisa columnas, tipos y alcance.") from None
