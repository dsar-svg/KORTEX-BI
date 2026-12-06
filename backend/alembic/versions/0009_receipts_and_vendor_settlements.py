"""Abonos diarios de facturas y liquidaciones de proveedores."""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "invoice_receipts",
        sa.Column("tenant_id", sa.Uuid(), primary_key=True),
        sa.Column("invoice_id", sa.Uuid(), primary_key=True),
        sa.Column("paid_date", sa.Date(), primary_key=True),
        sa.Column("amount", sa.Numeric(20, 4), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "invoice_id"], ["unified_invoices.tenant_id", "unified_invoices.id"], ondelete="CASCADE",
        ),
    )
    op.create_table(
        "vendor_settlements",
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("erp_company_id", sa.Integer(), primary_key=True),
        sa.Column("external_id", sa.String(120), primary_key=True),
        sa.Column("invoice_date", sa.Date(), nullable=False),
        sa.Column("paid_date", sa.Date(), nullable=False),
    )


def downgrade():
    op.drop_table("vendor_settlements")
    op.drop_table("invoice_receipts")
