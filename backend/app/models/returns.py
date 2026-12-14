"""Devoluciones de clientes: notas de crédito parciales sobre notas de entrega confirmadas."""
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Identity, TenantScoped, enum_column
from app.models.financing import RATE
from app.models.operations import DocumentStatus, PCT
from app.models.unified import MONEY


class Return(Identity, TenantScoped, Base):
    __tablename__ = "returns"
    __table_args__ = (sa.UniqueConstraint("tenant_id", "number"), sa.UniqueConstraint("tenant_id", "attempt_id"),
                      sa.Index("ix_returns_tenant_invoice", "tenant_id", "invoice_id"))

    number: Mapped[int]
    status: Mapped[DocumentStatus] = mapped_column(
        sa.Enum(DocumentStatus, name="document_status", create_type=False,
                values_callable=lambda items: [item.value for item in items]),
        server_default="confirmed")
    invoice_id: Mapped[UUID] = mapped_column(sa.ForeignKey("sales_documents.id", ondelete="RESTRICT"))
    customer_id: Mapped[UUID] = mapped_column(sa.ForeignKey("customers.id", ondelete="RESTRICT"))
    warehouse_id: Mapped[UUID] = mapped_column(sa.ForeignKey("warehouses.id", ondelete="RESTRICT"))
    doc_date: Mapped[date]
    cancellation_date: Mapped[date | None]
    exchange_rate: Mapped[Decimal] = mapped_column(RATE)
    subtotal: Mapped[Decimal] = mapped_column(MONEY, server_default="0")
    tax: Mapped[Decimal] = mapped_column(MONEY, server_default="0")
    igtf: Mapped[Decimal] = mapped_column(MONEY, server_default="0")
    total: Mapped[Decimal] = mapped_column(MONEY, server_default="0")
    credit_amount: Mapped[Decimal] = mapped_column(MONEY, server_default="0")  # sobrepago que esta devolución dejó a favor del cliente
    # credit: el sobrepago queda a favor del cliente (aplicable a otras notas); cash: sale de una cuenta
    refund_method: Mapped[str] = mapped_column(sa.String(10), server_default="credit")
    account_id: Mapped[UUID | None] = mapped_column(sa.ForeignKey("cash_accounts.id", ondelete="RESTRICT"))
    refund_currency: Mapped[str | None] = mapped_column(sa.String(3))
    refund_amount: Mapped[Decimal] = mapped_column(MONEY, server_default="0")
    refund_rate: Mapped[Decimal | None] = mapped_column(RATE)
    refunded_usd: Mapped[Decimal] = mapped_column(MONEY, server_default="0")  # parte del saldo a favor que ya salió en caja
    notes: Mapped[str | None] = mapped_column(sa.String(1000))
    attempt_id: Mapped[str | None] = mapped_column(sa.String(64))  # un reintento tras perder la respuesta no duplica
    attempt_payload: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), server_default=sa.func.now())
    cancelled_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    cancel_order: Mapped[Decimal | None] = mapped_column(sa.Numeric(20, 1))  # NC n + 0,5: queda entre las altas n y n+1


class ReturnLine(Identity, Base):
    __tablename__ = "return_lines"
    __table_args__ = (sa.Index("ix_return_lines_return_id", "return_id"),)

    return_id: Mapped[UUID] = mapped_column(sa.ForeignKey("returns.id", ondelete="CASCADE"))
    position: Mapped[int]
    source_line_id: Mapped[UUID] = mapped_column(sa.ForeignKey("sales_document_lines.id", ondelete="RESTRICT"))
    product_id: Mapped[UUID] = mapped_column(sa.ForeignKey("products.id", ondelete="RESTRICT"))
    description: Mapped[str] = mapped_column(sa.String(200))
    quantity: Mapped[Decimal] = mapped_column(MONEY)
    unit_price: Mapped[Decimal] = mapped_column(MONEY)
    discount_pct: Mapped[Decimal] = mapped_column(PCT, server_default="0")
    tax_rate: Mapped[Decimal] = mapped_column(PCT)
    unit_cost: Mapped[Decimal] = mapped_column(MONEY)
    commission_has_plan: Mapped[bool | None]
    commission_margin_pct: Mapped[Decimal | None] = mapped_column(sa.Numeric())
    commission_pct: Mapped[Decimal | None] = mapped_column(PCT)
    commission_net: Mapped[Decimal | None] = mapped_column(sa.Numeric())
    commission_profit: Mapped[Decimal | None] = mapped_column(sa.Numeric())
    commission_amount: Mapped[Decimal | None] = mapped_column(sa.Numeric())


class ReturnAllocation(Base):
    """Crédito de una devolución aplicado a otra nota por cobrar del mismo cliente."""
    __tablename__ = "return_allocations"

    return_id: Mapped[UUID] = mapped_column(sa.ForeignKey("returns.id", ondelete="CASCADE"), primary_key=True)
    document_id: Mapped[UUID] = mapped_column(sa.ForeignKey("sales_documents.id", ondelete="RESTRICT"), primary_key=True, index=True)
    amount_usd: Mapped[Decimal] = mapped_column(MONEY)
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), server_default=sa.func.now())


class ReturnAttempt(Identity, TenantScoped, Base):
    """Registro durable de intentos (creación o aplicación): sobrevive a nuevas aplicaciones y a desaplicaciones."""
    __tablename__ = "return_attempts"
    __table_args__ = (sa.UniqueConstraint("tenant_id", "attempt_id"),)

    attempt_id: Mapped[str] = mapped_column(sa.String(64))
    payload: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), server_default=sa.func.now())
