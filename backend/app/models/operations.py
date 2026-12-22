"""Sistema propio: productos, almacenes, clientes y documentos de venta (cotización, pedido, nota de salida y nota de entrega)."""
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Identity, TenantScoped, enum_column
from app.models.financing import RATE
from app.models.unified import MONEY

PCT = sa.Numeric(6, 3)


class DocumentKind(StrEnum):
    QUOTE = "quote"
    ORDER = "order"
    DISPATCH = "dispatch"
    INVOICE = "invoice"


class DocumentStatus(StrEnum):
    DRAFT = "draft"
    CONFIRMED = "confirmed"
    CANCELLED = "cancelled"


class PaymentMethod(StrEnum):
    CASH = "cash"
    CREDIT = "credit"
    FINANCED = "financed"


class Warehouse(Identity, TenantScoped, Base):
    __tablename__ = "warehouses"
    __table_args__ = (sa.UniqueConstraint("tenant_id", "name"),)

    name: Mapped[str] = mapped_column(sa.String(120))
    channel: Mapped[str] = mapped_column(sa.String(10), server_default="wholesale")  # wholesale | retail


class Product(Identity, TenantScoped, Base):
    __tablename__ = "products"
    __table_args__ = (sa.UniqueConstraint("tenant_id", "sku"),)

    sku: Mapped[str] = mapped_column(sa.String(80))
    name: Mapped[str] = mapped_column(sa.String(200))
    category: Mapped[str] = mapped_column(sa.String(120), server_default="Sin categoría")
    unit_cost: Mapped[Decimal] = mapped_column(MONEY, server_default="0")
    price: Mapped[Decimal] = mapped_column(MONEY, server_default="0")  # precio al detal
    wholesale_price: Mapped[Decimal | None] = mapped_column(MONEY)  # vacío: se usa el precio al detal
    tax_rate: Mapped[Decimal] = mapped_column(PCT, server_default="16")
    is_active: Mapped[bool] = mapped_column(server_default=sa.true())
    min_stock: Mapped[Decimal | None] = mapped_column(MONEY)  # aviso de reposición; vacío = sin aviso


class Stock(Base):
    __tablename__ = "stock"

    product_id: Mapped[UUID] = mapped_column(sa.ForeignKey("products.id", ondelete="CASCADE"), primary_key=True)
    warehouse_id: Mapped[UUID] = mapped_column(sa.ForeignKey("warehouses.id", ondelete="CASCADE"), primary_key=True)
    quantity: Mapped[Decimal] = mapped_column(MONEY, server_default="0")


class StockMove(Identity, TenantScoped, Base):
    __tablename__ = "stock_moves"

    product_id: Mapped[UUID] = mapped_column(sa.ForeignKey("products.id", ondelete="CASCADE"), index=True)
    warehouse_id: Mapped[UUID] = mapped_column(sa.ForeignKey("warehouses.id", ondelete="CASCADE"))
    quantity: Mapped[Decimal] = mapped_column(MONEY)
    unit_cost: Mapped[Decimal] = mapped_column(MONEY)
    kind: Mapped[str] = mapped_column(sa.String(20))  # import, entry, adjustment, dispatch, purchase, return, transfer
    document_id: Mapped[UUID | None] = mapped_column(sa.ForeignKey("sales_documents.id", ondelete="SET NULL"))
    purchase_id: Mapped[UUID | None] = mapped_column(sa.ForeignKey("purchases.id", ondelete="SET NULL"), index=True)
    note: Mapped[str | None] = mapped_column(sa.String(240))
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), server_default=sa.func.now())


class Customer(Identity, TenantScoped, Base):
    __tablename__ = "customers"
    __table_args__ = (sa.UniqueConstraint("tenant_id", "name"),)

    name: Mapped[str] = mapped_column(sa.String(200))
    tax_id: Mapped[str | None] = mapped_column(sa.String(30))
    phone: Mapped[str | None] = mapped_column(sa.String(40))
    email: Mapped[str | None] = mapped_column(sa.String(200))
    address: Mapped[str | None] = mapped_column(sa.String(300))
    price_list: Mapped[str] = mapped_column(sa.String(10), server_default="retail")  # retail | wholesale
    contact_name: Mapped[str | None] = mapped_column(sa.String(120))
    credit_limit: Mapped[Decimal | None] = mapped_column(MONEY)  # en USD; vacío = sin límite
    credit_days: Mapped[int] = mapped_column(server_default="0")
    notes: Mapped[str | None] = mapped_column(sa.String(1000))
    is_active: Mapped[bool] = mapped_column(server_default=sa.true())


