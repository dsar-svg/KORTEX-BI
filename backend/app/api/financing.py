from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, StringConstraints, ValidationError, field_validator
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.access import business_today, current_user, require_module, require_superadmin
from app.core.db import get_db
from app.models import (ExchangeRate, FinancedInstallment, FinancedInstallmentPart, FinancingDeposit,
                        FinancedSale, FinancedSaleLine, FinancingProvider, Product, Role,
                        SalesDocument, SalesDocumentLine, Tenant, User)
from app.services.document_excel import CONTROL_CHARS, MAX_CELL_CHARS, MAX_EXPORT_BYTES, MAX_EXPORT_ROWS, build as build_excel
from app.services.deposits import expected_commissions
from app.models.history import HistoryEntry
from app.services.documents import IGTF_PCT, DocumentError, label, lock_tenant, money, totals
from app.services.exchange_rates import RateBook, refresh_rates, save
from app.services.financing import Installment, create_financed_sale, margin
from app.services.treasury import USD_METHODS, require_account

router = APIRouter(prefix="/financiamiento", tags=["ventas financiadas"])
Percent = Field(ge=0, le=100)


class LevelIn(BaseModel):
    """Nivel del cliente en la app de la financiadora: su inicial mínima y las cuotas que puede elegir."""
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    down_payment_pct: Decimal = Percent
    installments: list[int] = Field(min_length=1, max_length=100)  # se ordenan y depuran: quedan a lo sumo las 24 posibles

    @field_validator("installments")
    @classmethod
    def valid_counts(cls, value: list[int]) -> list[int]:
        if any(count < 1 or count > 24 for count in value):
            raise ValueError("Las cuotas de un nivel van de 1 a 24.")
        return sorted(set(value))


class ProviderIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    commission_pct: Decimal = Percent
    down_payment_pct: Decimal = Percent
    installments: int = Field(ge=1, le=24)
    interval_days: int = Field(ge=1, le=90)
    levels: list[LevelIn] = Field(default_factory=list, max_length=20)

    @field_validator("levels")
    @classmethod
    def unique_names(cls, value: list[LevelIn]) -> list[LevelIn]:
        names = [level.name.strip().casefold() for level in value]
        if len(names) != len(set(names)):
            raise ValueError("Hay dos niveles con el mismo nombre.")
        return value


class LineIn(BaseModel):
    sku: str | None = Field(default=None, max_length=80)
    product_name: str = Field(min_length=1, max_length=200)
    quantity: Decimal = Field(gt=0)
    unit_price: Decimal = Field(ge=0)
    unit_cost: Decimal = Field(ge=0)


class SaleIn(BaseModel):
    provider_id: UUID
    customer_name: str = Field(min_length=1, max_length=200)
    reference: str | None = Field(default=None, max_length=80)
    sale_date: date
    lines: list[LineIn] = Field(min_length=1, max_length=200)
    down_payment_pct: Decimal | None = Field(default=None, ge=0, le=100)
    down_payment: Decimal | None = Field(default=None, ge=0)  # inicial en USD que aprobó la financiadora; manda sobre el %
    installments: int | None = Field(default=None, ge=1, le=24)
    interval_days: int | None = Field(default=None, ge=1, le=90)
    level: str | None = Field(default=None, max_length=60)
    provider_ref: str | None = Field(default=None, max_length=80)


class PaymentIn(BaseModel):
    paid_date: date | None
    paid_bs: Decimal | None = Field(default=None, gt=0)  # vacío: cuota en USD por la tasa BCV del día de cobro
    payment_method: str | None = Field(default=None, max_length=40)
    bank: str | None = Field(default=None, max_length=80)
    reference: str | None = Field(default=None, max_length=80)


class RateIn(BaseModel):
    source: Literal["bcv", "binance"]
    rate_date: date
    rate: Decimal = Field(gt=0)


async def access(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)) -> tuple[User, Tenant, AsyncSession]:
    tenant = await require_module("finanzas", user, db)
    if not tenant.permits_financing:
        raise HTTPException(403, "Ventas financiadas requiere un plan o complemento habilitado.")
    if user.role == Role.SALES_REP or not user.can_view_margins:
        raise HTTPException(403, "Ventas financiadas muestra costos y márgenes: requiere permiso para ver márgenes.")
    return user, tenant, db


