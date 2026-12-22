import re
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.access import business_today, current_user, require_module
from app.core.plans import tenant_plan
from app.core.db import get_db
from app.models import (CommissionPlan, Customer, DocumentKind, DocumentStatus, FinancedInstallment, FinancedInstallmentPart,
                        FinancingProvider, Payment, PaymentMethod, Product, SalesDocument,
                        SalesDocumentLine, Stock, StockMove, Tenant, User, Warehouse)
from app.services.commissions import clean_seller, seller_key
from app.services.documents import (CENT, IGTF_PCT, DocumentError, cancel, check_matches_dispatch, confirm, confirmed_dispatch, convert, doc_totals, label,
                                    lines_of, lock_tenant, money, move_stock, next_number, tenant_valuation, totals, RETAIL_SERIES)
from app.api.migration import import_products
from app.services import migration
from app.services.exchange_rates import RateBook
from app.services.receivables import invoices as receivable_rows, register_payment, till_note
from app.services.treasury import USD_METHODS, require_account

stock_router = APIRouter(prefix="/almacen", tags=["almacén"])
sales_router = APIRouter(prefix="/facturacion", tags=["facturación"])
Money = Field(ge=0, max_digits=16, decimal_places=4)
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def module_access(module: str):
    async def dependency(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
        return user, await require_module(module, user, db), db
    return dependency


stock_access = module_access("almacen")
sales_access = module_access("facturacion")


async def owned(db: AsyncSession, model, item_id: UUID, tenant: Tenant, name: str):
    item = await db.get(model, item_id)
    if item is None or item.tenant_id != tenant.id:
        raise HTTPException(404, f"{name} no encontrado.")
    return item


async def commit(db: AsyncSession, conflict: str):
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, conflict) from None


# ---------- Almacén ----------

class ProductIn(BaseModel):
    sku: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=200)
    category: str = Field(default="Sin categoría", max_length=120)
    unit_cost: Decimal | None = Field(default=None, ge=0, max_digits=16, decimal_places=4)
    base_unit_cost: Decimal | None = Field(default=None, ge=0, max_digits=16, decimal_places=4)
    price: Decimal = Money
    wholesale_price: Decimal | None = Field(default=None, ge=0)
    tax_rate: Decimal = Field(default=Decimal(16), ge=0, le=100)
    is_active: bool = True
    min_stock: Decimal | None = Field(default=None, ge=0)


class WarehouseIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    channel: Literal["wholesale", "retail"] = "wholesale"


class TransferIn(BaseModel):
    product_id: UUID
    from_warehouse_id: UUID
    to_warehouse_id: UUID
    quantity: Decimal = Field(gt=0, max_digits=16, decimal_places=4)
    note: str | None = Field(default=None, max_length=240)


class AdjustmentIn(BaseModel):
    product_id: UUID
    warehouse_id: UUID
    kind: Literal["entry", "exit", "adjustment"]  # ingreso, egreso (cantidad positiva) o ajuste por conteo (+ o −)
    quantity: Decimal = Field(max_digits=16, decimal_places=4)
    unit_cost: Decimal | None = Field(default=None, ge=0)
    note: str | None = Field(default=None, max_length=240)


def product_data(product: Product, stock: dict, margins: bool, valuation: str, dual: bool):
    data = {key: getattr(product, key) for key in ("id", "sku", "name", "category", "price", "wholesale_price", "tax_rate", "is_active", "min_stock")}
    data["stock"] = stock
    data["on_hand"] = sum(stock.values(), Decimal(0))
    if not dual:
        data["wholesale_price"] = None
    data["can_edit_cost"] = margins and valuation == "average"
    if margins:
        data["unit_cost"] = product.unit_cost
    return data


@stock_router.get("/almacenes")
async def warehouses(context=Depends(stock_access)):
    _, tenant, db = context
    return [{"id": item.id, "name": item.name, "channel": item.channel} for item in await db.scalars(
        select(Warehouse).where(Warehouse.tenant_id == tenant.id).order_by(Warehouse.name))]


async def same_store_name(db: AsyncSession, tenant: Tenant, name: str, exclude: UUID | None = None):
    """«Depósito» y «deposito» son el mismo almacén para el importador: no se permiten dos así."""
    from app.services.excel_import import key

    for item in await db.scalars(select(Warehouse).where(Warehouse.tenant_id == tenant.id)):
        if item.id != exclude and key(item.name) == key(name):
            raise HTTPException(409, f"Ya existe el almacén «{item.name}», que se escribe casi igual.")


@stock_router.post("/almacenes")
async def create_warehouse(payload: WarehouseIn, context=Depends(stock_access)):
    _, tenant, db = context
    await lock_tenant(db, tenant.id)
    await same_store_name(db, tenant, payload.name)
    await db.refresh(tenant)
    limit = tenant_plan(tenant).warehouse_limit
    if limit and await db.scalar(select(func.count()).select_from(Warehouse).where(Warehouse.tenant_id == tenant.id)) >= limit:
        raise HTTPException(409, "Alcanzaste el límite de almacenes del plan.")
    item = Warehouse(tenant_id=tenant.id, name=payload.name.strip(),
                     channel=payload.channel if tenant.has_dual_sales_channels else tenant.single_channel)
    db.add(item)
    await commit(db, "Ya existe un almacén con ese nombre.")
    return {"id": item.id, "name": item.name, "channel": item.channel}


@stock_router.put("/almacenes/{warehouse_id}")
async def update_warehouse(warehouse_id: UUID, payload: WarehouseIn, context=Depends(stock_access)):
    _, tenant, db = context
    await lock_tenant(db, tenant.id)
    item = await owned(db, Warehouse, warehouse_id, tenant, "Almacén")
    await same_store_name(db, tenant, payload.name, exclude=item.id)
    item.name = payload.name.strip()
    item.channel = payload.channel if tenant.has_dual_sales_channels else tenant.single_channel
    await commit(db, "Ya existe un almacén con ese nombre.")
    return {"id": item.id, "name": item.name, "channel": item.channel}


@stock_router.post("/traslados")
async def transfer(payload: TransferIn, context=Depends(stock_access)):
    """Pasa mercancía de un almacén a otro (por ejemplo, del mayor al detal) sin tocar el costo promedio."""
    _, tenant, db = context
    if payload.from_warehouse_id == payload.to_warehouse_id:
        raise HTTPException(422, "Elige almacenes distintos.")
    product = await owned(db, Product, payload.product_id, tenant, "Producto")
    source = await owned(db, Warehouse, payload.from_warehouse_id, tenant, "Almacén")
    target = await owned(db, Warehouse, payload.to_warehouse_id, tenant, "Almacén")
    try:
        await move_stock(db, tenant.id, product, source.id, -payload.quantity, None, "transfer",
                         note=payload.note or f"Traslado a {target.name}", skip_layers=True)
        await move_stock(db, tenant.id, product, target.id, payload.quantity, None, "transfer",
                         note=payload.note or f"Traslado desde {source.name}", skip_layers=True)
    except DocumentError as error:
        await db.rollback()
        raise HTTPException(422, str(error)) from None
    await db.commit()
    return {"ok": True}


@stock_router.get("/productos")
async def products(q: str | None = None, context=Depends(stock_access)):
    user, tenant, db = context
    query = select(Product).where(Product.tenant_id == tenant.id, Product.sku != "SALDO-INICIAL")  # producto técnico de la migración
    if q:
        query = query.where(or_(Product.sku.icontains(q, autoescape=True), Product.name.icontains(q, autoescape=True)))
    items = list(await db.scalars(query.order_by(Product.name).limit(5000)))
    names = {item.id: item.name for item in await db.scalars(select(Warehouse).where(Warehouse.tenant_id == tenant.id))}
    stock = defaultdict(dict)
    if items:
        for row in await db.scalars(select(Stock).where(Stock.product_id.in_([item.id for item in items]))):
            stock[row.product_id][names.get(row.warehouse_id, "—")] = row.quantity
    valuation = await tenant_valuation(db, tenant.id)
    return [product_data(item, stock[item.id], user.can_view_margins, valuation, tenant.has_dual_sales_channels) for item in items]


