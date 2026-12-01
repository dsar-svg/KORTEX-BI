from datetime import date
from decimal import Decimal
from enum import StrEnum
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Identity, TenantScoped, enum_column

MONEY = sa.Numeric(20, 4)
QUANTITY = sa.Numeric(20, 6)


class InvoiceStatus(StrEnum):
    PAID = "paid"
    OPEN = "open"
    OVERDUE = "overdue"


class UnifiedProduct(Identity, TenantScoped, Base):
    __tablename__ = "unified_products"
    __table_args__ = (
        sa.UniqueConstraint("tenant_id", "external_id"),
        sa.UniqueConstraint("tenant_id", "id"),
    )

    external_id: Mapped[str] = mapped_column(sa.String(128))
    erp_company_id: Mapped[int] = mapped_column(server_default="0")
    sku: Mapped[str] = mapped_column(sa.String(128))
    name: Mapped[str] = mapped_column(sa.String(320))
    category: Mapped[str] = mapped_column(sa.String(240))
    cost_price: Mapped[Decimal] = mapped_column(MONEY)
    sale_price: Mapped[Decimal] = mapped_column(MONEY)
    current_stock: Mapped[Decimal] = mapped_column(QUANTITY)
    last_sale_date: Mapped[date | None]


class UnifiedInvoice(Identity, TenantScoped, Base):
    __tablename__ = "unified_invoices"
    __table_args__ = (
        sa.UniqueConstraint("tenant_id", "external_id"),
        sa.UniqueConstraint("tenant_id", "id"),
        sa.Index("ix_invoice_tenant_period", "tenant_id", "invoice_date"),
        sa.Index("ix_invoice_tenant_salesperson", "tenant_id", "salesperson_name", "invoice_date"),
        sa.Index("ix_invoice_tenant_warehouse", "tenant_id", "warehouse_name", "invoice_date"),
        sa.Index("ix_invoice_tenant_channel", "tenant_id", "sales_channel", "invoice_date"),
        sa.Index("ix_invoice_tenant_company_period", "tenant_id", "erp_company_id", "invoice_date"),
        sa.CheckConstraint("sales_channel IN ('wholesale', 'retail')", name="sales_channel"),
    )

    external_id: Mapped[str] = mapped_column(sa.String(128))
    erp_company_id: Mapped[int] = mapped_column(server_default="0")
    erp_partner_id: Mapped[int | None]
    erp_commercial_partner_id: Mapped[int | None]
    erp_salesperson_partner_id: Mapped[int | None]
    invoice_number: Mapped[str] = mapped_column(sa.String(128))
    customer_name: Mapped[str] = mapped_column(sa.String(320))
    salesperson_name: Mapped[str | None] = mapped_column(sa.String(240))
    warehouse_name: Mapped[str | None] = mapped_column(sa.String(240))
    sales_channel: Mapped[str | None] = mapped_column(sa.String(12))
    invoice_date: Mapped[date]
    due_date: Mapped[date]
    total_amount: Mapped[Decimal] = mapped_column(MONEY)
    amount_due: Mapped[Decimal] = mapped_column(MONEY)
    total_margin: Mapped[Decimal] = mapped_column(MONEY)
    status: Mapped[InvoiceStatus] = mapped_column(enum_column(InvoiceStatus, "invoice_status"))


class UnifiedInvoiceLine(Identity, TenantScoped, Base):
    __tablename__ = "unified_invoice_lines"
    __table_args__ = (
        sa.ForeignKeyConstraint(
            ["tenant_id", "invoice_id"], ["unified_invoices.tenant_id", "unified_invoices.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["tenant_id", "product_id"], ["unified_products.tenant_id", "unified_products.id"]),
        sa.Index("ix_invoice_line_tenant_invoice", "tenant_id", "invoice_id"),
        sa.Index("ix_invoice_line_tenant_product", "tenant_id", "product_id"),
    )

    invoice_id: Mapped[UUID]
    product_id: Mapped[UUID | None]
    quantity: Mapped[Decimal] = mapped_column(QUANTITY)
    unit_price: Mapped[Decimal] = mapped_column(MONEY)
    unit_cost: Mapped[Decimal] = mapped_column(MONEY)
    subtotal: Mapped[Decimal] = mapped_column(MONEY)
    line_margin: Mapped[Decimal] = mapped_column(MONEY)


class WarehouseStock(TenantScoped, Base):
    __tablename__ = "warehouse_stock"
    __table_args__ = (
        sa.ForeignKeyConstraint(
            ["tenant_id", "product_id"], ["unified_products.tenant_id", "unified_products.id"], ondelete="CASCADE"
        ),
        sa.Index("ix_warehouse_stock_scope", "tenant_id", "warehouse_name"),
    )

    tenant_id: Mapped[UUID] = mapped_column(sa.ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True)
    product_id: Mapped[UUID] = mapped_column(primary_key=True)
    warehouse_name: Mapped[str] = mapped_column(sa.String(240), primary_key=True)
    erp_company_id: Mapped[int] = mapped_column(server_default="0")
    available: Mapped[Decimal] = mapped_column(QUANTITY)