async def analysis_access(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)) -> tuple[User, Tenant, AsyncSession]:
    user, tenant, db = await access(user, db)
    if tenant.plan_tier == "pulso":
        raise HTTPException(403, "El análisis de ventas financiadas está disponible desde Brújula.")
    return user, tenant, db


def provider_data(item: FinancingProvider):
    return {**{key: getattr(item, key) for key in ("id", "name", "commission_pct", "down_payment_pct", "installments", "interval_days")},
            "levels": item.levels or []}


@router.get("/proveedores")
async def providers(context=Depends(access)):
    _, tenant, db = context
    return [provider_data(item) for item in await db.scalars(
        select(FinancingProvider).where(FinancingProvider.tenant_id == tenant.id).order_by(FinancingProvider.name))]


@router.post("/proveedores")
async def create_provider(payload: ProviderIn, context=Depends(access)):
    return await store_provider(FinancingProvider(), payload, context)


@router.put("/proveedores/{provider_id}")
async def update_provider(provider_id: UUID, payload: ProviderIn, context=Depends(access)):
    _, tenant, db = context
    item = await db.get(FinancingProvider, provider_id)
    if item is None or item.tenant_id != tenant.id:
        raise HTTPException(404, "Financiadora no encontrada.")
    return await store_provider(item, payload, context)


async def store_provider(item: FinancingProvider, payload: ProviderIn, context):
    _, tenant, db = context
    item.tenant_id = tenant.id
    for key, value in payload.model_dump(exclude={"levels"}).items():
        setattr(item, key, value.strip() if isinstance(value, str) else value)
    item.levels = [{"name": level.name.strip(), "down_payment_pct": float(level.down_payment_pct), "installments": level.installments}
                   for level in payload.levels]
    db.add(item)
    try:
        await db.commit()
    except IntegrityError:
        raise HTTPException(409, "Ya existe una financiadora con ese nombre.") from None
    return provider_data(item)


def tax_shares(lines) -> dict[str, Decimal]:
    """Parte del precio con IVA que es impuesto, por descripción: la copian igual la nota y la venta financiada."""
    amounts = defaultdict(lambda: [Decimal(0), Decimal(0)])
    for line in lines:
        net = line.quantity * line.unit_price * (1 - line.discount_pct / 100)
        amounts[line.description][0] += net * line.tax_rate / 100
        amounts[line.description][1] += net * (1 + line.tax_rate / 100)
    return {name: tax / gross for name, (tax, gross) in amounts.items() if gross}


async def load_sales(db: AsyncSession, tenant: Tenant, *criteria):
    sales = list(await db.scalars(select(FinancedSale).where(FinancedSale.tenant_id == tenant.id, *criteria)
                                  .order_by(FinancedSale.sale_date.desc(), FinancedSale.created_at.desc())))
    ids = [sale.id for sale in sales]
    lines, installments = defaultdict(list), defaultdict(list)
    if ids:
        for line in await db.scalars(select(FinancedSaleLine).where(FinancedSaleLine.sale_id.in_(ids))):
            lines[line.sale_id].append(line)
        for item in await db.scalars(select(FinancedInstallment).where(FinancedInstallment.sale_id.in_(ids))):
            installments[item.sale_id].append(item)
    names = {item.id: item.name for item in await db.scalars(
        select(FinancingProvider).where(FinancingProvider.tenant_id == tenant.id))}
    deposits = {}
    parts = defaultdict(list)
    deposit_ids = {i.deposit_id for group in installments.values() for i in group if i.deposit_id}
    if deposit_ids:
        deposits = {d.id: d for d in await db.scalars(select(FinancingDeposit).where(
            FinancingDeposit.tenant_id == tenant.id, FinancingDeposit.id.in_(deposit_ids)))}
    initials = [i.id for group in installments.values() for i in group if i.number == 0 and i.paid_date]
    if initials:
        for part in await db.scalars(select(FinancedInstallmentPart).where(FinancedInstallmentPart.installment_id.in_(initials))):
            parts[part.installment_id].append(part)
    # El IGTF de la venta rápida se cobra con la inicial, pero es impuesto: no es principal cobrado.
    igtf = {}
    if ids:
        for document in await db.scalars(select(SalesDocument).where(
                SalesDocument.tenant_id == tenant.id, SalesDocument.financed_sale_id.in_(ids),
                SalesDocument.igtf_applies.is_(True), SalesDocument.igtf_base.is_not(None))):
            igtf[document.financed_sale_id] = money(document.igtf_base * IGTF_PCT / 100)
    parts["igtf"] = igtf
    # El precio financiado lleva el IVA de la nota de origen: se separa para no contarlo como margen.
    documents = {item.id: item for item in await db.scalars(select(SalesDocument).where(
        SalesDocument.tenant_id == tenant.id, SalesDocument.financed_sale_id.in_(ids)))} if ids else {}
    sold = defaultdict(list)
    if documents:
        for line in await db.scalars(select(SalesDocumentLine).where(SalesDocumentLine.document_id.in_(documents))):
            sold[documents[line.document_id].financed_sale_id].append(line)
    parts["tax"] = {sale_id: totals(group, False, Decimal(1))["tax"] for sale_id, group in sold.items()}
    parts["tax_share"] = {sale_id: tax_shares(group) for sale_id, group in sold.items()}
    return sales, lines, installments, names, deposits, parts