@stock_router.post("/productos")
async def create_product(payload: ProductIn, context=Depends(stock_access)):
    return await store_product(Product(), payload, context)


@stock_router.put("/productos/{product_id}")
async def update_product(product_id: UUID, payload: ProductIn, context=Depends(stock_access)):
    user, tenant, db = context
    await lock_tenant(db, tenant.id)  # se lee después del bloqueo: el costo y el método que se comparan son los vigentes
    method = await tenant_valuation(db, tenant.id)
    product = await owned(db, Product, product_id, tenant, "Producto")
    if method in {"fifo", "lifo"} and user_wants_cost_change(user, product, payload):
        raise HTTPException(422, f"En modo {method.upper()} el costo lo calculan las capas de compra; registra un ajuste de costo o cambia a Promedio.")
    return await store_product(product, payload, context, method)


def user_wants_cost_change(user, product: Product, payload: ProductIn) -> bool:
    return user.can_view_margins and payload.unit_cost is not None and payload.unit_cost != product.unit_cost


async def store_product(product: Product, payload: ProductIn, context, valuation: str | None = None):
    user, tenant, db = context
    await lock_tenant(db, tenant.id)  # una corrección de costo no se cruza con un ingreso en curso
    valuation = valuation or await tenant_valuation(db, tenant.id)
    values = payload.model_dump(exclude={"base_unit_cost"})
    if not tenant.has_dual_sales_channels:
        values.pop("wholesale_price", None)
    if not user.can_view_margins:
        values.pop("unit_cost")  # sin permiso de márgenes no se ve ni se fija el costo: el producto nuevo empieza en 0
    if values.get("unit_cost") is None:
        values.pop("unit_cost")  # no se tocó el costo: se conserva el vigente (o 0 en un producto nuevo)
    elif product.id is not None and values["unit_cost"] != product.unit_cost:
        if valuation in {"fifo", "lifo"}:
            raise HTTPException(422, f"En modo {valuation.upper()} el costo lo calculan las capas de compra.")
        if payload.base_unit_cost is None:
            raise HTTPException(422, "Envía base_unit_cost con el costo que viste al abrir la ficha.")
        if product.unit_cost != payload.base_unit_cost:
            raise HTTPException(409, "El costo del producto cambió mientras editabas (por ejemplo, por una compra). Recarga la ficha antes de corregirlo.")
    for key, value in values.items():
        setattr(product, key, value.strip() if isinstance(value, str) else value)
    product.tenant_id = tenant.id
    db.add(product)
    await commit(db, "Ya existe un producto con ese SKU.")
    return product_data(product, {}, user.can_view_margins, valuation, tenant.has_dual_sales_channels)


@stock_router.post("/ajustes")
async def adjust(payload: AdjustmentIn, context=Depends(stock_access)):
    user, tenant, db = context
    product = await owned(db, Product, payload.product_id, tenant, "Producto")
    await owned(db, Warehouse, payload.warehouse_id, tenant, "Almacén")
    if payload.kind in {"entry", "exit"} and payload.quantity <= 0:
        raise HTTPException(422, f"{'El ingreso' if payload.kind == 'entry' else 'El egreso'} debe ser una cantidad positiva.")
    if payload.quantity == 0:
        raise HTTPException(422, "Indica una cantidad distinta de cero.")
    cost = payload.unit_cost if payload.kind == "entry" and payload.unit_cost is not None and user.can_view_margins else None
    quantity = -payload.quantity if payload.kind == "exit" else payload.quantity
    try:
        await move_stock(db, tenant.id, product, payload.warehouse_id, quantity, cost, payload.kind, note=payload.note)
    except DocumentError as error:
        raise HTTPException(422, str(error)) from None
    await db.commit()
    return {"ok": True}


@stock_router.get("/movimientos")
async def moves(product_id: UUID | None = None, context=Depends(stock_access)):
    user, tenant, db = context
    query = select(StockMove, Product.sku, Product.name, Warehouse.name.label("warehouse")).join(
        Product, Product.id == StockMove.product_id).join(Warehouse, Warehouse.id == StockMove.warehouse_id).where(
        StockMove.tenant_id == tenant.id)
    if product_id:
        query = query.where(StockMove.product_id == product_id)
    rows = await db.execute(query.order_by(StockMove.created_at.desc()).limit(300))
    return [{"date": move.created_at, "sku": sku, "product": name, "warehouse": warehouse, "kind": move.kind,
             "quantity": move.quantity, "note": move.note, **({"unit_cost": move.unit_cost} if user.can_view_margins else {})}
            for move, sku, name, warehouse in rows]


@stock_router.get("/plantilla")
async def inventory_template(context=Depends(stock_access)):
    """Inventario actual (o la plantilla vacía) para el conteo físico: se corrige la existencia y se vuelve a subir."""
    user, tenant, db = context
    names = {item.id: item.name for item in await db.scalars(select(Warehouse).where(Warehouse.tenant_id == tenant.id))}
    items = list(await db.scalars(select(Product).where(Product.tenant_id == tenant.id, Product.sku != "SALDO-INICIAL").order_by(Product.name)))
    if not items:
        return Response(migration.template("productos"), media_type=XLSX, headers={"Content-Disposition": 'attachment; filename="plantilla-inventario.xlsx"'})
    stock = defaultdict(dict)
    for row in await db.scalars(select(Stock).where(Stock.product_id.in_([item.id for item in items]))):
        stock[row.product_id][names.get(row.warehouse_id, "Principal")] = row.quantity
    rows = []
    for item in items:
        for store, quantity in (stock[item.id] or {next(iter(names.values()), "Principal"): Decimal(0)}).items():
            rows.append((item.sku, item.name, item.category, item.unit_cost if user.can_view_margins else None, item.price,
                         item.wholesale_price if tenant.has_dual_sales_channels else None, item.tax_rate, quantity, store, item.min_stock))
    return Response(migration.inventory_book(rows), media_type=XLSX,
                    headers={"Content-Disposition": f'attachment; filename="inventario-{business_today():%Y-%m-%d}.xlsx"'})


@stock_router.post("/importar")
async def import_inventory(request: Request, context=Depends(stock_access)):
    """Crea o actualiza productos y deja la existencia de cada almacén igual a la del archivo."""
    user, tenant, db = context
    content = await request.body()
    if len(content) > 20 * 1024 * 1024:
        raise HTTPException(413, "El archivo supera 20 MB.")
    try:
        result = await import_products(db, tenant, user, content)
    except (ValueError, DocumentError) as error:
        await db.rollback()
        raise HTTPException(422, str(error)) from None
    await db.commit()
    return {"products": result["rows"], "created": result["created"], "updated": result["updated"], "stock_changes": result["stock_changes"]}


# ---------- Facturación ----------

class CustomerIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    tax_id: str | None = Field(default=None, max_length=30)
    phone: str | None = Field(default=None, max_length=40)
    email: str | None = Field(default=None, max_length=200)
    address: str | None = Field(default=None, max_length=300)
    price_list: Literal["retail", "wholesale"] = "retail"
    contact_name: str | None = Field(default=None, max_length=120)
    credit_limit: Decimal | None = Field(default=None, ge=0, max_digits=16, decimal_places=2)
    credit_days: int = Field(default=0, ge=0, le=365)
    notes: str | None = Field(default=None, max_length=1000)
    is_active: bool = True