class SalesDocument(Identity, TenantScoped, Base):
    __tablename__ = "sales_documents"
    __table_args__ = (
        sa.UniqueConstraint("tenant_id", "kind", "series", "number"),
        sa.UniqueConstraint("tenant_id", "client_ref"),
        sa.CheckConstraint("igtf_base >= 0", name="igtf_base_nonnegative"),
    )

    kind: Mapped[DocumentKind] = mapped_column(enum_column(DocumentKind, "document_kind"))
    series: Mapped[str] = mapped_column(sa.String(4), server_default="")  # vacío: el prefijo del tipo; VD: venta de caja
    is_till: Mapped[bool] = mapped_column(server_default=sa.false())  # hecha en Venta rápida, aunque conserve un número NE
    charge_vat: Mapped[bool] = mapped_column(server_default=sa.true())  # lo que eligió la caja; un reintento debe coincidir
    number: Mapped[int]
    status: Mapped[DocumentStatus] = mapped_column(enum_column(DocumentStatus, "document_status"), server_default="draft")
    customer_id: Mapped[UUID] = mapped_column(sa.ForeignKey("customers.id", ondelete="RESTRICT"))
    warehouse_id: Mapped[UUID] = mapped_column(sa.ForeignKey("warehouses.id", ondelete="RESTRICT"))
    source_id: Mapped[UUID | None] = mapped_column(sa.ForeignKey("sales_documents.id", ondelete="SET NULL"))
    doc_date: Mapped[date]
    cancellation_date: Mapped[date | None]
    due_date: Mapped[date | None]
    salesperson: Mapped[str | None] = mapped_column(sa.String(120))
    rate_source: Mapped[str] = mapped_column(sa.String(10), server_default="bcv")  # bcv o custom
    exchange_rate: Mapped[Decimal] = mapped_column(RATE)
    payment_method: Mapped[PaymentMethod] = mapped_column(enum_column(PaymentMethod, "payment_method"), server_default="cash")
    provider_id: Mapped[UUID | None] = mapped_column(sa.ForeignKey("financing_providers.id", ondelete="RESTRICT"))
    # Condiciones que aprobó la financiadora: {"level", "down_payment" (USD), "installments", "provider_ref"}
    financing_terms: Mapped[dict | None] = mapped_column(JSONB)
    igtf_applies: Mapped[bool] = mapped_column(server_default=sa.false())
    igtf_base: Mapped[Decimal | None] = mapped_column(MONEY)  # USD gravados; nulo usa el total
    # Ajuste firmado por redondeo de efectivo (en USD y en Bs): no altera la base del IVA ni del IGTF.
    cash_rounding: Mapped[Decimal] = mapped_column(MONEY, server_default="0")
    cash_rounding_bs: Mapped[Decimal] = mapped_column(MONEY, server_default="0")
    cash_rounding_step: Mapped[Decimal | None] = mapped_column(sa.Numeric(10, 2))
    is_fiscal: Mapped[bool] = mapped_column(server_default=sa.false())
    financed_sale_id: Mapped[UUID | None] = mapped_column(sa.ForeignKey("financed_sales.id", ondelete="SET NULL"))
    notes: Mapped[str | None] = mapped_column(sa.String(1000))
    opening_ref: Mapped[str | None] = mapped_column(sa.String(300))  # saldo inicial migrado: documento de origen
    client_ref: Mapped[str | None] = mapped_column(sa.String(64))  # intento de venta rápida: un reintento devuelve la misma venta
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), server_default=sa.func.now())
    confirmed_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    cancelled_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))


class SalesDocumentLine(Identity, Base):
    __tablename__ = "sales_document_lines"

    document_id: Mapped[UUID] = mapped_column(sa.ForeignKey("sales_documents.id", ondelete="CASCADE"), index=True)
    position: Mapped[int]
    product_id: Mapped[UUID] = mapped_column(sa.ForeignKey("products.id", ondelete="RESTRICT"))
    description: Mapped[str] = mapped_column(sa.String(200))
    quantity: Mapped[Decimal] = mapped_column(MONEY)
    unit_price: Mapped[Decimal] = mapped_column(MONEY)
    discount_pct: Mapped[Decimal] = mapped_column(PCT, server_default="0")
    tax_rate: Mapped[Decimal] = mapped_column(PCT)
    unit_cost: Mapped[Decimal] = mapped_column(MONEY)
    commission_has_plan: Mapped[bool | None]
    commission_plan_id: Mapped[UUID | None] = mapped_column(sa.ForeignKey("commission_plans.id", ondelete="SET NULL"), index=True)
    commission_margin_pct: Mapped[Decimal | None] = mapped_column(sa.Numeric())
    commission_pct: Mapped[Decimal | None] = mapped_column(PCT)
    commission_net: Mapped[Decimal | None] = mapped_column(sa.Numeric())
    commission_profit: Mapped[Decimal | None] = mapped_column(sa.Numeric())
    commission_amount: Mapped[Decimal | None] = mapped_column(sa.Numeric())
    source_line_id: Mapped[UUID | None] = mapped_column(sa.ForeignKey("sales_document_lines.id", ondelete="SET NULL"), index=True)


class InventoryLayer(Identity, TenantScoped, Base):
    __tablename__ = "inventory_layers"

    product_id: Mapped[UUID] = mapped_column(sa.ForeignKey("products.id", ondelete="CASCADE"), index=True)
    warehouse_id: Mapped[UUID] = mapped_column(sa.ForeignKey("warehouses.id", ondelete="CASCADE"))
    purchase_id: Mapped[UUID | None] = mapped_column(sa.ForeignKey("purchases.id", ondelete="SET NULL"), index=True)
    return_id: Mapped[UUID | None] = mapped_column(sa.ForeignKey("returns.id", ondelete="SET NULL"), index=True)
    move_id: Mapped[UUID | None] = mapped_column(sa.ForeignKey("stock_moves.id", ondelete="SET NULL"), index=True)
    quantity_in: Mapped[Decimal] = mapped_column(MONEY)
    remaining: Mapped[Decimal] = mapped_column(MONEY)
    unit_cost: Mapped[Decimal] = mapped_column(MONEY)
    seq: Mapped[int] = mapped_column(sa.BigInteger)
    is_baseline: Mapped[bool] = mapped_column(server_default=sa.false())
    active: Mapped[bool] = mapped_column(server_default=sa.true())
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), server_default=sa.func.now())


class InventoryLayerConsumption(Base):
    __tablename__ = "inventory_layer_consumptions"

    layer_id: Mapped[UUID] = mapped_column(sa.ForeignKey("inventory_layers.id", ondelete="RESTRICT"), primary_key=True)
    move_id: Mapped[UUID] = mapped_column(sa.ForeignKey("stock_moves.id", ondelete="CASCADE"), primary_key=True)
    quantity: Mapped[Decimal] = mapped_column(MONEY)
    unit_cost: Mapped[Decimal] = mapped_column(MONEY)