def evaluate(sale: FinancedSale, lines, installments, book: RateBook, deposits, parts):
    # El principal es la suma del calendario (sale del total redondeado de la nota); sin cuotas, la suma de las líneas.
    price = sum((item.amount_usd for item in installments), Decimal(0)) or sum((line.quantity * line.unit_price for line in lines), Decimal(0))
    cost = sum((line.quantity * line.unit_cost for line in lines), Decimal(0))
    # Antes de 0029 los cobros en divisas se guardaban como VES: la forma de pago dice la moneda real.
    plan = []
    for item in installments:
        deposit = deposits.get(item.deposit_id)
        currency = "USD" if item.payment_method in USD_METHODS else item.currency
        paid_usd = item.paid_amount if item.currency == "USD" else None
        mixed_bs = None
        if item.id in parts:
            amounts = {"USD": Decimal(0), "VES": Decimal(0)}
            amounts[currency] += item.paid_amount
            for part in parts[item.id]:
                amounts[part.currency] += part.amount
            paid_usd, mixed_bs = amounts["USD"], amounts["VES"]
        if item.number == 0 and paid_usd is not None and item.paid_date is not None:
            paid_usd -= parts.get("igtf", {}).get(sale.id, Decimal(0))
        plan.append(Installment(item.number, item.due_date, item.amount_usd, item.amount_bs, item.paid_date,
                                item.paid_bs, paid_usd=paid_usd, currency=currency, mixed_bs=mixed_bs,
                                withheld_bs=item.historical_withheld_bs if item.historical_rate else item.withheld_bs,
                                deposit_rate=deposit.bcv_rate if deposit else item.historical_rate))
    result = margin(price, cost, sale.commission_pct, sale.base_rate, sale.sale_date, plan,
                    lambda day: book.get("bcv", day), lambda day: book.get("binance", day), business_today(), commission_base=sale.commission_base_usd,
                    tax=parts.get("tax", {}).get(sale.id, Decimal(0)))
    stored = {item.number: item for item in installments}
    for row in result["installments"]:
        item = stored[row["number"]]
        deposit = deposits.get(item.deposit_id)
        row.update(deposit_number=deposit.number if deposit else None, withheld_bs=item.historical_withheld_bs if item.historical_rate else item.withheld_bs)
        row.update(id=item.id, historical=item.historical_rate is not None, payment_method=item.payment_method, bank=item.bank, reference=item.reference, currency=item.currency)
    return result


def sale_data(sale: FinancedSale, provider: str, summary: dict):
    return {"id": sale.id, "reference": sale.reference, "customer_name": sale.customer_name, "sale_date": sale.sale_date,
            "provider": provider, "base_rate": sale.base_rate, "commission_pct": sale.commission_pct,
            "level": sale.level, "provider_ref": sale.provider_ref, **summary}


