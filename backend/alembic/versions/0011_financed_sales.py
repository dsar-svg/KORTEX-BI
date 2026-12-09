"""Ventas financiadas, cuotas en Bs y tasas de cambio diarias."""

import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None

MONEY = sa.Numeric(20, 4)
RATE = sa.Numeric(20, 6)
PCT = sa.Numeric(6, 3)


def upgrade():
    op.create_table(
        "exchange_rates",
        sa.Column("source", sa.String(20), primary_key=True),
        sa.Column("rate_date", sa.Date(), primary_key=True),
        sa.Column("rate", RATE, nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_table(
        "financing_providers",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("commission_pct", PCT, server_default="0", nullable=False),
        sa.Column("down_payment_pct", PCT, server_default="0", nullable=False),
        sa.Column("installments", sa.Integer(), server_default="3", nullable=False),
        sa.Column("interval_days", sa.Integer(), server_default="14", nullable=False),
        sa.UniqueConstraint("tenant_id", "name", name="uq_financing_providers_tenant_id_name"),
    )
    op.create_table(
        "financed_sales",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("provider_id", sa.Uuid(), sa.ForeignKey("financing_providers.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("reference", sa.String(80)),
        sa.Column("customer_name", sa.String(200), nullable=False),
        sa.Column("sale_date", sa.Date(), nullable=False),
        sa.Column("commission_pct", PCT, nullable=False),
        sa.Column("base_rate", RATE, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_financed_sales_tenant_date", "financed_sales", ["tenant_id", "sale_date"])
    op.create_table(
        "financed_sale_lines",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("sale_id", sa.Uuid(), sa.ForeignKey("financed_sales.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("sku", sa.String(80)),
        sa.Column("product_name", sa.String(200), nullable=False),
        sa.Column("quantity", MONEY, nullable=False),
        sa.Column("unit_price", MONEY, nullable=False),
        sa.Column("unit_cost", MONEY, nullable=False),
    )
    op.create_table(
        "financed_installments",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("sale_id", sa.Uuid(), sa.ForeignKey("financed_sales.id", ondelete="CASCADE"), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("amount_bs", MONEY, nullable=False),
        sa.Column("paid_date", sa.Date()),
        sa.Column("paid_bs", MONEY),
        sa.UniqueConstraint("sale_id", "number", name="uq_financed_installments_sale_id_number"),
    )


def downgrade():
    for table in ("financed_installments", "financed_sale_lines", "financed_sales", "financing_providers", "exchange_rates"):
        op.drop_table(table)
