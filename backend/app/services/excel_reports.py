from app.services.excel_exporter import ExcelColumn as Column, KortexExcelBuilder

REPORT_TITLES = {"pulso": "Pulso Ejecutivo", "ventas": "Ventas y Rentabilidad", "finanzas": "Finanzas y Cartera",
                 "inventario": "Inventario y Rotación", "clientes": "Cartera de Clientes"}
CHANNELS = {None: "Todos", "wholesale": "Al Mayor", "retail": "Al Detal"}
STATUS = {"active": "Activo", "cooling": "En pausa", "at_risk": "En riesgo"}
PERIOD = Column("period", "Período")
SALES = Column("sales", "Ventas netas", "money", "SUM")
COSTS = Column("costs", "Costos", "money", "SUM")
BALANCE = Column("amount_due", "Saldo vencido", "money", "SUM")
DAYS = Column("days_overdue", "Días de mora", "overdue")
INVOICES = (Column("customer_name", "Cliente"), Column("invoice_number", "Factura"),
            Column("due_date", "Vencimiento", "date"),
            Column("days_overdue", "Días de mora", "overdue", "AVERAGE"), BALANCE)
OVERDUE = (Column("customer_name", "Cliente"), Column("invoices", "Facturas", "integer", "SUM"),
           BALANCE, DAYS, Column("salesperson", "Vendedor"))
STOCK = (Column("sku", "SKU"), Column("name", "Producto"), Column("available", "Disponible", "stock", "SUM"))
AGED_STOCK = (*STOCK, Column("days_without_sales", "Días sin venta", "integer"), Column("value", "Capital", "money", "SUM"))
RANKING = (Column("rank", "Posición", "integer"), Column("customer", "Cliente"), SALES,
           Column("margin_rate", "Margen bruto", "percent"), Column("sales_share", "Participación acumulada", "percent"))
CUSTOMERS = (Column("customer_name", "Cliente"), Column("sales_channel", "Canal"), Column("salesperson_name", "Vendedor"),
             Column("invoice_count", "Facturas", "integer", "SUM"), Column("total_purchased", "Compras netas", "money", "SUM"),
             Column("total_margin", "Margen bruto", "money", "SUM"), Column("margin_pct", "Margen porcentual", "percent"),
             Column("open_balance", "Saldo pendiente", "money", "SUM"), Column("last_purchase_date", "Última compra", "date"),
             Column("status", "Estado", "status"))
METRICS = {
    "sales": ("Ventas netas", "money"), "margin_rate": ("Margen bruto promedio", "percent"),
    "overdue": ("Cartera vencida (+30d)", "money"), "immobilized": ("Capital inmovilizado (>60d)", "money"),
    "average_ticket": ("Ticket promedio", "money"), "profit": ("Utilidad bruta", "money"),
    "available_liquidity": ("Liquidez disponible", "money"), "receivable": ("Total por cobrar", "money"),
    "average_collection_days": ("Días de cobro (facturas pagadas)", "decimal"), "stock_turnover": ("Rotación anualizada", "decimal"),
    "inventory_days": ("Cobertura estimada de inventario", "decimal"), "stockouts": ("SKUs en quiebre", "integer"),
    "active_customers": ("Clientes con compras", "integer"), "average_per_customer": ("Ticket medio por cliente", "money"),
    "top10_concentration_pct": ("Concentración Top 10", "percent"), "churn_risk_count": ("Clientes en riesgo", "integer"),
}
KPI_ORDER = {
    "pulso": ("sales", "margin_rate", "overdue", "immobilized", "average_ticket"),
    "ventas": ("sales", "profit", "margin_rate", "average_ticket"),
    "finanzas": ("available_liquidity", "receivable", "overdue", "average_collection_days"),
    "inventario": ("stock_turnover", "inventory_days", "stockouts", "immobilized"),
    "clientes": ("active_customers", "average_per_customer", "top10_concentration_pct", "churn_risk_count"),
}