class LineIn(BaseModel):
    product_id: UUID
    description: str | None = Field(default=None, max_length=200)
    quantity: Decimal = Field(gt=0, max_digits=16, decimal_places=4)
    unit_price: Decimal = Money
    discount_pct: Decimal = Field(default=Decimal(0), ge=0, le=100)
    tax_rate: Decimal | None = Field(default=None, ge=0, le=100)
    source_line_id: UUID | None = None


class FinancingTermsIn(BaseModel):
    """Lo que aprobó la financiadora (Cashea, etc.) para esta venta, copiado de su app o portal."""
    level: str | None = Field(default=None, max_length=60)
    down_payment: Decimal | None = Field(default=None, ge=0, le=Decimal("1e12"))  # inicial en USD; vacío: la de la financiadora
    installments: int | None = Field(default=None, ge=1, le=24)
    provider_ref: str | None = Field(default=None, max_length=80)

    def stored(self) -> dict | None:
        data = {"level": (self.level or "").strip() or None,
                "down_payment": None if self.down_payment is None else str(self.down_payment.quantize(Decimal("0.01"), ROUND_HALF_UP)),
                "installments": self.installments, "provider_ref": (self.provider_ref or "").strip() or None}
        return data if any(value is not None for value in data.values()) else None


class DocumentIn(BaseModel):
    kind: DocumentKind
    customer_id: UUID
    warehouse_id: UUID
    doc_date: date
    due_date: date | None = None
    salesperson: str | None = Field(default=None, max_length=120)
    rate_source: Literal["bcv", "custom"] = "bcv"
    exchange_rate: Decimal | None = Field(default=None, gt=0)
    payment_method: PaymentMethod = PaymentMethod.CASH
    provider_id: UUID | None = None
    financing_terms: FinancingTermsIn | None = None
    igtf_applies: bool = False
    notes: str | None = Field(default=None, max_length=1000)
    lines: list[LineIn] = Field(min_length=1, max_length=300)


class ConvertIn(BaseModel):
    kind: DocumentKind
    doc_date: date | None = None
    rate_source: Literal["bcv", "custom"] = "bcv"
    exchange_rate: Decimal | None = Field(default=None, gt=0)


async def resolve_rate(db: AsyncSession, rate_source: str, custom: Decimal | None, day: date) -> Decimal:
    if rate_source == "custom":
        if custom is None:
            raise HTTPException(422, "Indica la tasa personalizada.")
        return custom
    rate = (await RateBook.load(db)).get("bcv", day)
    if rate is None:
        raise HTTPException(422, f"No hay tasa BCV para el {day:%d/%m/%Y}. Usa una tasa personalizada.")
    return rate


CUSTOMER_FIELDS = ("id", "name", "tax_id", "phone", "email", "address", "price_list", "contact_name", "credit_limit", "credit_days",
                   "notes", "is_active")


def customer_data(item: Customer, open_rows: list[dict] = ()):
    data = {key: getattr(item, key) for key in CUSTOMER_FIELDS}
    balance = sum((row["balance"] for row in open_rows), Decimal(0))
    data.update(balance=balance, overdue=sum((row["balance"] for row in open_rows if row["days_overdue"] > 0), Decimal(0)),
                available_credit=None if item.credit_limit is None else item.credit_limit - balance)
    return data


@sales_router.get("/clientes")
async def customers(q: str | None = None, context=Depends(sales_access)):
    _, tenant, db = context
    query = select(Customer).where(Customer.tenant_id == tenant.id)
    if q:
        query = query.where(or_(Customer.name.icontains(q, autoescape=True), Customer.tax_id.icontains(q, autoescape=True)))
    open_rows = defaultdict(list)
    for row in await receivable_rows(db, tenant.id, business_today()):
        open_rows[row["customer_id"]].append(row)
    return [customer_data(item, open_rows[item.id]) for item in await db.scalars(query.order_by(Customer.name).limit(2000))]


@sales_router.get("/clientes/{customer_id}")
async def customer_card(customer_id: UUID, context=Depends(sales_access)):
    """Ficha: datos, crédito, saldo y los últimos documentos del cliente."""
    _, tenant, db = context
    item = await owned(db, Customer, customer_id, tenant, "Cliente")
    rows = await receivable_rows(db, tenant.id, business_today(), customer_id)
    documents = []
    for document in await db.scalars(select(SalesDocument).where(SalesDocument.customer_id == customer_id)
                                     .order_by(SalesDocument.doc_date.desc(), SalesDocument.series.desc(), SalesDocument.number.desc()).limit(100)):
        documents.append({"id": document.id, "kind": document.kind, "number": label(document), "status": document.status,
                          "retail": document.is_till,
                          "doc_date": document.doc_date, "due_date": document.due_date, "payment_method": document.payment_method,
                          "total": doc_totals(document, await lines_of(db, document.id))["total"]})
    return {**customer_data(item, rows), "open_invoices": rows, "documents": documents}


@sales_router.post("/clientes")
async def create_customer(payload: CustomerIn, context=Depends(sales_access)):
    return await store_customer(Customer(), payload, context)


@sales_router.put("/clientes/{customer_id}")
async def update_customer(customer_id: UUID, payload: CustomerIn, context=Depends(sales_access)):
    _, tenant, db = context
    await lock_tenant(db, tenant.id)
    return await store_customer(await owned(db, Customer, customer_id, tenant, "Cliente"), payload, context)


async def store_customer(item: Customer, payload: CustomerIn, context):
    _, tenant, db = context
    await lock_tenant(db, tenant.id)  # no se cruza con una importación de clientes o saldos
    for key, value in payload.model_dump().items():
        setattr(item, key, (value.strip() or None) if isinstance(value, str) else value)
    if not tenant.has_dual_sales_channels:
        item.price_list = tenant.single_channel
    item.tenant_id = tenant.id
    db.add(item)
    await commit(db, "Ya existe un cliente con ese nombre.")
    return customer_data(item)


@sales_router.get("/tasa")
async def rate_for(day: date | None = None, context=Depends(sales_access)):
    _, _, db = context
    day = day or business_today()
    return {"date": day, "bcv": (await RateBook.load(db)).get("bcv", day)}


def document_summary(document: SalesDocument, customer: str, lines, margins: bool):
    result = doc_totals(document, lines)
    if not margins:
        result.pop("cost"), result.pop("margin")
    return {"id": document.id, "kind": document.kind, "number": label(document), "status": document.status, "retail": document.is_till,
            "customer": customer, "doc_date": document.doc_date, "payment_method": document.payment_method, **result}


@sales_router.get("/financiadoras")
async def sale_providers(context=Depends(sales_access)):
    """Financiadoras y sus niveles para la caja y la facturación. Sin comisión: eso es dato de Ventas financiadas."""
    _, tenant, db = context
    if not tenant.permits_financing:
        return []
    return [{"id": item.id, "name": item.name, "down_payment_pct": item.down_payment_pct, "installments": item.installments,
             "interval_days": item.interval_days, "levels": item.levels or []}
            for item in await db.scalars(select(FinancingProvider).where(FinancingProvider.tenant_id == tenant.id).order_by(FinancingProvider.name))]


@sales_router.get("/cuentas")
async def till_accounts(context=Depends(sales_access)):
    """Nombres de las cuentas activas de Tesorería, para escribir exacto el banco del cobro. Sin saldos."""
    from app.models import CashAccount

    _, tenant, db = context
    return [{"name": item.name, "currency": item.currency, "kind": item.kind} for item in await db.scalars(
        select(CashAccount).where(CashAccount.tenant_id == tenant.id, CashAccount.is_active.is_(True)).order_by(CashAccount.name))]


