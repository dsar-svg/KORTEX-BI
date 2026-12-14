"""Comisiones: margen exacto por línea, importes fijados y reversos con fecha propia."""
from collections import defaultdict
from datetime import date, datetime, UTC
from decimal import Decimal, ROUND_HALF_UP
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (CommissionPlan, CommissionRule, DocumentKind, DocumentStatus, Product, Return, ReturnLine,
                        SalesDocument, SalesDocumentLine)
from app.services.documents import label, lines_of, money
from app.services.returns import return_label

ZERO = Decimal(0)
CENT = Decimal("0.01")
HUNDRED = Decimal(100)


def clean_seller(value: str | None) -> str:
    return " ".join((value or "").split())


def seller_key(value: str | None) -> str:
    return clean_seller(value).casefold()


def stored_decimal(value: Decimal, scale: str) -> Decimal:
    return value.quantize(Decimal(scale), ROUND_HALF_UP)


def raw_amounts(line, quantity: Decimal) -> dict[str, Decimal]:
    quantity = stored_decimal(quantity, "0.0001")
    unit_price = stored_decimal(line.unit_price, "0.0001")
    unit_cost = stored_decimal(line.unit_cost, "0.0001")
    discount = stored_decimal(line.discount_pct, "0.001")
    net = quantity * unit_price * (1 - discount / HUNDRED)
    cost = quantity * unit_cost
    profit = net - cost
    margin = profit / net * HUNDRED if net > 0 else (Decimal(-100) if cost > 0 else ZERO)
    return {"net": net, "cost": cost, "profit": profit, "margin_pct": margin, "commission": ZERO}


def rounded_shares(values: list[Decimal], keys: list | None = None) -> list[Decimal]:
    """Reparte centavos por resto mayor y desempata por ID, nunca por la posición en el editor."""
    rounded = [money(value) for value in values]
    difference = int((money(sum(values, ZERO)) - sum(rounded, ZERO)) / CENT)
    if not difference:
        return rounded
    residuals = [value - rounded_value for value, rounded_value in zip(values, rounded)]
    keys = keys or list(range(len(values)))
    order = sorted(range(len(values)), key=lambda index: str(keys[index]))
    order.sort(key=lambda index: residuals[index], reverse=difference > 0)
    for step in range(abs(difference)):
        rounded[order[step % len(order)]] += CENT if difference > 0 else -CENT
    return rounded


def document_amounts(lines: list[SalesDocumentLine]) -> list[dict[str, Decimal]]:
    raw = [raw_amounts(line, line.quantity) for line in lines]
    nets = rounded_shares([item["net"] for item in raw], [line.id for line in lines])
    costs = rounded_shares([item["cost"] for item in raw], [line.id for line in lines])
    return [{**item, "net": net, "cost": cost, "profit": net - cost}
            for item, net, cost in zip(raw, nets, costs)]


def line_amounts(line, quantity: Decimal, commission_pct: Decimal = ZERO) -> dict[str, Decimal]:
    amounts = raw_amounts(line, quantity)
    amounts["commission"] = money(amounts["net"] * commission_pct / HUNDRED)
    amounts["net"] = money(amounts["net"])
    amounts["cost"] = money(amounts["cost"])
    amounts["profit"] = amounts["net"] - amounts["cost"]
    return amounts


class RuleBook:
    def __init__(self, plans: list[CommissionPlan], rules: list[CommissionRule]):
        grouped = defaultdict(list)
        for rule in rules:
            grouped[rule.plan_id].append(rule)
        self.plans = defaultdict(list)
        self.names = {}
        for plan in sorted(plans, key=lambda item: (item.valid_from, item.salesperson_key)):
            key = plan.salesperson_key
            self.plans[key].append((plan.valid_from, plan.id, sorted(grouped[plan.id], key=lambda item: item.min_margin_pct)))
            self.names[key] = plan.salesperson

    def find(self, salesperson: str, day: date, margin_pct: Decimal) -> tuple[Decimal, UUID | None]:
        key = seller_key(salesperson)
        valid = [(plan_id, rules) for start, plan_id, rules in self.plans.get(key, []) if start <= day]
        if not valid:
            return ZERO, None
        plan_id, rules = valid[-1]
        applicable = [rule for rule in rules if rule.min_margin_pct <= margin_pct]
        return (applicable[-1].commission_pct if applicable else ZERO), plan_id