def export_analytics(module, service, data, section="all"):
    title = {"ranking": "Ranking de Clientes", "overdue_customers": "Cartera Vencida por Cliente",
             "overdue_invoices": "Cartera Vencida por Factura"}.get(section, REPORT_TITLES[module])
    names = [item["name"] for item in service.tenant.erp_companies if item["id"] in service.company_ids]
    company = service.tenant.company_name
    if names:
        company += " / " + ", ".join(names)
    if service.native:
        company += " / ERP e históricos"
    if service.warehouse:
        company += " / " + service.warehouse
    builder = KortexExcelBuilder(title, company, service.start, service.end, CHANNELS[service.channel], service.currency)
    metrics = data["metrics"]
    kpis = [(METRICS[key][0], metrics[key], METRICS[key][1]) for key in KPI_ORDER[module] if key in metrics][:4]

    def add(name, key, columns, chart=None, *, always=False):
        rows = data.get(key, [])
        if not rows and not always and builder.workbook.worksheets:
            return
        visible = [column for column in columns if not rows or any(column.key in row for row in rows)]
        builder.add_table(name, visible, rows, kpis=kpis if not builder.workbook.worksheets else (),
                          chart=chart if len(visible) > 1 else None)

    trend = (PERIOD, SALES, *((COSTS,) if service.margins else ()))
    category = (Column("category", "Categoría"), SALES, Column("units", "Unidades", "integer", "SUM"),
                *((Column("margin", "Margen bruto", "money", "SUM"),) if service.margins else ()))
    products = (Column("sku", "SKU"), Column("product", "Producto"), SALES, Column("units", "Unidades", "integer", "SUM"),
                *((Column("margin_rate", "Margen bruto", "percent"),) if service.margins else ()))
    ranking = tuple(column for column in RANKING if service.margins or column.kind != "percent" or column.key == "sales_share")
    if section == "ranking":
        add("Ranking de clientes", "customers", ranking)
    elif section == "overdue_customers":
        add("Cartera por cliente", section, OVERDUE)
    elif section == "overdue_invoices":
        add("Cartera por factura", section, INVOICES)
    elif module in {"pulso", "ventas"}:
        add("Evolución de ingresos", "trend", trend, "line")
        if service.native and service.margins:
            data = {**data, "sales_summary": [{"sales": metrics["sales"], "costs": metrics["costs"],
                                               "profit": metrics["profit"], "rate": metrics["margin_rate"]}]}
            add("Rentabilidad", "sales_summary", (SALES, COSTS, Column("profit", "Utilidad bruta", "money"),
                                                 Column("rate", "Margen bruto", "percent")))
        add("Ventas por categoría", "categories", category, "donut" if module == "pulso" else "bar")
        add("Productos", "products", products)
        if module == "pulso":
            add("Cartera +30 días", "overdue_30_invoices", INVOICES)
            add("Stock crítico", "shortages", STOCK)
        else:
            if service.native:
                origin_columns = (Column("origin", "Origen"), Column("invoices", "Ventas", "integer", "SUM"), SALES)
                if service.margins:
                    origin_columns += (COSTS, Column("profit", "Utilidad bruta", "money", "SUM"))
                add("Ventas por origen", "origins", origin_columns)
            add("Ranking de clientes", "customers", ranking)
            add("Ventas por vendedor", "salespeople", (Column("salesperson", "Vendedor"), SALES), "bar")
            add("Ventas por almacén", "warehouses", (Column("warehouse", "Almacén"), SALES), "bar")
            if comparison := data.get("channel_comparison"):
                data = {**data, "channels": [{**row, "channel": CHANNELS[row["channel"]]} for row in comparison["channels"]]}
                add("Mayor y Detal", "channels", (Column("channel", "Canal"), SALES, Column("invoices", "Facturas", "integer", "SUM")))
    elif module == "finanzas":
        add("Antigüedad de cartera", "aging", (PERIOD, Column("amount", "Saldo", "money", "SUM")), "bar")
        add("Vencimientos a 30 días", "cashflow", (PERIOD, Column("amount", "Entradas", "money", "SUM"), Column("outflow", "Salidas", "money", "SUM")), "line")
        if service.native and "payable" in metrics:
            data = {**data, "balances": [{"label": name, "amount": metrics[k]} for k, name in (
                ("receivable", "Por cobrar a clientes"), ("financed_receivable", "Cuotas pendientes brutas"),
                ("payable", "Por pagar a proveedores"), ("overdue_payable", "Por pagar vencido"),
                ("available_liquidity", "Liquidez disponible"))]}
            add("Saldos actuales", "balances", (Column("label", "Concepto"), Column("amount", "USD", "money")))
            add("Compras pendientes", "payables", (Column("supplier", "Proveedor"), Column("number", "Compra"),
                Column("due_date", "Vencimiento", "date"), Column("balance", "Saldo", "money", "SUM")))
            for currency in ("USD", "VES"):
                accounts = [row for row in data["cash_accounts"] if row["currency"] == currency]
                if accounts:
                    builder.currency = currency
                    builder.add_table("Flujo real " + currency, (Column("account", "Cuenta"),
                        *(Column(key, name, "money", "SUM") for key, name in (
                            ("opening", "Saldo inicial"), ("income", "Entradas"), ("outflow", "Salidas"),
                            ("net", "Flujo neto"), ("closing", "Saldo final")))), accounts)
            builder.currency = service.currency
        add("Cartera por cliente", "overdue_customers", OVERDUE)
        add("Cartera por factura", "overdue_invoices", INVOICES)
    elif module == "inventario":
        kind = "money" if service.margins else "integer"
        add("Antigüedad de inventario", "stock_aging", (PERIOD, Column("amount", "Valor al costo" if service.margins else "Unidades", kind, "SUM")), "donut")
        if service.native and service.margins:
            add("Inventario valorizado", "stock_values", (*STOCK, Column("valuation", "Valor al costo", "money", "SUM")))
        add("Baja rotación", "stock_alerts", AGED_STOCK)
        add("Stock crítico", "shortages", STOCK)
        add("Sugerencias de reposición", "reorder", (*STOCK, Column("suggested", "Compra sugerida", "integer", "SUM")))
    else:
        data = {**data, "customers": [{**row, "status": STATUS[row["status"]],
                                      "sales_channel": CHANNELS[row["sales_channel"]] if row["sales_channel"] else "Sin clasificar"}
                                     for row in data["customers"]]}
        add("Cartera de clientes", "customers", tuple(c for c in CUSTOMERS if service.margins or c.key not in {"total_margin", "margin_pct"}))
    return builder.response()