@sales_router.get("/vendedores")
async def salespeople(context=Depends(sales_access)):
    """Vendedores ya usados, usuarios comerciales y tabuladores para asignar la venta sin escribir variantes del nombre."""
    _, tenant, db = context
    names = {}
    queries = (
        select(SalesDocument.salesperson).where(SalesDocument.tenant_id == tenant.id, SalesDocument.salesperson.is_not(None)).distinct(),
        select(User.erp_salesperson_name).where(User.tenant_id == tenant.id, User.erp_salesperson_name.is_not(None)).distinct(),
        select(CommissionPlan.salesperson).where(CommissionPlan.tenant_id == tenant.id).distinct(),
    )
    for query in queries:
        for name in await db.scalars(query):
            clean = clean_seller(name)
            if clean:
                names[seller_key(clean)] = clean
    return sorted(names.values(), key=str.casefold)


@sales_router.get("/documentos")
async def documents(kind: DocumentKind | None = None, status: DocumentStatus | None = None, q: str | None = None,
                    retail: bool | None = None, context=Depends(sales_access)):
    user, tenant, db = context
    query = select(SalesDocument, Customer.name).join(Customer, Customer.id == SalesDocument.customer_id).where(
        SalesDocument.tenant_id == tenant.id)
    if kind:
        query = query.where(SalesDocument.kind == kind)
    if status:
        query = query.where(SalesDocument.status == status)
    if retail is not None:
        query = query.where(SalesDocument.is_till.is_(retail))
    if q:
        query = query.where(Customer.name.icontains(q, autoescape=True))
    rows = list(await db.execute(query.order_by(SalesDocument.doc_date.desc(), SalesDocument.series.desc(), SalesDocument.number.desc()).limit(300)))
    lines = defaultdict(list)
    if rows:
        for line in await db.scalars(select(SalesDocumentLine).where(SalesDocumentLine.document_id.in_([doc.id for doc, _ in rows]))):
            lines[line.document_id].append(line)
    return [document_summary(doc, name, lines[doc.id], user.can_view_margins) for doc, name in rows]


@sales_router.get("/documentos/{document_id}")
async def document_detail(document_id: UUID, context=Depends(sales_access)):
    user, tenant, db = context
    document = await owned(db, SalesDocument, document_id, tenant, "Documento")
    customer = await db.get(Customer, document.customer_id)
    lines = await lines_of(db, document.id)
    products = {item.id: item for item in await db.scalars(select(Product).where(Product.id.in_([line.product_id for line in lines])))} if lines else {}
    related = list(await db.scalars(select(SalesDocument).where(
        SalesDocument.tenant_id == tenant.id,
        or_(SalesDocument.source_id == document.id, SalesDocument.id == document.source_id))))
    warehouse = await db.get(Warehouse, document.warehouse_id)
    provider = await db.get(FinancingProvider, document.provider_id) if document.provider_id else None
    return {
        **document_summary(document, customer.name, lines, user.can_view_margins),
        "customer": customer_data(customer), "warehouse": {"id": warehouse.id, "name": warehouse.name},
        "due_date": document.due_date, "cancellation_date": document.cancellation_date, "salesperson": document.salesperson, "rate_source": document.rate_source,
        "exchange_rate": document.exchange_rate, "provider": provider and {"id": provider.id, "name": provider.name},
        "igtf_applies": document.igtf_applies, "igtf_base": document.igtf_base, "is_fiscal": document.is_fiscal, "notes": document.notes,
        "financed_sale_id": document.financed_sale_id, "financing_terms": document.financing_terms,
        "related": [{"id": item.id, "kind": item.kind, "number": label(item), "status": item.status,
                     "relation": "source" if item.id == document.source_id else "child"} for item in related],
        "lines": [{"product_id": line.product_id, "sku": products[line.product_id].sku, "description": line.description,
                   "quantity": line.quantity, "unit_price": line.unit_price, "discount_pct": line.discount_pct,
                   "tax_rate": line.tax_rate, "source_line_id": line.source_line_id,
                   **({"unit_cost": line.unit_cost} if user.can_view_margins else {})}
                  for line in lines],
    }


async def fill(document: SalesDocument, payload: DocumentIn, tenant: Tenant, db: AsyncSession, costs: dict | None = None,
               line_costs: dict[int, Decimal] | None = None, source_ids: list[UUID | None] | None = None):
    if payload.due_date and payload.due_date < payload.doc_date:
        raise HTTPException(422, "La fecha de vencimiento no puede ser anterior a la fecha del documento.")
    await owned(db, Customer, payload.customer_id, tenant, "Cliente")
    await owned(db, Warehouse, payload.warehouse_id, tenant, "Almacén")
    if payload.payment_method == PaymentMethod.FINANCED:
        if not tenant.permits_financing:
            raise HTTPException(403, "Activa el complemento Ventas financiadas.")
        if payload.provider_id is None:
            raise HTTPException(422, "Elige la financiadora de la venta.")
        provider = await owned(db, FinancingProvider, payload.provider_id, tenant, "Financiadora")
        if payload.financing_terms:  # el borrador no guarda un nivel borrado ni cuotas que el nivel ya no admite
            from app.services.financing import check_level
            try:
                check_level(provider, payload.financing_terms.level, payload.financing_terms.installments)
            except ValueError as error:
                raise HTTPException(422, str(error)) from None
    products = {item.id: item for item in await db.scalars(select(Product).where(
        Product.tenant_id == tenant.id, Product.id.in_([line.product_id for line in payload.lines])))}
    if len(products) != len({line.product_id for line in payload.lines}):
        raise HTTPException(404, "Algún producto no existe.")
    for key in ("customer_id", "warehouse_id", "doc_date", "due_date", "rate_source", "payment_method", "igtf_applies", "notes"):
        setattr(document, key, getattr(payload, key))
    document.salesperson = clean_seller(payload.salesperson) or None
    document.provider_id = payload.provider_id if payload.payment_method == PaymentMethod.FINANCED else None
    document.financing_terms = (payload.financing_terms.stored() if payload.financing_terms and document.provider_id else None)
    document.exchange_rate = await resolve_rate(db, payload.rate_source, payload.exchange_rate, payload.doc_date)
    await db.execute(delete(SalesDocumentLine).where(SalesDocumentLine.document_id == document.id))
    db.add_all(SalesDocumentLine(
        document_id=document.id, position=index, product_id=line.product_id,
        description=(line.description or "").strip() or products[line.product_id].name, quantity=line.quantity,
        unit_price=line.unit_price, discount_pct=line.discount_pct,
        tax_rate=products[line.product_id].tax_rate if line.tax_rate is None else line.tax_rate,
        unit_cost=(line_costs or {}).get(index, (costs or {}).get(line.product_id, products[line.product_id].unit_cost)),
        source_line_id=(source_ids or [None] * len(payload.lines))[index]) for index, line in enumerate(payload.lines))


@sales_router.post("/documentos")
async def create_document(payload: DocumentIn, context=Depends(sales_access)):
    _, tenant, db = context
    document = SalesDocument(id=uuid4(), tenant_id=tenant.id, kind=payload.kind, status=DocumentStatus.DRAFT,
                             number=await next_number(db, tenant.id, payload.kind))
    await fill(document, payload, tenant, db)
    db.add(document)  # después de fill: así ninguna consulta intermedia lo inserta incompleto
    await db.commit()
    return {"id": document.id, "number": label(document)}