async def load_rule_book(db: AsyncSession, tenant_id: UUID) -> RuleBook:
    plans = list(await db.scalars(select(CommissionPlan).where(CommissionPlan.tenant_id == tenant_id)))
    rules = list(await db.scalars(select(CommissionRule).join(CommissionPlan, CommissionPlan.id == CommissionRule.plan_id)
                                  .where(CommissionPlan.tenant_id == tenant_id))) if plans else []
    return RuleBook(plans, rules)


def stored_snapshot(line) -> dict | None:
    if line.commission_has_plan is None:
        return None
    return {"has_plan": line.commission_has_plan, "plan_id": getattr(line, "commission_plan_id", None),
            "margin_pct": line.commission_margin_pct, "pct": line.commission_pct, "net": line.commission_net,
            "profit": line.commission_profit, "commission": line.commission_amount}


def assign_snapshot(line, snapshot: dict):
    line.commission_has_plan = snapshot["has_plan"]
    if hasattr(line, "commission_plan_id"):
        line.commission_plan_id = snapshot.get("plan_id")
    line.commission_margin_pct = snapshot["margin_pct"]
    line.commission_pct = snapshot["pct"]
    line.commission_net = snapshot["net"]
    line.commission_profit = snapshot["profit"]
    line.commission_amount = snapshot["commission"]


def sale_snapshots(document: SalesDocument, lines: list[SalesDocumentLine], book: RuleBook,
                   reconsider_unplanned: bool = False) -> dict[UUID, dict]:
    result = {}
    amounts_by_id = {line.id: amounts for line, amounts in zip(lines, document_amounts(lines))}
    pending = []
    for line in lines:
        stored = stored_snapshot(line)
        if stored is not None and not (reconsider_unplanned and not stored["has_plan"]):
            result[line.id] = stored
            continue
        amounts = amounts_by_id[line.id]
        rate, plan_id = book.find(document.salesperson, document.doc_date, amounts["margin_pct"])
        result[line.id] = {"has_plan": plan_id is not None, "plan_id": plan_id, "margin_pct": amounts["margin_pct"],
                           "pct": rate, "net": amounts["net"], "profit": amounts["profit"], "commission": ZERO}
        pending.append(line)
    # La comisión se calcula sobre el neto exacto y se redondea como total; no depende del reparto del subtotal.
    raw_commissions = [raw_amounts(line, line.quantity)["net"] * result[line.id]["pct"] / HUNDRED for line in pending]
    shares = rounded_shares(raw_commissions, [line.id for line in pending])
    for line, commission in zip(pending, shares):
        result[line.id]["commission"] = commission
    return result


def _return_slice(source: dict, source_quantity: Decimal, quantity: Decimal) -> dict:
    return {key: money(source[key] * quantity / source_quantity) for key in ("net", "profit", "commission")}


def new_return_snapshot(source_line: SalesDocumentLine, before: Decimal, after: Decimal) -> dict:
    source = stored_snapshot(source_line)
    if source is None:
        raise ValueError("La línea de venta debe tener su comisión fijada antes de devolver.")
    previous = _return_slice(source, source_line.quantity, before)
    current = _return_slice(source, source_line.quantity, after)
    return {"has_plan": source["has_plan"], "margin_pct": source["margin_pct"], "pct": source["pct"],
            **{key: current[key] - previous[key] for key in ("net", "profit", "commission")}}


def reconcile_return_amounts(items: list[tuple[ReturnLine, dict]], target: Decimal, force: bool = False):
    """El neto de la NC cuadra con su subtotal oficial; la comisión conserva el reparto de la venta."""
    difference = int((target - sum((snapshot["net"] for _, snapshot in items), ZERO)) / CENT)
    candidates = [(line, snapshot) for line, snapshot in items if force or stored_snapshot(line) is None]
    if not difference or not candidates:
        return
    residuals = [raw_amounts(line, line.quantity)["net"] - money(raw_amounts(line, line.quantity)["net"])
                 for line, _ in candidates]
    order = sorted(range(len(candidates)), key=lambda index: candidates[index][0].position)
    order.sort(key=lambda index: residuals[index], reverse=difference > 0)
    for step in range(abs(difference)):
        snapshot = candidates[order[step % len(order)]][1]
        adjustment = CENT if difference > 0 else -CENT
        snapshot["net"] += adjustment
        snapshot["profit"] += adjustment  # el costo revertido no cambia: la utilidad sí


