"""Compras a proveedores y cuentas por pagar: catálogo, facturas de compra, pagos y aplicaciones de anticipos."""
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Identity, TenantScoped, enum_column
from app.models.financing import RATE
from app.models.operations import DocumentStatus, PaymentMethod, PCT
from app.models.unified import MONEY


class Supplier(Identity, TenantScoped, Base):
    __tablename__ = "suppliers"
    __table_args__ = (sa.UniqueConstraint("tenant_id", "name_key"),)

    name: Mapped[str] = mapped_column(sa.String(200))
    name_key: Mapped[str] = mapped_column(sa.String(200))
    tax_id: Mapped[str | None] = mapped_column(sa.String(30))
    phone: Mapped[str | None] = mapped_column(sa.String(40))
    email: Mapped[str | None] = mapped_column(sa.String(200))
    address: Mapped[str | None] = mapped_column(sa.String(300))
    contact_name: Mapped[str | None] = mapped_column(sa.String(120))
    credit_days: Mapped[int] = mapped_column(server_default="0")
    notes: Mapped[str | None] = mapped_column(sa.String(1000))
    is_active: Mapped[bool] = mapped_column(server_default=sa.true())


class Purchase(Identity, TenantScoped, Base):
    __tablename__ = "purchases"
    __table_args__ = (
        sa.UniqueConstraint("tenant_id", "number"),
        sa.CheckConstraint("payment_method IN ('cash', 'credit')", name="payment_method_purchase"),
    )

    number: Mapped[int]
    status: Mapped[DocumentStatus] = mapped_column(
        sa.Enum(DocumentStatus, name="document_status", create_type=False,
                values_callable=lambda items: [item.value for item in items]),
        server_default="draft")
    supplier_id: Mapped[UUID] = mapped_column(sa.ForeignKey("suppliers.id", ondelete="RESTRICT"))
    warehouse_id: Mapped[UUID] = mapped_column(sa.ForeignKey("warehouses.id", ondelete="RESTRICT"))
    doc_date: Mapped[date]
    due_date: Mapped[date | None]
    supplier_ref: Mapped[str | None] = mapped_column(sa.String(80))
    rate_source: Mapped[str] = mapped_column(sa.String(10), server_default="bcv")
    exchange_rate: Mapped[Decimal] = mapped_column(RATE)
    payment_method: Mapped[PaymentMethod] = mapped_column(
        sa.Enum(PaymentMethod, name="payment_method", create_type=False,
                values_callable=lambda items: [item.value for item in items]),
        server_default="credit")
    payment_currency: Mapped[str] = mapped_column(sa.String(3), server_default="USD")
    notes: Mapped[str | None] = mapped_column(sa.String(1000))
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), server_default=sa.func.now())


class PurchaseLine(Identity, Base):
    __tablename__ = "purchase_lines"

    purchase_id: Mapped[UUID] = mapped_column(sa.ForeignKey("purchases.id", ondelete="CASCADE"), index=True)
    position: Mapped[int]
    product_id: Mapped[UUID] = mapped_column(sa.ForeignKey("products.id", ondelete="RESTRICT"))
    description: Mapped[str] = mapped_column(sa.String(200))
    quantity: Mapped[Decimal] = mapped_column(MONEY)
    unit_price: Mapped[Decimal] = mapped_column(MONEY)
    tax_rate: Mapped[Decimal] = mapped_column(PCT)


class SupplierPayment(Identity, TenantScoped, Base):
    __tablename__ = "supplier_payments"
    __table_args__ = (
        sa.UniqueConstraint("tenant_id", "number"),
        sa.UniqueConstraint("tenant_id", "attempt_id"),
        sa.Index("ix_supplier_payments_tenant_supplier", "tenant_id", "supplier_id"),
    )

    number: Mapped[int]
    supplier_id: Mapped[UUID] = mapped_column(sa.ForeignKey("suppliers.id", ondelete="RESTRICT"))
    paid_date: Mapped[date]
    currency: Mapped[str] = mapped_column(sa.String(3))
    amount: Mapped[Decimal] = mapped_column(MONEY)
    exchange_rate: Mapped[Decimal] = mapped_column(RATE)
    amount_usd: Mapped[Decimal] = mapped_column(MONEY)
    method: Mapped[str] = mapped_column(sa.String(40))
    reference: Mapped[str | None] = mapped_column(sa.String(80))
    bank: Mapped[str | None] = mapped_column(sa.String(80))
    notes: Mapped[str | None] = mapped_column(sa.String(500))
    is_cancelled: Mapped[bool] = mapped_column(server_default=sa.false())
    source_purchase_id: Mapped[UUID | None] = mapped_column(sa.ForeignKey("purchases.id", ondelete="SET NULL"))
    account_id: Mapped[UUID | None] = mapped_column(sa.ForeignKey("cash_accounts.id", ondelete="RESTRICT"), index=True)
    attempt_id: Mapped[str | None] = mapped_column(sa.String(64))
    attempt_payload: Mapped[dict | None] = mapped_column(JSONB)
    version: Mapped[int] = mapped_column(server_default="1")
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), server_default=sa.func.now())
    updated_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))


class SupplierPaymentAllocation(Base):
    __tablename__ = "supplier_payment_allocations"

    payment_id: Mapped[UUID] = mapped_column(sa.ForeignKey("supplier_payments.id", ondelete="CASCADE"), primary_key=True)
    purchase_id: Mapped[UUID] = mapped_column(sa.ForeignKey("purchases.id", ondelete="RESTRICT"), primary_key=True, index=True)
    amount_usd: Mapped[Decimal] = mapped_column(MONEY)


class SupplierPaymentApplication(Identity, TenantScoped, Base):
    __tablename__ = "supplier_payment_applications"
    __table_args__ = (sa.UniqueConstraint("tenant_id", "attempt_id"),)

    payment_id: Mapped[UUID] = mapped_column(sa.ForeignKey("supplier_payments.id", ondelete="CASCADE"))
    purchase_id: Mapped[UUID] = mapped_column(sa.ForeignKey("purchases.id", ondelete="RESTRICT"))
    amount_usd: Mapped[Decimal] = mapped_column(MONEY)
    attempt_id: Mapped[str] = mapped_column(sa.String(64))
    payload: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), server_default=sa.func.now())