@sales_router.put("/documentos/{document_id}")
async def update_document(document_id: UUID, payload: DocumentIn, context=Depends(sales_access)):
    _, tenant, db = context
    document = await owned(db, SalesDocument, document_id, tenant, "Documento")
    await lock_tenant(db, tenant.id)
    await db.refresh(document)
    if document.status != DocumentStatus.DRAFT:
        raise HTTPException(409, "Solo se editan documentos en borrador.")
    if payload.kind != document.kind:
        raise HTTPException(422, "No se puede cambiar el tipo de documento: conviértelo.")
    if document.kind == DocumentKind.INVOICE:
        try:  # la mercancía ya salió con la nota de salida: la entrega debe llevar lo mismo
            await check_matches_dispatch(db, document, payload.warehouse_id, [(line.product_id, line.quantity) for line in payload.lines])
        except DocumentError as error:
            raise HTTPException(422, str(error)) from None
    dispatch = await confirmed_dispatch(db, document) if document.kind == DocumentKind.INVOICE else None
    # con salida confirmada, cada línea conserva el costo y el vínculo de su línea de salida aunque se edite varias veces
    line_costs, source_ids = None, None
    if dispatch:
        dispatch_lines = await lines_of(db, dispatch.id)
        by_id = {item.id: item for item in dispatch_lines}
        explicit = [line.source_line_id for line in payload.lines if line.source_line_id is not None]
        if len(explicit) != len(set(explicit)):
            raise HTTPException(422, "Dos líneas no pueden venir de la misma línea de la nota de salida.")
        keys = [(item.product_id, item.quantity.normalize()) for item in dispatch_lines]
        if len(keys) != len(set(keys)) and len(explicit) != len(payload.lines):
            raise HTTPException(422, "La nota de salida tiene productos repetidos: conserva el vínculo de origen de cada línea.")
        line_costs, source_ids, used = {}, [], set(explicit)
        for index, line in enumerate(payload.lines):
            if line.source_line_id is not None:
                match = by_id.get(line.source_line_id)
                if match is None or match.product_id != line.product_id or match.quantity.normalize() != line.quantity.normalize():
                    raise HTTPException(422, "La línea de origen no coincide con la nota de salida.")
            else:
                match = next((item for item in dispatch_lines if item.id not in used
                              and item.product_id == line.product_id and item.quantity.normalize() == line.quantity.normalize()), None)
            if match is not None:
                used.add(match.id)
                line_costs[index], source_ids = match.unit_cost, match.id
            else:
                source_ids.append(None)
    await fill(document, payload, tenant, db, line_costs=line_costs, source_ids=source_ids)
    await db.commit()
    return {"id": document.id}


async def run(db: AsyncSession, action):
    try:
        result = await action()
    except DocumentError as error:
        await db.rollback()
        raise HTTPException(422, str(error)) from None
    await db.commit()
    return result


@sales_router.post("/documentos/{document_id}/confirmar")
async def confirm_document(document_id: UUID, context=Depends(sales_access)):
    _, tenant, db = context
    document = await owned(db, SalesDocument, document_id, tenant, "Documento")
    await run(db, lambda: confirm(db, document))
    return {"id": document.id, "status": document.status}


@sales_router.post("/documentos/{document_id}/anular")
async def cancel_document(document_id: UUID, context=Depends(sales_access)):
    _, tenant, db = context
    document = await owned(db, SalesDocument, document_id, tenant, "Documento")
    await run(db, lambda: cancel(db, document))
    return {"id": document.id, "status": document.status}


@sales_router.post("/documentos/{document_id}/convertir")
async def convert_document(document_id: UUID, payload: ConvertIn, context=Depends(sales_access)):
    _, tenant, db = context
    document = await owned(db, SalesDocument, document_id, tenant, "Documento")
    day = payload.doc_date or business_today()
    rate = await resolve_rate(db, payload.rate_source, payload.exchange_rate, day)
    target = await run(db, lambda: convert(db, document, payload.kind, rate, payload.rate_source, day))
    return {"id": target.id, "number": label(target)}


@sales_router.get("/resumen")
async def overview(context=Depends(sales_access)):
    _, tenant, db = context
    rows = await db.execute(select(SalesDocument.kind, SalesDocument.status, func.count()).where(
        SalesDocument.tenant_id == tenant.id).group_by(SalesDocument.kind, SalesDocument.status))
    return [{"kind": kind, "status": status, "count": count} for kind, status, count in rows]


class PrintColumn(BaseModel):
    label: str = Field(max_length=80)
    align: Literal["left", "right"] | None = None
    width: float | None = None


class PrintBlock(BaseModel):
    label: str = Field(max_length=80)
    lines: list[str] = Field(max_length=12)


class PrintTotal(BaseModel):
    label: str = Field(max_length=80)
    value: str = Field(max_length=80)
    strong: bool = False


class Printable(BaseModel):
    title: str = Field(max_length=80)
    number: str | None = Field(default=None, max_length=40)
    badge: str | None = Field(default=None, max_length=80)
    date: str | None = Field(default=None, max_length=120)
    company: str = Field(max_length=240)
    blocks: list[PrintBlock] = Field(default=[], max_length=6)
    columns: list[PrintColumn] = Field(min_length=1, max_length=12)
    rows: list[list[str]] = Field(max_length=5000)
    totals: list[PrintTotal] = Field(default=[], max_length=12)
    notes: str | None = Field(default=None, max_length=2000)
    footer: str | None = Field(default=None, max_length=200)


@sales_router.post("/exportar")
async def export_document(body: Printable, context=Depends(sales_access)):
    """Excel de cualquier documento que se ve en pantalla: el navegador manda el mismo contenido que imprime."""
    from app.services.document_excel import build

    name = re.sub(r"[^A-Za-z0-9_.-]+", "_", f"{body.title}_{body.number or ''}".strip("_"))[:80] or "documento"
    return Response(build(body.model_dump()), media_type=XLSX, headers={"Content-Disposition": f'attachment; filename="{name}.xlsx"'})


WALK_IN = "Consumidor final"
TOTAL_LIMIT = Decimal("1e15")  # holgura bajo Numeric(20, 4) para el total en USD y su equivalente en Bs


class QuickLine(BaseModel):
    product_id: UUID
    quantity: Decimal = Field(gt=0, max_digits=16, decimal_places=4)
    # Cabe en Numeric(20, 4). Los decimales se limitan solo en ventas nuevas: un reintento anterior con 5 decimales
    # debe poder encontrar su venta ya registrada (la comparación redondea a 4).
    unit_price: Decimal | None = Field(default=None, ge=0, lt=Decimal("1e16"))
    # Descuento de la línea (la caja distribuye aquí un descuento global proporcional).
    discount_pct: Decimal = Field(default=Decimal(0), ge=0, le=100)


class QuickPaymentIn(BaseModel):
    method: str = Field(min_length=1, max_length=40)
    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    bank: str | None = Field(default=None, max_length=80)
    reference: str | None = Field(default=None, max_length=80)

    @property
    def currency(self) -> str:
        return "USD" if self.method in USD_METHODS else "VES"


class QuickSaleIn(BaseModel):
    customer_id: UUID | None = None  # vacío: consumidor final
    warehouse_id: UUID
    salesperson: str | None = Field(default=None, max_length=120)
    lines: list[QuickLine] = Field(min_length=1, max_length=300)
    payments: list[QuickPaymentIn] | None = Field(default=None, max_length=6)
    igtf: bool = False
    charge_vat: bool = True  # apagado: la venta se registra sin IVA, sin cambiar el IVA del producto
    # Formato anterior: un pago por el importe completo, calculado en el servidor.
    currency: Literal["USD", "VES"] = "VES"
    method: str | None = Field(default=None, min_length=1, max_length=40)
    bank: str | None = Field(default=None, max_length=80)
    reference: str | None = Field(default=None, max_length=80)
    provider_id: UUID | None = None  # venta por app de financiamiento (Cashea, etc.): aquí solo se cobra la inicial
    financing: FinancingTermsIn | None = None
    attempt_id: str | None = Field(default=None, min_length=8, max_length=64)  # lo genera la caja; un reintento no duplica
    rate: Decimal | None = Field(default=None, gt=0)  # tasa BCV con que la caja mostró los Bs; si cambió, no se cobra a ciegas
    # Total en USD (con IVA, sin IGTF) que vio el cajero y que copió a la financiadora; si cambió, no se registra.
    total: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=2)
    # Paso de redondeo de efectivo en la moneda del cobro (ej. 0.05 USD o 1 Bs); el servidor calcula el ajuste.
    cash_rounding: Decimal | None = Field(default=None, gt=0, le=1000)

    def financed_terms(self) -> dict | None:
        """Conserva el intento original incluso si luego se deshace el cobro de la inicial."""
        if self.provider_id is None:
            return None
        terms = (self.financing.stored() if self.financing else None) or {}
        if self.payments is not None:
            return {**terms, "payments": [p.model_dump(mode="json") for p in self.payments]}
        return {**terms, "tender": {"currency": self.currency, "method": self.method, "bank": self.bank, "reference": self.reference}}