def return_snapshots(document: SalesDocument, sale_lines: list[SalesDocumentLine], rows: list[tuple[Return, ReturnLine]],
                     book: RuleBook, reconsider_unplanned: bool = False) -> dict[UUID, dict]:
    sales = sale_snapshots(document, sale_lines, book, reconsider_unplanned)
    by_id = {line.id: line for line in sale_lines}
    grouped = defaultdict(list)
    for item, line in rows:
        grouped[item.id].append((item, line))
    events = []
    ordered = all(item_rows[0][0].status != DocumentStatus.CANCELLED or item_rows[0][0].cancel_order is not None
                  for item_rows in grouped.values())
    for item_rows in grouped.values():
        item = item_rows[0][0]
        if ordered:
            events.append((Decimal(item.number), item.number, 0, item_rows, False))
            if item.status == DocumentStatus.CANCELLED:
                events.append((item.cancel_order, item.number, 1, item_rows, True))
        else:
            created = item.created_at or datetime.min.replace(tzinfo=UTC)
            events.append((created, item.number, 0, item_rows, False))
            if item.cancelled_at is not None:
                events.append((item.cancelled_at, item.number, 1, item_rows, True))
    events.sort(key=lambda event: (event[0], event[1], event[2]))
    active = defaultdict(Decimal)
    result = {}
    for _, _, _, item_rows, cancelling in events:
        for item, line in sorted(item_rows, key=lambda row: row[1].position):
            if cancelling:
                active[line.source_line_id] -= line.quantity
                continue
            stored = stored_snapshot(line)
            source = sales[line.source_line_id]
            reconsider = reconsider_unplanned and stored is not None and not stored["has_plan"] and source["has_plan"]
            if stored is not None and not reconsider:
                result[line.id] = stored
            else:
                source_line = by_id[line.source_line_id]
                before = active[line.source_line_id]
                after = before + line.quantity
                previous = _return_slice(source, source_line.quantity, before)
                current = _return_slice(source, source_line.quantity, after)
                result[line.id] = {"has_plan": source["has_plan"], "margin_pct": source["margin_pct"], "pct": source["pct"],
                                   **{key: current[key] - previous[key] for key in ("net", "profit", "commission")}}
                if reconsider:  # NC ya registrada: su neto y utilidad cuadran con su subtotal oficial; solo cambian tasa y comisión
                    result[line.id].update(net=stored["net"], profit=stored["profit"])
            active[line.source_line_id] += line.quantity
    for item_rows in grouped.values():
        item = item_rows[0][0]
        reconcile_return_amounts([(line, result[line.id]) for _, line in item_rows], item.subtotal)
    return result


async def freeze_invoice(db: AsyncSession, document: SalesDocument, book: RuleBook | None = None,
                         reconsider_unplanned: bool = False):
    """Fija lo que falta sin sobrescribir importes ya calculados; la llamada va dentro del bloqueo de empresa."""
    book = book or await load_rule_book(db, document.tenant_id)
    sale_lines = await lines_of(db, document.id)
    sales = sale_snapshots(document, sale_lines, book, reconsider_unplanned)
    for line in sale_lines:
        stored = stored_snapshot(line)
        if stored is None or (reconsider_unplanned and not stored["has_plan"] and sales[line.id]["has_plan"]):
            assign_snapshot(line, sales[line.id])
    rows = list(await db.execute(select(Return, ReturnLine).join(ReturnLine, ReturnLine.return_id == Return.id)
                                 .where(Return.invoice_id == document.id).order_by(Return.number, ReturnLine.position)))
    returned = return_snapshots(document, sale_lines, rows, book, reconsider_unplanned)
    for _, line in rows:
        stored = stored_snapshot(line)
        if stored is None or (reconsider_unplanned and not stored["has_plan"] and returned[line.id]["has_plan"]):
            assign_snapshot(line, returned[line.id])


async def freeze_seller(db: AsyncSession, tenant_id: UUID, salesperson: str):
    """Al crear una vigencia también fija las ventas históricas que acaba de alcanzar."""
    book = await load_rule_book(db, tenant_id)
    key = seller_key(salesperson)
    documents = await db.scalars(select(SalesDocument).where(
        SalesDocument.tenant_id == tenant_id, SalesDocument.kind == DocumentKind.INVOICE,
        SalesDocument.status.in_([DocumentStatus.CONFIRMED, DocumentStatus.CANCELLED]), SalesDocument.confirmed_at.is_not(None),
        SalesDocument.salesperson.is_not(None)))
    for document in documents:
        if seller_key(document.salesperson) == key:
            await freeze_invoice(db, document, book, reconsider_unplanned=True)


