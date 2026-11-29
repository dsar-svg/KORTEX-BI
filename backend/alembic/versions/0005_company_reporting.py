"""Razones sociales, contactos excluidos y restablecimientos de contraseña."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade():
    for column in ("erp_companies", "excluded_partner_ids", "intercompany_partner_ids"):
        op.add_column("tenants", sa.Column(column, JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False))
    op.add_column("tenants", sa.Column("exclude_intercompany", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column("users", sa.Column("company_warehouses", JSONB()))
    op.add_column("users", sa.Column("credential_version", sa.Integer(), server_default="0", nullable=False))
    op.add_column("users", sa.Column("must_change_password", sa.Boolean(), server_default=sa.false(), nullable=False))
    for table in ("unified_products", "unified_invoices", "warehouse_stock", "finance_positions", "finance_payables"):
        op.add_column(table, sa.Column("erp_company_id", sa.Integer(), server_default="0", nullable=False))
    op.add_column("unified_invoices", sa.Column("erp_partner_id", sa.Integer()))
    op.add_column("unified_invoices", sa.Column("erp_commercial_partner_id", sa.Integer()))
    op.create_index("ix_invoice_tenant_company_period", "unified_invoices", ["tenant_id", "erp_company_id", "invoice_date"])
    for table, columns in (("finance_positions", ["tenant_id"]), ("finance_payables", ["tenant_id", "due_date"])):
        op.drop_constraint(op.f(f"pk_{table}"), table, type_="primary")
        op.create_primary_key(op.f(f"pk_{table}"), table, [columns[0], "erp_company_id", *columns[1:]])
    op.create_table(
        "password_resets",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("actor_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id", ondelete="SET NULL")),
        sa.Column("occurred_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )


def downgrade():
    connection = op.get_bind()
    configured = connection.scalar(sa.text("""
        SELECT EXISTS (SELECT 1 FROM tenants WHERE jsonb_array_length(erp_companies) > 0)
            OR EXISTS (SELECT 1 FROM unified_invoices WHERE erp_company_id <> 0)
            OR EXISTS (SELECT 1 FROM unified_products WHERE erp_company_id <> 0)
            OR EXISTS (SELECT 1 FROM finance_positions WHERE erp_company_id <> 0)
            OR EXISTS (SELECT 1 FROM users WHERE credential_version > 0)
    """))
    if configured:
        raise RuntimeError("Restaura un respaldo anterior para volver a un esquema sin separación por razón social.")
    for table, columns in (("finance_positions", ["tenant_id"]), ("finance_payables", ["tenant_id", "due_date"])):
        op.drop_constraint(op.f(f"pk_{table}"), table, type_="primary")
        op.create_primary_key(op.f(f"pk_{table}"), table, columns)
    op.drop_table("password_resets")
    op.drop_index("ix_invoice_tenant_company_period", table_name="unified_invoices")
    op.drop_column("unified_invoices", "erp_partner_id")
    op.drop_column("unified_invoices", "erp_commercial_partner_id")
    for table in ("unified_products", "unified_invoices", "warehouse_stock", "finance_positions", "finance_payables"):
        op.drop_column(table, "erp_company_id")
    for column in ("company_warehouses", "credential_version", "must_change_password"):
        op.drop_column("users", column)
    for column in ("erp_companies", "excluded_partner_ids", "intercompany_partner_ids", "exclude_intercompany"):
        op.drop_column("tenants", column)