ROUNDING_STEPS = {
    "Efectivo USD": {Decimal("0.05"), Decimal("0.5")},
    "Efectivo Bs": {Decimal("1"), Decimal("5")},
}


def round_to_step(value: Decimal, step: Decimal) -> Decimal:
    return (value / step).quantize(Decimal("1"), ROUND_HALF_UP) * step


def split_bs_equivalents(amounts: list[Decimal], rate: Decimal, total_usd: Decimal) -> list[Decimal] | None:
    """Equivalente en USD de cada abono en Bs, en céntimos que suman `total_usd`.
    Parte del redondeo individual y reparte el residual del acumulado (primero al mayor), sin desviar
    a nadie más de 2 céntimos de su propio redondeo (límite que exige register_payment) ni dejar un
    abono por debajo de un céntimo. El orden no cambia el reparto. None si no existe reparto válido."""
    base = [money(amount / rate) for amount in amounts]
    result = list(base)
    residual = int((total_usd - sum(base, Decimal(0))) * 100)  # céntimos por repartir
    order = sorted(range(len(amounts)), key=lambda index: (-result[index], index))
    while residual:
        candidates = [index for index in order
                      if (residual < 0 and result[index] > CENT and base[index] - result[index] < 2 * CENT)
                      or (residual > 0 and result[index] - base[index] < 2 * CENT)]
        if not candidates:
            return None
        target = candidates[0]
        result[target] += CENT if residual > 0 else -CENT
        residual += -1 if residual > 0 else 1
    return result


def cash_rounding_index(payload: QuickSaleIn, allowed_steps=None) -> int | None:
    if payload.cash_rounding is None:
        return None
    steps = allowed_steps or ROUNDING_STEPS
    if payload.provider_id or not payload.payments:
        raise DocumentError("El redondeo de efectivo no aplica a ventas financiadas ni sin pagos.")
    indexes = [index for index, payment in enumerate(payload.payments) if payment.method in steps]
    if len(indexes) != 1 or payload.cash_rounding not in steps[payload.payments[indexes[0]].method]:
        raise DocumentError("El redondeo solo aplica a un pago en efectivo con un paso válido ($0,05/$0,50 o Bs 1/Bs 5).")
    return indexes[0]


def quick_payments(payload: QuickSaleIn, due: Decimal, rate: Decimal, allowed_steps=None):
    """Cuadra la nota o la inicial sin financiar el impuesto. Conserva los importes originales.
    Devuelve (pagos, igtf_base, ajuste_redondeo_usd, ajuste_redondeo_bs)."""
    payments = payload.payments
    if payments is None:
        payments = []
        if due > 0 and payload.method:
            amount = due if payload.currency == "USD" else money(due * rate)
            if payload.igtf and payload.currency == "USD":
                amount += money(due * IGTF_PCT / 100)
            if amount <= 0 or amount >= Decimal("1e16"):
                raise DocumentError("El monto del pago está fuera del rango permitido.")
            payments = [QuickPaymentIn(method=payload.method, amount=amount, bank=payload.bank, reference=payload.reference)]
    if not payments:
        if payload.provider_id and due == 0 and not payload.igtf:
            return [], None, Decimal(0), Decimal(0)
        raise DocumentError("Elige la forma de pago de la inicial." if payload.provider_id else "Elige la forma de pago.")
    cash_index = cash_rounding_index(payload, allowed_steps)
    if due <= 0:
        raise DocumentError("No hay importe por cobrar.")
    # Convertir los Bs acumulados evita sumar hasta seis errores de redondeo independientes.
    bs = converted = usd = Decimal(0)
    applied = []
    for payment in payments:
        if payment.currency == "USD":
            usd += payment.amount
            applied.append(payment.amount)
        else:
            bs += payment.amount
            cumulative = money(bs / rate)
            applied.append(cumulative - converted)
            converted = cumulative
    rounding_usd = rounding_bs = Decimal(0)
    igtf_amount = Decimal(0)
    igtf_base = None
    cash_is_usd = cash_index is not None and payments[cash_index].currency == "USD"
    cash_is_bs = cash_index is not None and not cash_is_usd
    other_usd = usd - (applied[cash_index] if cash_is_usd else Decimal(0))
    other_bs = bs - (payments[cash_index].amount if cash_is_bs else Decimal(0))
    if payload.igtf:
        # El IGTF grava solo el principal en divisas. Con efectivo en Bs, los demás pagos en USD ya traen
        # su impuesto incluido: se separa para no calcularlo dos veces ni cargarlo al saldo en Bs.
        if cash_is_bs:
            if other_usd <= 0:
                raise DocumentError("Para cobrar IGTF debe haber un pago en divisas.")
            # Los pagos en USD traen el impuesto incluido: se reconstruye el par (principal, IGTF) de modo que
            # la nota reproduzca exactamente el mismo impuesto con totals() y no quede un céntimo por cobrar.
            igtf_base = money(other_usd * 100 / (100 + IGTF_PCT))
            for candidate in (igtf_base, igtf_base + CENT, igtf_base - CENT):
                if candidate > 0 and money(candidate * IGTF_PCT / 100) == other_usd - candidate:
                    igtf_base = candidate
                    break
            else:
                raise DocumentError(f"El pago en divisas de ${other_usd:.2f} no corresponde a un principal más su IGTF del 3 %. "
                                    "Ajusta el monto de ese pago.")
            igtf_amount = other_usd - igtf_base
        else:
            igtf_base = due - money(other_bs / rate)
            if igtf_base <= 0 or not usd:
                raise DocumentError("Para cobrar IGTF debe haber un pago en divisas.")
            igtf_amount = money(igtf_base * IGTF_PCT / 100)
    if cash_index is not None:
        cash_payment = payments[cash_index]
        if cash_is_usd:
            cash_target = due + igtf_amount - other_usd - money(other_bs / rate)
            rounded = round_to_step(cash_target, payload.cash_rounding)
            if rounded <= 0:
                raise DocumentError("El redondeo dejaría el efectivo en cero: cobra sin redondeo o elige un paso menor.")
            if cash_payment.amount != rounded:
                raise DocumentError(f"Con redondeo a {payload.cash_rounding} USD, el pago en efectivo debe ser {rounded:.2f} USD.")
            rounding_usd = money(rounded - cash_target)
            # El ajuste en Bs es la diferencia entre convertir el total final y el total sin ajuste:
            # así total_bs de la nota siempre equivale a los USD efectivamente cobrados.
            rounding_bs = money((due + igtf_amount + rounding_usd) * rate) - money((due + igtf_amount) * rate)
        else:
            # El saldo en Bs cubre el principal que no pagaron las divisas, sin reconvertir los otros pagos en Bs.
            foreign_principal = igtf_base if payload.igtf else other_usd
            cash_target_bs = money((due - foreign_principal) * rate) - other_bs
            rounded_bs = round_to_step(cash_target_bs, payload.cash_rounding)
            if rounded_bs <= 0:
                raise DocumentError("El redondeo dejaría el efectivo en cero: cobra sin redondeo o elige un paso menor.")
            if cash_payment.amount != rounded_bs:
                raise DocumentError(f"Con redondeo a Bs {payload.cash_rounding}, el pago en efectivo debe ser Bs {rounded_bs:,.2f}.")
            rounding_bs = rounded_bs - cash_target_bs
            # El ajuste en USD es la diferencia de los equivalentes acumulados en Bs antes y después del
            # redondeo: los demás pagos en Bs conservan su asignación y ninguno queda en cero por el orden.
            rounding_usd = money((other_bs + rounded_bs) / rate) - money((other_bs + cash_target_bs) / rate)
    base = igtf_base
    total = due + igtf_amount + rounding_usd
    difference = total - (usd + converted)
    # El céntimo de tolerancia es redondeo de conversión en la asignación en USD; el efectivo ya quedó validado en su moneda.
    bs_lines = [index for index, payment in enumerate(payments) if payment.currency != "USD"]
    if cash_index is not None and bs_lines:
        # Con redondeo, el equivalente en USD de todos los abonos en Bs (incluido el efectivo en Bs) se
        # reparte sin desviar a nadie más de 2 céntimos de su propio redondeo (lo que register_payment
        # admite) ni dejar un abono en cero; el orden no cambia el reparto.
        shares = split_bs_equivalents([payments[index].amount for index in bs_lines], rate, converted)
        if shares is None:
            raise DocumentError("Con esta tasa no hay un reparto en céntimos que cuadre estos pagos: "
                                "ajusta algún importe o quita una forma de pago.")
        for index, share in zip(bs_lines, shares):
            applied[index] = share
    if abs(difference) > (CENT if bs_lines else 0):
        raise DocumentError(f"Los pagos suman {usd + converted:.2f} USD y el total es {total:.2f} USD.")
    if difference:
        # Con redondeo, la diferencia la absorbe el abono de mayor asignación: nunca deja a otro en cero.
        target = max(bs_lines, key=lambda index: applied[index]) if cash_index is not None else bs_lines[-1]
        applied[target] += difference
    if min(applied) <= 0:
        raise DocumentError("Cada pago debe aplicar al menos un céntimo de dólar.")
    return list(zip(payments, applied)), base, rounding_usd, rounding_bs