async def plan_in_use(db: AsyncSession, plan: CommissionPlan) -> bool:
    direct = await db.scalar(select(func.count()).select_from(SalesDocumentLine).where(
        SalesDocumentLine.commission_plan_id == plan.id))
    if direct:
        return True
    # Instantáneas anteriores al vínculo explícito: se protegen conservadoramente por vendedor y fecha.
    documents = list(await db.scalars(select(SalesDocument).where(
        SalesDocument.tenant_id == plan.tenant_id, SalesDocument.kind == DocumentKind.INVOICE,
        SalesDocument.confirmed_at.is_not(None), SalesDocument.doc_date >= plan.valid_from,
        SalesDocument.salesperson.is_not(None))))
    ids = [document.id for document in documents if seller_key(document.salesperson) == plan.salesperson_key]
    if not ids:
        return False
    return bool(await db.scalar(select(func.count()).select_from(SalesDocumentLine).where(
        SalesDocumentLine.document_id.in_(ids), SalesDocumentLine.commission_has_plan.is_(True),
        SalesDocumentLine.commission_plan_id.is_(None))))


def _entry(day: date, kind: str, number: str, source_number: str | None, document: SalesDocument, line,
           sku: str, quantity: Decimal, snapshot: dict, sign: int = 1) -> dict:
    return {"date": day, "kind": kind, "number": number, "source_number": source_number,
            "document_id": document.id, "salesperson": clean_seller(document.salesperson),
            "product_id": line.product_id, "sku": sku, "product": line.description, "quantity": sign * quantity,
            "net": sign * snapshot["net"], "profit": sign * snapshot["profit"], "margin_pct": snapshot["margin_pct"],
            "commission_pct": snapshot["pct"], "commission": sign * snapshot["commission"], "has_plan": snapshot["has_plan"]}


def return_joins(tenant_id: UUID):
    return (Return.tenant_id == tenant_id, SalesDocument.tenant_id == tenant_id, Product.tenant_id == tenant_id,
            SalesDocumentLine.document_id == SalesDocument.id, ReturnLine.product_id == SalesDocumentLine.product_id)


