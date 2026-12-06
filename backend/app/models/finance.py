from datetime import date
from decimal import Decimal
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base
from app.models.unified import MONEY


class FinancePosition(Base):
    __tablename__ = "finance_positions"

    tenant_id: Mapped[UUID] = mapped_column(sa.ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True)
    erp_company_id: Mapped[int] = mapped_column(primary_key=True, server_default="0")
    cash_balance: Mapped[Decimal | None] = mapped_column(MONEY)
    payables_available: Mapped[bool]


class FinancePayable(Base):
    __tablename__ = "finance_payables"

    tenant_id: Mapped[UUID] = mapped_column(sa.ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True)
    erp_company_id: Mapped[int] = mapped_column(primary_key=True, server_default="0")
    due_date: Mapped[date] = mapped_column(primary_key=True)
    amount_due: Mapped[Decimal] = mapped_column(MONEY)


class InvoiceSettlement(Base):
    __tablename__ = "invoice_settlements"
    __table_args__ = (sa.ForeignKeyConstraint(
        ["tenant_id", "invoice_id"], ["unified_invoices.tenant_id", "unified_invoices.id"], ondelete="CASCADE",
    ),)

    tenant_id: Mapped[UUID] = mapped_column(primary_key=True)
    invoice_id: Mapped[UUID] = mapped_column(primary_key=True)
    paid_date: Mapped[date]


class InvoiceReceipt(Base):
    __tablename__ = "invoice_receipts"
    __table_args__ = (sa.ForeignKeyConstraint(
        ["tenant_id", "invoice_id"], ["unified_invoices.tenant_id", "unified_invoices.id"], ondelete="CASCADE",
    ),)

    tenant_id: Mapped[UUID] = mapped_column(primary_key=True)
    invoice_id: Mapped[UUID] = mapped_column(primary_key=True)
    paid_date: Mapped[date] = mapped_column(primary_key=True)
    amount: Mapped[Decimal] = mapped_column(MONEY)


class VendorSettlement(Base):
    __tablename__ = "vendor_settlements"

    tenant_id: Mapped[UUID] = mapped_column(sa.ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True)
    erp_company_id: Mapped[int] = mapped_column(primary_key=True)
    external_id: Mapped[str] = mapped_column(sa.String(120), primary_key=True)
    invoice_date: Mapped[date]
    paid_date: Mapped[date]