def same_rounding(done: SalesDocument, payload: QuickSaleIn) -> bool:
    if payload.cash_rounding is None:
        return done.cash_rounding == 0 and done.cash_rounding_bs == 0 and done.cash_rounding_step is None
    # El reintento declara el mismo paso persistido; líneas, tasa y cobros se comparan por separado, así que
    # una venta histórica se reconoce aunque las reglas de cálculo hayan cambiado después de registrarla.
    return not payload.provider_id and bool(payload.payments) and payload.cash_rounding == done.cash_rounding_step


def payment_key(payment):
    return payment.method, payment.currency, payment.amount, payment.bank, payment.reference


async def same_payments(db: AsyncSession, done: SalesDocument, payload: QuickSaleIn, receipts: list[Payment]) -> bool:
    # Los intentos anteriores al pago mixto podían incluir IGTF automático sobre toda la nota.
    legacy_tax = payload.payments is None and "igtf" not in payload.model_fields_set and done.igtf_base is None
    if not legacy_tax and done.igtf_applies != payload.igtf:
        return False
    if not done.provider_id:
        if payload.payments is None:
            if not receipts and not payload.method:
                return True  # venta bonificada al 100 %
            return len(receipts) == 1 and receipts[0].method == payload.method and receipts[0].currency == payload.currency
        if not receipts and not payload.payments:
            return True  # reintento de venta bonificada sin cobros
        saved = receipts
    else:
        terms = dict(done.financing_terms or {})
        if "payments" in terms:
            saved = [QuickPaymentIn(**part) for part in terms.pop("payments")]
            if payload.payments is None or terms != ((payload.financing.stored() if payload.financing else None) or {}):
                return False
        elif "tender" in terms:
            return terms == payload.financed_terms()
        else:  # Primeras ventas de 0029, anteriores al registro de la forma de pago.
            down = await db.scalar(select(FinancedInstallment).where(
                FinancedInstallment.sale_id == done.financed_sale_id, FinancedInstallment.number == 0))
            return (payload.payments is None and done.financing_terms == (payload.financing.stored() if payload.financing else None)
                    and (down is None or down.paid_date is None or (
                        down.payment_method == payload.method and down.bank == payload.bank and down.reference == payload.reference
                        and (down.currency is None or down.currency == payload.currency))))
    return Counter(map(payment_key, saved)) == Counter(map(payment_key, payload.payments))


def quick_result(document: SalesDocument, lines, receipts: list[Payment]) -> dict:
    result = doc_totals(document, lines)
    return {"id": document.id, "number": label(document), "total": result["total"], "total_bs": result["total_bs"],
            "payment_id": receipts[0].id if receipts else None, "payment_ids": [p.id for p in receipts],
            "financed_sale_id": document.financed_sale_id}