async def calculate(db: AsyncSession, tenant_id: UUID, start: date, end: date, salesperson: str | None = None) -> dict:
    book = await load_rule_book(db, tenant_id)
    selected_key = seller_key(salesperson) if salesperson else None
    entries = []
    sale_query = (select(SalesDocument, SalesDocumentLine, Product.sku)
                  .join(SalesDocumentLine, SalesDocumentLine.document_id == SalesDocument.id)
                  .join(Product, Product.id == SalesDocumentLine.product_id)
                  .where(SalesDocument.tenant_id == tenant_id, Product.tenant_id == tenant_id,
                         SalesDocument.kind == DocumentKind.INVOICE,
                         SalesDocument.status.in_([DocumentStatus.CONFIRMED, DocumentStatus.CANCELLED]),
                         SalesDocument.confirmed_at.is_not(None),
                         or_(SalesDocument.doc_date.between(start, end), SalesDocument.cancellation_date.between(start, end)),
                         SalesDocument.opening_ref.is_(None), SalesDocument.salesperson.is_not(None),
                         func.btrim(SalesDocument.salesperson) != "")
                  .order_by(SalesDocument.id, SalesDocumentLine.position))
    sale_groups = {}
    for document, line, sku in await db.execute(sale_query):
        if selected_key and seller_key(document.salesperson) != selected_key:
            continue
        group = sale_groups.setdefault(document.id, {"document": document, "lines": [], "skus": {}})
        group["lines"].append(line)
        group["skus"][line.id] = sku
    for group in sale_groups.values():
        document, lines = group["document"], group["lines"]
        snapshots = sale_snapshots(document, lines, book)
        for line in lines:
            snapshot, sku = snapshots[line.id], group["skus"][line.id]
            if start <= document.doc_date <= end:
                entries.append(_entry(document.doc_date, "sale", label(document), None, document, line, sku,
                                      line.quantity, snapshot))
            if document.status == DocumentStatus.CANCELLED and document.cancellation_date and start <= document.cancellation_date <= end:
                entries.append(_entry(document.cancellation_date, "sale_cancellation", label(document), None, document, line, sku,
                                      line.quantity, snapshot, -1))

    base_return_query = (select(Return, ReturnLine, SalesDocument, SalesDocumentLine, Product.sku)
                         .join(ReturnLine, ReturnLine.return_id == Return.id)
                         .join(SalesDocument, SalesDocument.id == Return.invoice_id)
                         .join(SalesDocumentLine, SalesDocumentLine.id == ReturnLine.source_line_id)
                         .join(Product, Product.id == ReturnLine.product_id))
    period_query = base_return_query.where(*return_joins(tenant_id),
        Return.status.in_([DocumentStatus.CONFIRMED, DocumentStatus.CANCELLED]),
        or_(Return.doc_date.between(start, end), Return.cancellation_date.between(start, end)),
        SalesDocument.salesperson.is_not(None), func.btrim(SalesDocument.salesperson) != "")
    period_returns = [row for row in await db.execute(period_query)
                      if not selected_key or seller_key(row[2].salesperson) == selected_key]
    invoice_ids = {item.invoice_id for item, _, _, _, _ in period_returns}
    all_returns = []
    if invoice_ids:
        all_returns = list(await db.execute(base_return_query.where(*return_joins(tenant_id),
            Return.invoice_id.in_(invoice_ids)).order_by(Return.number, ReturnLine.position)))
        invoice_lines = list(await db.scalars(select(SalesDocumentLine).where(SalesDocumentLine.document_id.in_(invoice_ids))
                                             .order_by(SalesDocumentLine.document_id, SalesDocumentLine.position)))
        documents = {row[2].id: row[2] for row in all_returns}
        lines_by_invoice = defaultdict(list)
        for line in invoice_lines:
            lines_by_invoice[line.document_id].append(line)
        rows_by_invoice = defaultdict(list)
        for row in all_returns:
            rows_by_invoice[row[0].invoice_id].append((row[0], row[1]))
        snapshots = {}
        for invoice_id in invoice_ids:
            document = documents[invoice_id]
            snapshots.update(return_snapshots(document, lines_by_invoice[invoice_id], rows_by_invoice[invoice_id], book))
        for item, line, document, source_line, sku in all_returns:
            snapshot = snapshots[line.id]
            if start <= item.doc_date <= end:
                entries.append(_entry(item.doc_date, "return", return_label(item), label(document), document, source_line, sku,
                                      line.quantity, snapshot, -1))
            if item.status == DocumentStatus.CANCELLED and item.cancellation_date and start <= item.cancellation_date <= end:
                entries.append(_entry(item.cancellation_date, "return_cancellation", return_label(item), label(document),
                                      document, source_line, sku, line.quantity, snapshot))

    groups = {}
    for entry in entries:
        key = seller_key(entry["salesperson"])
        group = groups.setdefault(key, {"salesperson": book.names.get(key, entry["salesperson"]), "net": ZERO,
                                        "profit": ZERO, "commission": ZERO, "lines": 0, "documents": set(), "has_plan": False})
        group["net"] += entry["net"]
        group["profit"] += entry["profit"]
        group["commission"] += entry["commission"]
        group["lines"] += 1
        group["has_plan"] = group["has_plan"] or entry["has_plan"]
        if entry["kind"] == "sale":
            group["documents"].add(entry["document_id"])
    sellers = [{**row, "documents": len(row["documents"])} for row in groups.values()]
    sellers.sort(key=lambda row: row["salesperson"].casefold())
    entries.sort(key=lambda row: (row["date"], row["number"], row["sku"]), reverse=True)
    return {"start": start, "end": end, "salesperson": salesperson, "sellers": sellers, "entries": entries,
            "totals": {"net": sum((row["net"] for row in sellers), ZERO),
                       "profit": sum((row["profit"] for row in sellers), ZERO),
                       "commission": sum((row["commission"] for row in sellers), ZERO),
                       "sellers": len(sellers)}}