@router.get("/ventas")
async def sales(start: date | None = None, end: date | None = None, context=Depends(analysis_access)):
    _, tenant, db = context
    end = end or business_today()
    start = start or end - timedelta(days=90)
    rows, lines, installments, names, deposits, parts = await load_sales(db, tenant, FinancedSale.sale_date.between(start, end))
    book = await RateBook.load(db)
    listing, by_month, by_provider, by_product = [], defaultdict(lambda: defaultdict(Decimal)), defaultdict(lambda: defaultdict(Decimal)), {}
    for sale in rows:
        result = evaluate(sale, lines[sale.id], installments[sale.id], book, deposits, parts)
        summary = result["summary"]
        listing.append(sale_data(sale, names.get(sale.provider_id, "—"), summary))
        for key, group in ((sale.sale_date.strftime("%Y-%m"), by_month), (names.get(sale.provider_id, "—"), by_provider)):
            group[key]["sales"] += summary["price"]
            group[key]["expected_margin"] += summary["expected_margin"]
            group[key]["exchange_loss"] += summary["exchange_loss_binance"]
        for line in lines[sale.id]:
            share = line.quantity * line.unit_price / summary["price"] if summary["price"] else Decimal(0)
            item = by_product.setdefault(line.sku or line.product_name, {
                "sku": line.sku, "product": line.product_name, "units": Decimal(0), "sales": Decimal(0),
                "expected_margin": Decimal(0), "exchange_loss": Decimal(0)})
            item["units"] += line.quantity
            item["sales"] += line.quantity * line.unit_price
            net_price = line.unit_price * (1 - parts["tax_share"].get(sale.id, {}).get(line.product_name, Decimal(0)))
            item["expected_margin"] += line.quantity * (net_price - line.unit_cost) - summary["commission"] * share
            item["exchange_loss"] += summary["exchange_loss_binance"] * share
    totals = {key: sum((row[key] for row in listing), Decimal(0)) for key in ("price", "expected_margin", "exchange_loss_binance", "pending_usd",
              "commission", "commission_withheld", "surplus_bs")}
    flat = lambda groups, label: [{label: key, **values} for key, values in sorted(groups.items())]  # noqa: E731
    return {"start": start, "end": end, "sales": listing, "totals": totals,
            "by_month": flat(by_month, "period"), "by_provider": flat(by_provider, "provider"),
            "by_product": sorted(by_product.values(), key=lambda row: row["exchange_loss"], reverse=True)[:50],
            "rates": {source: book.get(source, business_today()) for source in ("bcv", "binance")}}