@sales_router.post("/venta-rapida")
async def quick_sale(payload: QuickSaleIn, context=Depends(sales_access)):
    """Venta al detal en un paso: documento VD confirmado, inventario descontado y cobro registrado."""
    user, tenant, db = context
    await lock_tenant(db, tenant.id)  # siempre antes que el bloqueo de numeración, como en convertir e importar
    if any(line.discount_pct.normalize().as_tuple().exponent < -3 for line in payload.lines):
        raise HTTPException(422, "El descuento admite hasta 3 decimales.")
    if payload.attempt_id:  # la respuesta pudo perderse tras el commit: el mismo intento devuelve la venta ya hecha
        done = await db.scalar(select(SalesDocument).where(SalesDocument.tenant_id == tenant.id, SalesDocument.client_ref == payload.attempt_id))
        if done is not None:
            saved_lines = await lines_of(db, done.id)
            scale = Decimal("0.0001")  # MONEY es Numeric(20, 4): se compara con la misma precisión con que se guarda
            pct_scale = Decimal("0.001")  # PCT es Numeric(7, 3)
            remaining = Counter((line.product_id, line.quantity.normalize(), line.unit_price.quantize(scale, ROUND_HALF_UP),
                                 line.discount_pct.quantize(pct_scale, ROUND_HALF_UP)) for line in saved_lines)

            def take(line, with_price: bool) -> bool:
                if (line.unit_price is None) == with_price:
                    return True  # esta línea no corresponde a este paso
                price = None if line.unit_price is None else line.unit_price.quantize(scale, ROUND_HALF_UP)
                discount = line.discount_pct.quantize(pct_scale, ROUND_HALF_UP)
                options = [key for key in remaining if key[0] == line.product_id and key[1] == line.quantity.normalize()
                           and (price is None or key[2] == price) and key[3] == discount]
                if not options:
                    return False
                remaining[options[0]] -= 1
                if not remaining[options[0]]:
                    del remaining[options[0]]
                return True

            # primero las líneas con precio explícito: las implícitas consumen lo que quede de su producto
            matched = all(take(line, True) for line in payload.lines) and all(take(line, False) for line in payload.lines)
            if done.status == DocumentStatus.CANCELLED:
                raise HTTPException(409, f"Esta venta ya se registró como {label(done)} y luego se anuló. Revisa Ventas al detal antes de cobrarla otra vez.")
            receipts = list(await db.scalars(select(Payment).where(
                Payment.tenant_id == tenant.id, Payment.source_document_id == done.id).order_by(Payment.number)))
            if any(item.is_cancelled for item in receipts):
                raise HTTPException(409, f"Esta venta ya se registró como {label(done)} y luego se anuló uno de sus cobros. "
                                         "Revisa Cuentas por cobrar antes de cobrarla otra vez.")
            same = (matched and not remaining and done.warehouse_id == payload.warehouse_id and done.provider_id == payload.provider_id
                    and seller_key(done.salesperson) == seller_key(payload.salesperson)
                    and (payload.customer_id or await db.scalar(select(Customer.id).where(
                        Customer.tenant_id == tenant.id, Customer.name == WALK_IN))) == done.customer_id
                    and (payload.rate is None or abs(payload.rate - done.exchange_rate) <= Decimal("0.0000005"))
                    and (payload.total is None or payload.total == totals(saved_lines, False, done.exchange_rate)["total"])
                    and payload.charge_vat == done.charge_vat
                    and same_rounding(done, payload)
                    and await same_payments(db, done, payload, receipts))
            if not same:
                raise HTTPException(409, f"Esta caja ya registró {label(done)} con otros datos. Revisa esa venta antes de cobrar de nuevo.")

            return quick_result(done, saved_lines, receipts)
    if any(line.unit_price is not None and line.unit_price.normalize().as_tuple().exponent < -4 for line in payload.lines):
        raise HTTPException(422, "El precio admite hasta 4 decimales.")
    if payload.payments is None and payload.method and (payload.method in USD_METHODS) != (payload.currency == "USD"):
        raise HTTPException(422, "La moneda no corresponde a la forma de pago.")
    if payload.customer_id:
        customer = await owned(db, Customer, payload.customer_id, tenant, "Cliente")
    else:
        customer = await db.scalar(select(Customer).where(Customer.tenant_id == tenant.id, Customer.name == WALK_IN))
        if customer is None:
            customer = Customer(tenant_id=tenant.id, name=WALK_IN)
            db.add(customer)
            await db.flush()
    await owned(db, Warehouse, payload.warehouse_id, tenant, "Almacén")
    financed = payload.provider_id is not None
    if financed:
        if not tenant.permits_financing:
            raise HTTPException(403, "Activa el complemento Ventas financiadas.")
        await owned(db, FinancingProvider, payload.provider_id, tenant, "Financiadora")
    products = {item.id: item for item in await db.scalars(select(Product).where(
        Product.tenant_id == tenant.id, Product.id.in_([line.product_id for line in payload.lines])))}
    if len(products) != len({line.product_id for line in payload.lines}):
        raise HTTPException(404, "Algún producto no existe.")
    inactive = [item.name for item in products.values() if not item.is_active]
    if inactive:
        raise HTTPException(422, f"{', '.join(inactive)} está desactivado. Quítalo de la venta.")
    today = business_today()
    bcv = await resolve_rate(db, "bcv", None, today)
    if payload.rate is not None and abs(payload.rate - bcv) > Decimal("0.0000005"):
        raise HTTPException(422, f"La tasa BCV cambió a {bcv:,.4f} Bs/USD. Revisa el monto en Bs y cobra de nuevo.")
    wholesale = tenant.has_dual_sales_channels and customer.price_list == "wholesale"
    document = SalesDocument(id=uuid4(), tenant_id=tenant.id, kind=DocumentKind.INVOICE, status=DocumentStatus.DRAFT, series=RETAIL_SERIES,
                             is_till=True, charge_vat=payload.charge_vat,
                             number=await next_number(db, tenant.id, DocumentKind.INVOICE, RETAIL_SERIES), customer_id=customer.id,
                             warehouse_id=payload.warehouse_id, doc_date=today, salesperson=clean_seller(payload.salesperson) or None,
                             rate_source="bcv", exchange_rate=bcv,
                             payment_method=PaymentMethod.FINANCED if financed else PaymentMethod.CREDIT,
                             provider_id=payload.provider_id, igtf_applies=False,
                             financing_terms=payload.financed_terms(),
                             client_ref=payload.attempt_id)
    db.add(document)
    await db.flush()
    db.add_all(SalesDocumentLine(
        document_id=document.id, position=index, product_id=line.product_id, description=products[line.product_id].name,
        quantity=line.quantity, discount_pct=line.discount_pct,
        tax_rate=products[line.product_id].tax_rate if payload.charge_vat else Decimal(0),
        unit_cost=products[line.product_id].unit_cost,
        unit_price=line.unit_price if line.unit_price is not None else
        (products[line.product_id].wholesale_price if wholesale and products[line.product_id].wholesale_price is not None
         else products[line.product_id].price)) for index, line in enumerate(payload.lines))
    await db.flush()
    try:
        # Antes de confirmar: confirmar ya guarda cuotas y cobros en Bs, que no deben desbordar sus columnas.
        lines = await lines_of(db, document.id)
        shown = totals(lines, False, document.exchange_rate)["total"]
        if shown >= TOTAL_LIMIT or shown * document.exchange_rate >= TOTAL_LIMIT:
            raise DocumentError("El total de la venta está fuera del rango permitido.")
        if payload.total is not None and payload.total != shown:
            raise DocumentError(f"El total cambió a {shown:,.2f} USD (IVA de algún producto actualizado). "
                                "Revisa la venta y, si es financiada, la orden de la financiadora antes de cobrar.")
        await confirm(db, document, check_credit=False)  # se cobra en el acto
        await db.flush()
        lines = await lines_of(db, document.id)
        down = None
        if financed:
            if payload.cash_rounding is not None:
                raise DocumentError("Las ventas financiadas no llevan redondeo de efectivo.")
            down = await db.scalar(select(FinancedInstallment).where(
                FinancedInstallment.sale_id == document.financed_sale_id, FinancedInstallment.number == 0))
            due = down.amount_usd if down else Decimal(0)
            document.cash_rounding, document.cash_rounding_bs, document.cash_rounding_step = Decimal(0), Decimal(0), None
            payments, document.igtf_base, _, _ = quick_payments(payload, due, document.exchange_rate)
        else:
            due = totals(lines, False, document.exchange_rate)["total"]
            if due == 0 and not payload.igtf and all(line.discount_pct == 100 for line in lines):
                # Bonificación explícita del 100 %: mueve inventario y queda saldada sin crear cobros.
                if payload.cash_rounding is not None or payload.payments or payload.method or payload.bank or payload.reference:
                    raise DocumentError("Una venta bonificada al 100 % no lleva cobros ni redondeo.")
                payments, document.igtf_base = [], None
            else:
                if due == 0 and not payload.igtf:
                    raise DocumentError("El precio de la venta no puede ser cero salvo que aplique un descuento del 100 %.")
                payments, document.igtf_base, document.cash_rounding, document.cash_rounding_bs = quick_payments(
                    payload, due, document.exchange_rate)
                document.cash_rounding_step = payload.cash_rounding
        document.igtf_applies = payload.igtf
        await db.flush()
        receipts = []
        for index, (part, applied) in enumerate(payments):
            if financed:
                account = await require_account(db, tenant.id, part.currency, part.method, part.bank)
                if index == 0:
                    down.paid_date, down.paid_bs = today, down.amount_bs
                    down.currency, down.paid_amount = part.currency, part.amount
                    down.account_id = account and account.id
                    down.payment_method, down.bank, down.reference = part.method, part.bank, part.reference
                else:
                    db.add(FinancedInstallmentPart(installment_id=down.id, currency=part.currency, amount=part.amount,
                                                   amount_usd=applied, payment_method=part.method, bank=part.bank,
                                                   reference=part.reference, account_id=account and account.id))
            else:
                account = (await require_account(db, tenant.id, part.currency, part.method, part.bank)
                           if payload.payments is not None else None)
                receipts.append(await register_payment(
                    db, tenant.id, customer.id, today, today, part.currency, part.amount, document.exchange_rate,
                    part.method, part.reference, notes=till_note(document), bank=part.bank, account_id=account and account.id,
                    allocations=[(document.id, applied)], source_document_id=document.id, till_usd=applied))
                await db.flush()
        if not financed:
            document.payment_method = PaymentMethod.CASH
    except DocumentError as error:
        await db.rollback()
        raise HTTPException(422, str(error)) from None
    await db.commit()
    return quick_result(document, lines, receipts)