if __name__ == "__main__":
    from types import SimpleNamespace as Line

    line = Line(id=UUID(int=1), quantity=Decimal(2), unit_price=Decimal(100), unit_cost=Decimal(70), discount_pct=ZERO)
    assert line_amounts(line, line.quantity)["margin_pct"] == 30
    assert line_amounts(line, line.quantity, Decimal(5))["commission"] == Decimal("10.00")
    exact = Line(quantity=Decimal(1), unit_price=Decimal("10.005"), unit_cost=Decimal("8.004"), discount_pct=ZERO)
    assert raw_amounts(exact, exact.quantity)["margin_pct"] == 20
    cents = [Line(id=UUID(int=2), quantity=Decimal(1), unit_price=Decimal("0.335"), unit_cost=ZERO, discount_pct=ZERO),
             Line(id=UUID(int=3), quantity=Decimal(1), unit_price=Decimal("0.335"), unit_cost=ZERO, discount_pct=ZERO)]
    allocated = document_amounts(cents)
    assert sum((item["net"] for item in allocated), ZERO) == Decimal("0.67")
    free = Line(quantity=Decimal(1), unit_price=ZERO, unit_cost=Decimal(2), discount_pct=ZERO)
    assert line_amounts(free, free.quantity, Decimal(5))["commission"] == 0
    plan = Line(id=UUID(int=4), valid_from=date(2026, 1, 1), salesperson_key="ana", salesperson="Ana")
    rules = [Line(plan_id=plan.id, min_margin_pct=Decimal(0), commission_pct=Decimal(2)),
             Line(plan_id=plan.id, min_margin_pct=Decimal(20), commission_pct=Decimal(5))]
    book = RuleBook([plan], rules)
    assert book.find("Ana", date(2026, 1, 1), Decimal("20")) == (Decimal(5), plan.id)
    assert book.find("Ana", date(2026, 1, 1), Decimal("19.999")) == (Decimal(2), plan.id)
    assert book.find("Ana", date(2025, 12, 31), Decimal(30)) == (ZERO, None)

    def commission_line(identifier, price, cost=ZERO):
        return Line(id=UUID(int=identifier), quantity=Decimal(1), unit_price=Decimal(price), unit_cost=Decimal(cost),
                    discount_pct=ZERO, commission_has_plan=None, commission_plan_id=None, commission_margin_pct=None,
                    commission_pct=None, commission_net=None, commission_profit=None, commission_amount=None)

    full_plan = Line(id=UUID(int=5), valid_from=date(2026, 1, 1), salesperson_key="orden", salesperson="Orden")
    full_rule = Line(plan_id=full_plan.id, min_margin_pct=Decimal(100), commission_pct=Decimal(100))
    zero_rule = Line(plan_id=full_plan.id, min_margin_pct=ZERO, commission_pct=ZERO)
    order_book = RuleBook([full_plan], [full_rule, zero_rule])
    sale = Line(salesperson="Orden", doc_date=date(2026, 1, 2))
    high, zero = commission_line(20, "0.005"), commission_line(21, "0.005", "0.005")
    forward = sale_snapshots(sale, [high, zero], order_book)
    backward = sale_snapshots(sale, [zero, high], order_book)
    assert sum((item["commission"] for item in forward.values()), ZERO) == Decimal("0.01")
    assert sum((item["commission"] for item in backward.values()), ZERO) == Decimal("0.01")

    source = commission_line(30, "0.15", "0.075")
    source.quantity = Decimal(3)
    assign_snapshot(source, {"has_plan": True, "plan_id": plan.id, "margin_pct": Decimal(50), "pct": Decimal(10),
                             "net": Decimal("0.45"), "profit": Decimal("0.23"), "commission": Decimal("0.05")})
    first = Line(id=UUID(int=40), number=1, created_at=datetime(2026, 1, 1, tzinfo=UTC),
                 cancelled_at=datetime(2026, 1, 2, tzinfo=UTC), cancel_order=Decimal("1.5"),
                 status=DocumentStatus.CANCELLED, subtotal=Decimal("0.15"))
    replacement = Line(id=UUID(int=41), number=2, created_at=datetime(2026, 1, 1, tzinfo=UTC),
                       cancelled_at=None, cancel_order=None, status=DocumentStatus.CONFIRMED, subtotal=Decimal("0.15"))
    first_line = commission_line(50, "0.15", "0.075")
    replacement_line = commission_line(51, "0.15", "0.075")
    for returned_line in (first_line, replacement_line):
        returned_line.source_line_id, returned_line.position = source.id, 1
    rebuilt = return_snapshots(sale, [source], [(first, first_line), (replacement, replacement_line)], RuleBook([], []))
    assert rebuilt[first_line.id]["commission"] == Decimal("0.02")
    assert rebuilt[replacement_line.id]["commission"] == Decimal("0.02")
    print("ok")