@router.get("/ventas/{sale_id}")
async def sale_detail(sale_id: UUID, context=Depends(analysis_access)):
    _, tenant, db = context
    rows, lines, installments, names, deposits, parts = await load_sales(db, tenant, FinancedSale.id == sale_id)
    if not rows:
        raise HTTPException(404, "Venta no encontrada.")
    sale = rows[0]
    origin = await db.scalar(select(HistoryEntry).where(
        HistoryEntry.tenant_id == tenant.id, HistoryEntry.financed_id == sale.id))
    book = await RateBook.load(db)
    today = business_today()
    result = evaluate(sale, lines[sale.id], installments[sale.id], book, deposits, parts)
    source_doc = await db.scalar(select(SalesDocument).where(
        SalesDocument.tenant_id == tenant.id, SalesDocument.financed_sale_id == sale.id).limit(1))
    rate_source = "imported" if origin else (source_doc.rate_source if source_doc else "unknown")

    historical_deposits = {}
    if origin:
        historical_deposits = {int(q["Numero"]): q["Deposito"] for q in origin.data["quotas"]}

    igtf_usd = parts.get("igtf", {}).get(sale.id, Decimal(0))
    stored_by_id = {item.id: item for item in installments[sale.id]}
    installment_rows = []
    gross_bs_total, net_bs_received = Decimal(0), Decimal(0)
    for row in result["installments"]:
        item = stored_by_id[row["id"]]
        if historical_deposits:
            row["historical_deposit"] = historical_deposits.get(row["number"])
        payments = []
        if item.paid_date is not None:
            stored_currency = item.currency or "VES"
            currency = "USD" if item.payment_method in USD_METHODS else stored_currency
            bcv_rate = row.get("bcv_rate")
            if item.deposit_id is not None:
                # Cuota liquidada en depósito: el bruto asignado se cuenta una sola vez, nunca como pago directo.
                gross = item.paid_bs or Decimal(0)
                withheld = item.withheld_bs or Decimal(0)
                gross_bs_total += gross
                net_bs_received += gross - withheld
                payments.append({"currency": "VES", "amount": gross, "amount_usd": row.get("usd_bcv"),
                                 "method": item.payment_method, "bank": item.bank, "reference": item.reference,
                                 "reconstructed": item.paid_bs is None})
            elif item.historical_rate is not None:
                # En la migración, paid_bs de un cobro en USD es solo su equivalente: no hubo efectivo en Bs.
                amount = item.paid_amount if currency == "USD" else (item.paid_bs or Decimal(0))
                payments.append({"currency": currency, "amount": amount,
                                 "amount_usd": amount if currency == "USD" else (amount / bcv_rate if bcv_rate else None),
                                 "method": item.payment_method, "bank": item.bank, "reference": item.reference,
                                 "reconstructed": item.paid_amount is None})
                if currency == "VES":
                    withheld = item.historical_withheld_bs or Decimal(0)
                    gross_bs_total += amount
                    net_bs_received += amount - withheld
            else:
                # En cobros mixtos paid_amount es solo la primera parte (paid_bs es toda la inicial en Bs).
                # Antes de 0029 un cobro en divisas guardaba currency='VES' y paid_amount en Bs: se reconstruye desde usd_bcv.
                legacy_equivalent = stored_currency != currency
                if currency == "USD":
                    amount = row.get("usd_bcv") if legacy_equivalent else item.paid_amount
                    amount_usd = row.get("usd_bcv")
                else:
                    amount = item.paid_amount if not legacy_equivalent and item.paid_amount is not None else (item.paid_bs or Decimal(0))
                    amount_usd = amount / bcv_rate if bcv_rate else None
                    gross_bs_total += amount
                    net_bs_received += amount
                payments.append({"currency": currency, "amount": amount, "amount_usd": amount_usd,
                                 "method": item.payment_method, "bank": item.bank, "reference": item.reference,
                                 "reconstructed": legacy_equivalent or item.paid_amount is None})
            for part in parts.get(item.id, []):
                payments.append({"currency": part.currency, "amount": part.amount, "amount_usd": part.amount_usd,
                                 "method": part.payment_method, "bank": part.bank, "reference": part.reference, "reconstructed": False})
                if part.currency == "VES":
                    gross_bs_total += part.amount
                    net_bs_received += part.amount
        row["payments"] = payments
        installment_rows.append(row)

    sale_lines = lines[sale.id]
    products = [{key: getattr(line, key) for key in ("sku", "product_name", "quantity", "unit_price", "unit_cost")}
                for line in sale_lines]
    if origin:
        historical = await db.scalar(select(HistoryEntry).where(
            HistoryEntry.tenant_id == tenant.id, HistoryEntry.source == origin.source,
            HistoryEntry.kind == "historicas", HistoryEntry.external_id == origin.external_id))
        recovered = []
        if historical and historical.data.get("lines"):
            skus = {entry["SKU"] for entry in historical.data["lines"] if entry.get("SKU")}
            catalog = {p.sku: p.name for p in await db.scalars(
                select(Product).where(Product.tenant_id == tenant.id, Product.sku.in_(skus)))} if skus else {}
            for entry in historical.data["lines"]:
                qty = Decimal(str(entry["Cantidad"]))
                rate = Decimal(str(entry["Tasa"])) if entry["Moneda"] == "VES" else Decimal(1)
                net_price = (Decimal(str(entry["Precio"])) * qty - Decimal(str(entry["Descuento"]))
                             + Decimal(str(entry["Impuesto"]))) / qty / rate
                recovered.append({"sku": entry.get("SKU"), "product_name": catalog.get(entry.get("SKU")) or entry.get("SKU") or "Producto",
                                  "quantity": qty, "unit_price": net_price, "amount_usd": money(net_price * qty),
                                  "unit_cost": (Decimal(str(entry["Costo"])) / rate).quantize(Decimal("0.0001"))})
        if recovered and abs(sum(p["quantity"] * p["unit_price"] for p in recovered) - result["summary"]["price"]) <= Decimal("0.05"):
            products = recovered
        elif len(products) == 1 and (products[0]["product_name"] or "").startswith("Apertura"):
            products[0]["product_name"] = f"Saldo de apertura financiado · {sale.reference or sale.customer_name}"
            products[0]["is_opening_balance"] = True

    summary = result["summary"]
    return {**sale_data(sale, names.get(sale.provider_id, "—"), summary), "installments": installment_rows,
            "history_batch": origin.batch_id if origin else None, "lines": products, "products": products,
            "bcv_today": book.get("bcv", today), "as_of": today, "rate_source": rate_source,
            "commission_pct": sale.commission_pct, "collected_usd_bcv": summary["collected_usd_bcv"],
            "shortfall_usd": summary["shortfall_usd"], "binance_complete": summary["binance_complete"],
            "igtf_usd": igtf_usd, "gross_bs_total": gross_bs_total, "net_bs_received": net_bs_received}


