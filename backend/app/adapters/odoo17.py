import xmlrpc.client
from collections import defaultdict
from datetime import date
from decimal import Decimal
from itertools import islice
from urllib.parse import urlsplit

from app.adapters.base import ERPAdapter, Finance, Invoice, InvoiceLine, Product, Snapshot
from app.core.sales_channels import SalesChannel, SalesChannelRule, classify_sources, normalize_source
from app.core.sales_exclusions import excluded_contact_ids


class TimeoutHTTP(xmlrpc.client.Transport):
    def make_connection(self, host):
        connection = super().make_connection(host)
        connection.timeout = 20
        return connection


class TimeoutHTTPS(xmlrpc.client.SafeTransport):
    def make_connection(self, host):
        connection = super().make_connection(host)
        connection.timeout = 20
        return connection


def number(value) -> Decimal:
    return Decimal(str(value or 0))


def relation_id(value) -> int | None:
    return value[0] if value else None


def relation_name(value) -> str | None:
    return value[1] if value else None


class Odoo17Adapter(ERPAdapter):
    def __init__(self, url: str, database: str, username: str, api_key: str, *,
                 sales_channel_rule: SalesChannelRule = SalesChannelRule.JOURNAL_POS,
                 sales_channel_mapping: dict[str, SalesChannel] | None = None):
        self.url = url.rstrip("/")
        self.database = database
        self.username = username
        self.api_key = api_key
        self.sales_channel_rule = sales_channel_rule
        self.sales_channel_mapping = sales_channel_mapping or {}
        parsed = urlsplit(self.url)
        if not parsed.hostname or parsed.scheme not in {"http", "https"} or parsed.username is not None:
            raise ValueError("URL de Odoo inválida.")
        self.transport = TimeoutHTTPS if parsed.scheme == "https" else TimeoutHTTP
        self.uid = None
        self.context = {"active_test": False, "lang": "en_US"}

    def _proxy(self, service):
        return xmlrpc.client.ServerProxy(f"{self.url}/xmlrpc/2/{service}", transport=self.transport())

    def test_connection(self):
        with self._proxy("common") as common:
            version = common.version()
            if version["server_version_info"][0] != 17:
                raise ValueError("La instancia debe usar Odoo 17.")
            self.uid = common.authenticate(self.database, self.username, self.api_key, {})
        if not self.uid:
            raise ValueError("Odoo rechazó las credenciales.")
        with self._proxy("object") as models:
            if not self._call(models, "account.move", "check_access_rights", ["read"]):
                raise ValueError("La cuenta de Odoo requiere acceso de lectura a facturas.")

    def _call(self, models, model, method, args, **kwargs):
        return models.execute_kw(self.database, self.uid, self.api_key, model, method, args,
                                 {"context": self.context, **kwargs})

    def _rows(self, models, model, domain, fields):
        last_id = 0
        while True:
            batch = self._call(models, model, "search_read", [[*domain, ("id", ">", last_id)]],
                               fields=fields, order="id", limit=500)
            if not batch:
                return
            yield from batch
            last_id = batch[-1]["id"]

    def fetch_snapshot(self) -> Snapshot:
        return self.fetch_snapshots([])[0][1]

    def _companies(self, models):
        account = self._call(models, "res.users", "read", [[self.uid]], fields=["company_id", "company_ids"])[0]
        primary = relation_id(account["company_id"])
        return primary, self._call(models, "res.company", "read", [account["company_ids"]],
                                   fields=["name", "partner_id", "currency_id"])

    def discover_companies(self):
        self.test_connection()
        with self._proxy("object") as models:
            primary, rows = self._companies(models)
            return [{"id": row["id"], "name": row["name"], "currency": relation_name(row["currency_id"]),
                     "partner_id": relation_id(row["partner_id"]), "default": row["id"] == primary} for row in rows]

    def find_partners(self, query, ids=None):
        self.test_connection()
        domain = [("id", "in", ids)] if ids is not None else ["|", ("name", "ilike", query), ("vat", "ilike", query)]
        with self._proxy("object") as models:
            rows = self._call(models, "res.partner", "search_read", [domain], fields=["display_name"],
                              limit=len(ids) if ids is not None else 20, order="name,id",
                              context={**self.context, "active_test": False})
        return [{"id": row["id"], "name": row["display_name"]} for row in rows]

    def group_partner_ids(self, partner_ids):
        # Las ventas entre compañías suelen usar contactos duplicados de la empresa; se agrupan por RIF.
        self.test_connection()
        with self._proxy("object") as models:
            vats = {row["vat"].strip() for row in self._call(
                models, "res.partner", "read", [list(partner_ids)], fields=["vat"]) if row["vat"] and row["vat"].strip()}
            matches = self._call(models, "res.partner", "search", [[("vat", "in", sorted(vats))]]) if vats else []
        return sorted(set(partner_ids).union(matches))

    def preview_sales(self, company_ids, employee_ids, group_ids):
        excluded = excluded_contact_ids(employee_ids, group_ids)
        if not excluded:
            return {"invoices": 0, "sales": Decimal(0)}
        self.test_connection()
        total, count = Decimal(0), 0
        with self._proxy("object") as models:
            for company in company_ids:
                self.context["allowed_company_ids"] = [company]
                for invoice in self._rows(models, "account.move", [
                    ("company_id", "=", company), ("move_type", "=", "out_invoice"), ("state", "=", "posted"),
                    "|", "|", ("partner_id", "in", excluded), ("commercial_partner_id", "in", excluded),
                    ("invoice_user_id.partner_id", "in", excluded),
                ], ["amount_untaxed_signed"]):
                    total += number(invoice["amount_untaxed_signed"])
                    count += 1
        return {"invoices": count, "sales": total}

    def fetch_snapshots(self, company_ids):
        self.test_connection()
        with self._proxy("object") as models:
            primary, companies = self._companies(models)
            available = {row["id"]: row for row in companies}
            if not set(company_ids or [primary]) <= available.keys():
                raise ValueError("Una razón social seleccionada ya no está disponible en Odoo.")
            return [(company_id if company_ids else 0, self._fetch_company(models, company_id, available[company_id]))
                    for company_id in (company_ids or [primary])]

    def _fetch_company(self, models, company_id, company):
        self.context["allowed_company_ids"] = [company_id]
        currency = relation_name(company["currency_id"])
        own_company = [("company_id", "=", company_id)]
        warehouses = {row["id"]: row["name"] for row in self._rows(
            models, "stock.warehouse", own_company, ["name"])}
        if len(set(warehouses.values())) != len(warehouses):
            raise ValueError("Los nombres de almacén deben ser únicos en la empresa de Odoo.")
        unassigned = "Sin almacén asignado"
        while unassigned in warehouses.values():
            unassigned += " ·"
        location_warehouses = {row["id"]: warehouses.get(relation_id(row["warehouse_id"])) for row in
                               self._rows(models, "stock.location", [("usage", "=", "internal")], ["warehouse_id"])}
        stock = defaultdict(lambda: defaultdict(Decimal))
        for quant in self._rows(models, "stock.quant", own_company + [("location_id.usage", "=", "internal")],
                                ["product_id", "location_id", "quantity", "reserved_quantity"]):
            name = location_warehouses.get(relation_id(quant["location_id"])) or unassigned
            stock[relation_id(quant["product_id"])][name] += (
                number(quant["quantity"]) - number(quant["reserved_quantity"])
            )
        products = {}
        for row in self._rows(models, "product.product", [("company_id", "in", [False, company_id])],
                              ["default_code", "display_name", "categ_id", "standard_price", "lst_price", "type"]):
            quantities = dict.fromkeys(warehouses.values(), Decimal(0)) if row["type"] == "product" else {}
            quantities.update(stock[row["id"]])
            products[row["id"]] = Product(str(row["id"]), row["default_code"] or f"ODOO-{row['id']}",
                                          row["display_name"], relation_name(row["categ_id"]) or "Sin categoría",
                                          number(row["standard_price"]), number(row["lst_price"]), quantities)
        invoices = self._invoices(models, own_company, products, warehouses, currency)
        finance = self._finance(models, own_company, invoices)
        return Snapshot(list(products.values()), invoices, currency, finance)

    def _finance(self, models, own_company, invoices):
        posted_lines = own_company + [("parent_state", "=", "posted")]
        cash = self._call(models, "account.move.line", "read_group", [
            posted_lines + [("account_id.account_type", "=", "asset_cash")], ["balance:sum"], [],
        ])
        cash_balance = number(cash[0]["balance"]) if cash else Decimal(0)
        payables = defaultdict(Decimal)
        for line in self._rows(models, "account.move.line", posted_lines + [
            ("move_id.move_type", "=", "in_invoice"),
            ("account_id.account_type", "=", "liability_payable"),
            ("amount_residual", "<", 0), ("date_maturity", "!=", False),
        ], ["date_maturity", "amount_residual"]):
            payables[date.fromisoformat(line["date_maturity"])] -= number(line["amount_residual"])

        settled = {}
        receipts = defaultdict(lambda: defaultdict(Decimal))
        vendor_settlements = {}
        can_read_reconciliations = self._call(models, "account.partial.reconcile", "check_access_rights", ["read"],
                                             raise_exception=False)
        if can_read_reconciliations:
            invoice_ids = {int(item.external_id): item for item in invoices}
            paid_ids = set(self._call(models, "account.move", "search", [own_company + [
                ("move_type", "=", "out_invoice"), ("state", "=", "posted"), ("payment_state", "=", "paid"),
            ]]))
            receivable_terms = self._rows(models, "account.move.line", posted_lines + [
                ("move_id.move_type", "=", "out_invoice"), ("account_id.account_type", "=", "asset_receivable"),
            ], ["move_id"])
            eligible_terms = (row for row in receivable_terms if relation_id(row["move_id"]) in invoice_ids)
            for term, paid, matched, amount in self._bank_matches(models, eligible_terms, "debit_move_id", "credit_move_id"):
                invoice_id = relation_id(term["move_id"])
                invoice = invoice_ids[invoice_id]
                receipts[invoice.external_id][paid] += amount
                if invoice.amount_due == 0 and invoice_id in paid_ids:
                    settled[invoice.external_id] = max(settled.get(invoice.external_id, date.min), matched)

            vendor_terms = self._rows(models, "account.move.line", posted_lines + [
                ("move_id.move_type", "=", "in_invoice"), ("move_id.payment_state", "=", "paid"),
                ("account_id.account_type", "=", "liability_payable"),
            ], ["move_id"])
            vendor_paid = {}
            for term, paid, _, _ in self._bank_matches(models, vendor_terms, "credit_move_id", "debit_move_id"):
                invoice_id = relation_id(term["move_id"])
                vendor_paid[invoice_id] = max(vendor_paid.get(invoice_id, date.min), paid)
            ids = list(vendor_paid)
            for offset in range(0, len(ids), 500):
                for row in self._call(models, "account.move", "read", [ids[offset:offset + 500]], fields=["invoice_date"]):
                    if row["invoice_date"]:
                        issued = date.fromisoformat(row["invoice_date"])
                        vendor_settlements[str(row["id"])] = (issued, max(issued, vendor_paid[row["id"]]))
        return Finance(cash_balance, dict(payables), settled, dict(receipts), vendor_settlements)

    def _bank_matches(self, models, terms, invoice_side, bank_side):
        while batch := list(islice(terms, 500)):
            by_id = {row["id"]: row for row in batch}
            matches = list(self._rows(models, "account.partial.reconcile", [
                (invoice_side, "in", list(by_id)), (f"{bank_side}.journal_id.type", "in", ["bank", "cash"]),
                ("amount", ">", 0),
            ], [invoice_side, bank_side, "amount", "max_date"]))
            counter_ids = sorted({relation_id(row[bank_side]) for row in matches})
            dates = {}
            for offset in range(0, len(counter_ids), 500):
                dates.update({row["id"]: date.fromisoformat(row["date"]) for row in self._call(
                    models, "account.move.line", "read", [counter_ids[offset:offset + 500]], fields=["date"],
                ) if row["date"]})
            for row in matches:
                paid = dates.get(relation_id(row[bank_side]))
                if paid is not None:
                    yield by_id[relation_id(row[invoice_side])], paid, date.fromisoformat(row["max_date"]), number(row["amount"])

    def _invoices(self, models, own_company, products, warehouses, currency):
        domain = own_company + [("move_type", "=", "out_invoice"), ("state", "=", "posted")]
        fields = ["name", "partner_id", "invoice_user_id", "invoice_date", "invoice_date_due",
                  "amount_total_signed", "amount_residual_signed", "currency_id", "commercial_partner_id"]
        rule = self.sales_channel_rule if self.sales_channel_mapping else None
        can_read_pos = False
        if rule == SalesChannelRule.JOURNAL_POS:
            fields.append("journal_id")
        if rule is not None:
            move_fields = self._call(models, "account.move", "fields_get", [], attributes=["type"])
            if rule == SalesChannelRule.SALES_TEAM and "team_id" in move_fields:
                fields.append("team_id")
            if rule != SalesChannelRule.SALES_TEAM and "pos_order_ids" in move_fields:
                can_read_pos = self._call(models, "pos.order", "check_access_rights", ["read"], raise_exception=False)
        pos_field = "pricelist_id" if rule == SalesChannelRule.PRICELIST else "config_id"
        invoices = []
        line_fields = ["move_id", "product_id", "quantity", "price_unit", "price_subtotal", "balance"]
        available = self._call(models, "account.move.line", "fields_get", [], attributes=["type"])
        optional = [field for field in ("sale_line_ids", "purchase_price", "margin") if field in available]
        moves = self._rows(models, "account.move", domain, fields)
        user_partners = {}
        while batch := list(islice(moves, 200)):
            pos_sources = defaultdict(list)
            if can_read_pos:
                for order in self._rows(models, "pos.order", own_company + [
                    ("account_move", "in", [move["id"] for move in batch]),
                ], ["account_move", pos_field]):
                    pos_sources[relation_id(order["account_move"])].append(relation_name(order[pos_field]))
            missing = {relation_id(move["invoice_user_id"]) for move in batch} - user_partners.keys() - {None}
            if missing:
                user_partners.update({row["id"]: relation_id(row["partner_id"]) for row in self._call(
                    models, "res.users", "read", [sorted(missing)], fields=["partner_id"])})
            lines_by_move = defaultdict(list)
            sale_ids = set()
            for line in self._rows(models, "account.move.line",
                                   [("move_id", "in", [row["id"] for row in batch]), ("display_type", "=", "product")],
                                   line_fields + optional):
                lines_by_move[relation_id(line["move_id"])].append(line)
                sale_ids.update(line.get("sale_line_ids", []))
            orders_by_line = {}
            if sale_ids:
                order_lines = list(self._rows(models, "sale.order.line", [("id", "in", list(sale_ids))], ["order_id"]))
                order_ids = {relation_id(line["order_id"]) for line in order_lines}
                order_fields = ["warehouse_id"]
                if rule == SalesChannelRule.PRICELIST:
                    order_fields.append("pricelist_id")
                orders = {row["id"]: row for row in self._rows(models, "sale.order", [
                    ("id", "in", list(order_ids)),
                ], order_fields)}
                orders_by_line = {line["id"]: orders.get(relation_id(line["order_id"]), {}) for line in order_lines}
            for move in batch:
                lines = []
                all_warehouses = set()
                order_price_lists = set()
                is_base = relation_name(move["currency_id"]) == currency
                source_lines = lines_by_move[move["id"]]
                rates = [-number(row["balance"]) / number(row["price_subtotal"]) for row in source_lines
                         if row["price_subtotal"] and row["balance"]]
                for row in source_lines:
                    for sale_id in row.get("sale_line_ids") or [None]:
                        order = orders_by_line.get(sale_id, {})
                        all_warehouses.add(warehouses.get(relation_id(order.get("warehouse_id"))))
                        if rule == SalesChannelRule.PRICELIST and sale_id is not None:
                            order_price_lists.add(relation_name(order.get("pricelist_id")))
                    product = products.get(relation_id(row["product_id"]))
                    standard_cost = product.cost_price if product else Decimal(0)
                    cost = number(row["purchase_price"]) if "margin" in row and "purchase_price" in row else standard_cost
                    subtotal = -number(row["balance"])
                    rate = Decimal(1) if is_base else (
                        subtotal / number(row["price_subtotal"]) if row["price_subtotal"] else
                        (rates[0] if rates else Decimal(0))
                    )
                    units, price = number(row["quantity"]), number(row["price_unit"]) * rate
                    margin = number(row["margin"]) * rate if "margin" in row else (price - cost) * units
                    lines.append(InvoiceLine(product.external_id if product else None, units, price, cost, subtotal, margin))
                day = date.fromisoformat(move["invoice_date"])
                channel = self._sales_channel(rule, move, pos_sources[move["id"]], order_price_lists)
                invoices.append(Invoice(
                    str(move["id"]), move["name"], relation_name(move["partner_id"]) or "Sin cliente",
                    relation_name(move["invoice_user_id"]), next(iter(all_warehouses)) if len(all_warehouses) == 1 else None,
                    day, date.fromisoformat(move["invoice_date_due"]) if move["invoice_date_due"] else day,
                    number(move["amount_total_signed"]), number(move["amount_residual_signed"]), lines, channel,
                    relation_id(move["partner_id"]), relation_id(move.get("commercial_partner_id") or move["partner_id"]),
                    user_partners.get(relation_id(move["invoice_user_id"])),
                ))
        return invoices

    def _sales_channel(self, rule, move, pos_sources, order_price_lists):
        mapping = self.sales_channel_mapping
        if rule == SalesChannelRule.JOURNAL_POS:
            # Si el POS tiene un mapeo explícito, es más específico que el diario contable.
            if any(name and normalize_source(name) in mapping for name in pos_sources):
                return classify_sources(pos_sources, mapping)
            return classify_sources([relation_name(move.get("journal_id"))], mapping)
        if rule == SalesChannelRule.SALES_TEAM:
            return classify_sources([relation_name(move.get("team_id"))], mapping)
        if rule == SalesChannelRule.PRICELIST:
            return classify_sources([*order_price_lists, *pos_sources], mapping)
        return None
