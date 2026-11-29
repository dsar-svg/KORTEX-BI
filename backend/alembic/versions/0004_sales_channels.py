"""Configuración por empresa y canal de las facturas."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("tenants", sa.Column("has_dual_sales_channels", sa.Boolean(), server_default=sa.true(), nullable=False))
    op.add_column("tenants", sa.Column("sales_channel_rule", sa.String(20), server_default="journal_pos", nullable=False))
    for column in ("wholesale_erp_values", "retail_erp_values"):
        op.add_column("tenants", sa.Column(column, JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False))
    op.create_check_constraint(op.f("ck_tenants_sales_channel_rule"), "tenants",
                               "sales_channel_rule IN ('journal_pos', 'sales_team', 'pricelist')")
    op.add_column("unified_invoices", sa.Column("sales_channel", sa.String(12)))
    op.create_check_constraint(op.f("ck_unified_invoices_sales_channel"), "unified_invoices",
                               "sales_channel IN ('wholesale', 'retail')")
    op.create_index("ix_invoice_tenant_channel", "unified_invoices", ["tenant_id", "sales_channel", "invoice_date"])
    # TechCore conserva su perfil mayorista en bases que ya contienen el seed.
    op.execute("""
        UPDATE tenants SET has_dual_sales_channels = false
        WHERE id = 'e39df7e1-3ffa-584b-bdb2-f9d2718aa91f'
          AND EXISTS (SELECT 1 FROM unified_invoices WHERE tenant_id = tenants.id AND external_id LIKE 'demo-%')
    """)
    op.execute("""
        UPDATE tenants SET wholesale_erp_values = '["Ventas al Mayor"]'::jsonb,
                           retail_erp_values = '["Mostrador"]'::jsonb
        WHERE id = '31dd8495-4080-54d5-bf94-eb95a7911573'
          AND EXISTS (SELECT 1 FROM unified_invoices WHERE tenant_id = tenants.id AND external_id LIKE 'demo-%')
    """)


def downgrade():
    op.drop_index("ix_invoice_tenant_channel", table_name="unified_invoices")
    op.drop_constraint(op.f("ck_unified_invoices_sales_channel"), "unified_invoices", type_="check")
    op.drop_column("unified_invoices", "sales_channel")
    op.drop_constraint(op.f("ck_tenants_sales_channel_rule"), "tenants", type_="check")
    for column in ("retail_erp_values", "wholesale_erp_values", "sales_channel_rule", "has_dual_sales_channels"):
        op.drop_column("tenants", column)