class StatementColumn(BaseModel):
    label: str = Field(max_length=80)
    align: Literal["left", "right"] | None = None
    width: float | None = None


class StatementBlock(BaseModel):
    label: str = Field(max_length=80)
    lines: list[Annotated[str, StringConstraints(max_length=200)]] = Field(max_length=6)


class StatementTotal(BaseModel):
    label: str = Field(max_length=80)
    value: str = Field(max_length=80)
    strong: bool = False


class StatementPrintable(BaseModel):
    title: str = Field(max_length=80)
    number: str | None = Field(default=None, max_length=40)
    badge: str | None = Field(default=None, max_length=80)
    date: str | None = Field(default=None, max_length=120)
    company: str = Field(max_length=240)
    blocks: list[StatementBlock] = Field(default=[], max_length=6)
    columns: list[StatementColumn] = Field(min_length=1, max_length=12)
    rows: list[list[str]] = Field(max_length=MAX_EXPORT_ROWS)
    totals: list[StatementTotal] = Field(default=[], max_length=12)
    notes: str | None = Field(default=None, max_length=MAX_CELL_CHARS)
    footer: str | None = Field(default=None, max_length=200)
    filename: str | None = Field(default=None, max_length=80)


@router.post("/exportar")
async def export_statement(request: Request, context=Depends(analysis_access)):
    import json
    import re

    content_length = request.headers.get("content-length")
    if content_length and int(content_length) > MAX_EXPORT_BYTES:
        raise HTTPException(413, "El documento supera 1 MB.")
    size, chunks = 0, []
    async for chunk in request.stream():
        size += len(chunk)
        if size > MAX_EXPORT_BYTES:
            raise HTTPException(413, "El documento supera 1 MB.")
        chunks.append(chunk)
    try:
        body = StatementPrintable.model_validate(json.loads(b"".join(chunks)))
    except (ValueError, ValidationError):
        raise HTTPException(422, "Contenido de exportación inválido.") from None
    if any(len(row) != len(body.columns) for row in body.rows):
        raise HTTPException(422, "Cada fila debe tener la misma cantidad de celdas que columnas.")
    if any(len(cell) > MAX_CELL_CHARS for row in body.rows for cell in row):
        raise HTTPException(422, f"Cada celda puede tener hasta {MAX_CELL_CHARS} caracteres.")
    if any(len(" · ".join(block.lines)) > MAX_CELL_CHARS for block in body.blocks):
        raise HTTPException(422, f"Cada celda puede tener hasta {MAX_CELL_CHARS} caracteres.")
    texts = [body.title, body.number or "", body.badge or "", body.date or "", body.company, body.notes or "", body.footer or "",
             *(block.label for block in body.blocks), *(line for block in body.blocks for line in block.lines),
             *(col.label for col in body.columns), *(cell for row in body.rows for cell in row),
             *(total.label for total in body.totals), *(total.value for total in body.totals)]
    if any(CONTROL_CHARS.search(value) for value in texts):
        raise HTTPException(422, "El documento contiene caracteres de control no admitidos.")

    raw_name = re.sub(r"[^A-Za-z0-9_.-]+", "_", (body.filename or f"{body.title}_{body.number or ''}").strip("_"))[:80] or "estado-cuenta"
    return Response(build_excel(body.model_dump()), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{raw_name}.xlsx"'})


@router.post("/ventas")
async def create_sale(payload: SaleIn, context=Depends(access)):
    _, tenant, db = context
    provider = await db.get(FinancingProvider, payload.provider_id)
    if provider is None or provider.tenant_id != tenant.id:
        raise HTTPException(404, "Financiadora no encontrada.")
    base_rate = (await RateBook.load(db)).get("bcv", payload.sale_date)
    if base_rate is None:
        raise HTTPException(422, f"No hay tasa BCV para el {payload.sale_date:%d/%m/%Y}. Cárgala en Tasas de cambio.")
    try:
        sale = await create_financed_sale(
            db, tenant.id, provider, payload.customer_name.strip(), (payload.reference or "").strip() or None, payload.sale_date,
            [line.model_dump() for line in payload.lines], base_rate, payload.down_payment_pct, payload.installments, payload.interval_days,
            down=payload.down_payment, level=(payload.level or "").strip() or None, provider_ref=(payload.provider_ref or "").strip() or None)
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    await db.commit()
    return {"id": sale.id}


@router.delete("/ventas/{sale_id}", status_code=204)
async def delete_sale(sale_id: UUID, context=Depends(access)):
    _, tenant, db = context
    await lock_tenant(db, tenant.id)  # mismo bloqueo que los cobros de cuotas
    if await db.scalar(select(HistoryEntry.id).where(HistoryEntry.tenant_id == tenant.id, HistoryEntry.financed_id == sale_id)):
        raise HTTPException(409, "Revierte el lote desde Migración inicial.")
    active = await db.scalar(select(FinancingDeposit.number).join(
        FinancedInstallment, FinancedInstallment.deposit_id == FinancingDeposit.id).where(
        FinancingDeposit.tenant_id == tenant.id, FinancedInstallment.sale_id == sale_id))
    if active:
        raise HTTPException(409, f"Esta venta tiene cuotas en LIQ-{active:05d}. Anula ese depósito primero.")
    source = await db.scalar(select(SalesDocument).where(SalesDocument.financed_sale_id == sale_id, SalesDocument.tenant_id == tenant.id))
    if source is not None:  # la venta salió de una nota de entrega: se anula desde ahí para devolver inventario e inicial
        raise HTTPException(409, f"Esta venta viene de {label(source)}. Anula esa nota de entrega en Facturación.")
    paid = await db.scalar(select(func.count()).select_from(FinancedInstallment).join(FinancedSale, FinancedSale.id == FinancedInstallment.sale_id)
                           .where(FinancedSale.id == sale_id, FinancedSale.tenant_id == tenant.id, FinancedInstallment.paid_date.is_not(None)))
    if paid:  # los cobros ya cuentan en Tesorería: no se borran sin dejar rastro
        raise HTTPException(409, f"Esta venta tiene {paid} {'cuota cobrada' if paid == 1 else 'cuotas cobradas'}. Deshaz esos cobros antes de borrarla.")
    await db.execute(delete(FinancedSale).where(FinancedSale.id == sale_id, FinancedSale.tenant_id == tenant.id))
    await db.commit()


async def mark_paid(db: AsyncSession, item: FinancedInstallment, sale: FinancedSale, payload: PaymentIn, book: RateBook):
    if payload.paid_date < sale.sale_date or payload.paid_date > business_today():
        raise HTTPException(422, f"La fecha de cobro debe estar entre la venta ({sale.sale_date:%d/%m/%Y}) y hoy.")
    rate = book.get("bcv", payload.paid_date)
    if rate is None:
        raise HTTPException(422, f"No hay tasa BCV para el {payload.paid_date:%d/%m/%Y}.")
    usd = payload.payment_method in USD_METHODS
    # En divisas entra la cuota en USD (paid_bs queda solo como equivalente); en Bs, lo recibido o USD × BCV del día.
    item.paid_date = payload.paid_date
    item.paid_bs = money(item.amount_usd * rate) if usd else payload.paid_bs or money(item.amount_usd * rate)
    item.payment_method, item.bank, item.reference = payload.payment_method, payload.bank, payload.reference
    item.currency, item.paid_amount = ("USD", item.amount_usd) if usd else ("VES", item.paid_bs)
    try:
        account = await require_account(db, sale.tenant_id, item.currency, payload.payment_method, payload.bank)
    except DocumentError as error:
        raise HTTPException(422, str(error)) from None
    item.account_id = account and account.id


@router.patch("/cuotas/{installment_id}")
async def pay_installment(installment_id: UUID, payload: PaymentIn, context=Depends(access)):
    _, tenant, db = context
    await lock_tenant(db, tenant.id)  # antes de leer: la cuota pudo cobrarse o borrarse mientras tanto
    item = await db.get(FinancedInstallment, installment_id, populate_existing=True)
    sale = await db.get(FinancedSale, item.sale_id) if item else None
    if sale is None or sale.tenant_id != tenant.id:
        raise HTTPException(404, "Cuota no encontrada.")
    if item.historical_rate is not None:
        raise HTTPException(409, "El cobro pertenece a la apertura. Revierte el lote para corregirlo.")
    if item.deposit_id:
        deposit = await db.get(FinancingDeposit, item.deposit_id)
        raise HTTPException(409, f"Esta cuota está en LIQ-{deposit.number:05d}. Anula ese depósito para corregirla.")
    if payload.paid_date is not None and item.paid_date is not None:
        raise HTTPException(409, f"Esa cuota ya se cobró el {item.paid_date:%d/%m/%Y}. Deshaz ese cobro si hay que corregirlo.")
    if payload.paid_date is None:
        await db.execute(delete(FinancedInstallmentPart).where(FinancedInstallmentPart.installment_id == item.id))
        item.paid_date = item.paid_bs = item.payment_method = item.bank = item.reference = None
        item.currency = item.paid_amount = item.account_id = None
        if item.number == 0:  # el IGTF se cobró con la inicial: al deshacerla, la nota ya no lo lleva
            source = await db.scalar(select(SalesDocument).where(
                SalesDocument.financed_sale_id == sale.id, SalesDocument.tenant_id == tenant.id))
            if source is not None:
                source.igtf_applies, source.igtf_base = False, None
    else:
        await mark_paid(db, item, sale, payload, await RateBook.load(db))
    await db.commit()
    return {"id": item.id}


@router.get("/cuotas")
async def pending_installments(context=Depends(access)):
    """Todas las cuotas sin cobrar, de la más vencida a la más lejana."""
    _, tenant, db = context
    today = business_today()
    names = {item.id: item.name for item in await db.scalars(select(FinancingProvider).where(FinancingProvider.tenant_id == tenant.id))}
    rows = await db.execute(select(FinancedInstallment, FinancedSale).join(FinancedSale, FinancedSale.id == FinancedInstallment.sale_id)
                            .where(FinancedSale.tenant_id == tenant.id, FinancedInstallment.paid_date.is_(None))
                            .order_by(FinancedInstallment.due_date, FinancedSale.customer_name))
    rows = rows.all()
    expected = await expected_commissions(db, rows)
    return [{"id": item.id, "sale_id": sale.id, "number": item.number, "due_date": item.due_date, "amount_usd": item.amount_usd,
             "net_usd": item.amount_usd - expected[item.id],
             "customer_name": sale.customer_name, "reference": sale.reference, "provider_id": sale.provider_id, "provider": names.get(sale.provider_id, "—"),
             "sale_date": sale.sale_date, "days_overdue": max((today - item.due_date).days, 0)} for item, sale in rows]


@router.get("/tasas")
async def rates(days: int = 60, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    since = business_today() - timedelta(days=min(max(days, 1), 730))
    rows = await db.scalars(select(ExchangeRate).where(ExchangeRate.rate_date >= since).order_by(ExchangeRate.rate_date.desc()))
    table = defaultdict(dict)
    for row in rows:
        table[row.rate_date][row.source] = row.rate
    return [{"date": day, **values} for day, values in table.items()]


@router.post("/tasas")
async def set_rate(payload: RateIn, _: User = Depends(require_superadmin), db: AsyncSession = Depends(get_db)):
    payload.rate = payload.rate.quantize(Decimal("0.000001"))  # la precisión con que se guarda
    if payload.rate <= 0 or payload.rate >= Decimal("1e14"):
        raise HTTPException(422, "La tasa debe ser mayor que cero a seis decimales.")
    if payload.rate_date > business_today() + timedelta(days=4):
        raise HTTPException(422, "La fecha de la tasa no puede estar a más de 4 días.")
    await save(db, payload.source, payload.rate_date, payload.rate)
    await db.commit()
    return payload


@router.post("/tasas/actualizar")
async def refresh(_: User = Depends(require_superadmin)):
    return await refresh_rates()
