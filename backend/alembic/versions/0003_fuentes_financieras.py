"""Posición de caja, vencimientos de proveedores y conciliaciones de facturas."""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "finance_positions",
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("cash_balance", sa.Numeric(20, 4)),
        sa.Column("payables_available", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_finance_positions_tenant_id_tenants", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("tenant_id", name="pk_finance_positions"),
    )
    op.create_table(
        "finance_payables",
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("amount_due", sa.Numeric(20, 4), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_finance_payables_tenant_id_tenants", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("tenant_id", "due_date", name="pk_finance_payables"),
    )
    op.create_table(
        "invoice_settlements",
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("invoice_id", sa.Uuid(), nullable=False),
        sa.Column("paid_date", sa.Date(), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "invoice_id"], ["unified_invoices.tenant_id", "unified_invoices.id"],
            name="fk_invoice_settlements_tenant_id_invoice_id_unified_invoices", ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "invoice_id", name="pk_invoice_settlements"),
    )


def downgrade():
    op.drop_table("invoice_settlements")
    op.drop_table("finance_payables")
    op.drop_table("finance_positions")
