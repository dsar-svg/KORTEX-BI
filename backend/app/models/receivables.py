"""Cuentas por cobrar: cobros de clientes y su aplicación a notas de entrega."""
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Identity, TenantScoped
from app.models.financing import RATE
from app.models.unified import MONEY


class Payment(Identity, TenantScoped, Base):
    __tablename__ = "payments"
    __table_args__ = (sa.UniqueConstraint("tenant_id", "number"), sa.Index("ix_payments_tenant_customer", "tenant_id", "customer_id"))

    number: Mapped[int]
    customer_id: Mapped[UUID] = mapped_column(sa.ForeignKey("customers.id", ondelete="RESTRICT"))
    paid_date: Mapped[date]
    currency: Mapped[str] = mapped_column(sa.String(3))  # USD o VES
    amount: Mapped[Decimal] = mapped_column(MONEY)  # en la moneda recibida
    exchange_rate: Mapped[Decimal] = mapped_column(RATE)
    amount_usd: Mapped[Decimal] = mapped_column(MONEY)
    method: Mapped[str] = mapped_column(sa.String(40))
    reference: Mapped[str | None] = mapped_column(sa.String(80))
    bank: Mapped[str | None] = mapped_column(sa.String(80))  # banco o cuenta donde entró el dinero
    notes: Mapped[str | None] = mapped_column(sa.String(500))
    is_cancelled: Mapped[bool] = mapped_column(server_default=sa.false())
    # Cobro automático (contado o venta rápida): se anula con su nota. No se puede editar desde la API.
    source_document_id: Mapped[UUID | None] = mapped_column(sa.ForeignKey("sales_documents.id", ondelete="SET NULL"))
    account_id: Mapped[UUID | None] = mapped_column(sa.ForeignKey("cash_accounts.id", ondelete="RESTRICT"), index=True)
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), server_default=sa.func.now())
    updated_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))


class PaymentAllocation(Base):
    __tablename__ = "payment_allocations"

    payment_id: Mapped[UUID] = mapped_column(sa.ForeignKey("payments.id", ondelete="CASCADE"), primary_key=True)
    document_id: Mapped[UUID] = mapped_column(sa.ForeignKey("sales_documents.id", ondelete="RESTRICT"), primary_key=True, index=True)
    amount_usd: Mapped[Decimal] = mapped_column(MONEY)


class PaymentAttachment(Base):
    """Comprobante del cobro (imagen o PDF). Se guarda en la base: son pocos y pequeños."""
    __tablename__ = "payment_attachments"

    payment_id: Mapped[UUID] = mapped_column(sa.ForeignKey("payments.id", ondelete="CASCADE"), primary_key=True)
    filename: Mapped[str] = mapped_column(sa.String(200))
    content_type: Mapped[str] = mapped_column(sa.String(80))
    content: Mapped[bytes] = mapped_column(sa.LargeBinary)
    uploaded_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), server_default=sa.func.now())
