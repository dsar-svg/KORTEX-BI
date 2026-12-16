"""Complementos contratados y canales anteriores al catálogo."""

from alembic import op
import sqlalchemy as sa

revision = "0033"
down_revision = "0032"
branch_labels = None
depends_on = None


def upgrade():
    for field in ("extra_users", "extra_entities"):
        op.add_column("tenants", sa.Column(field, sa.Integer(), nullable=False, server_default="0"))
        op.create_check_constraint(field, "tenants", f"{field} >= 0")
    for field in ("financing_enabled", "legacy_channels"):
        op.add_column("tenants", sa.Column(field, sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("tenants", sa.Column("single_channel", sa.String(10), nullable=False, server_default="retail"))
    op.create_check_constraint("single_channel", "tenants", "single_channel IN ('retail', 'wholesale')")
    op.execute("""
        UPDATE tenants SET legacy_channels = has_dual_sales_channels,
            financing_enabled = plan_tier = 'pulso' AND EXISTS (
                SELECT 1 FROM financing_providers WHERE tenant_id = tenants.id
            )
    """)


def downgrade():
    for field in ("extra_users", "extra_entities", "single_channel"):
        op.drop_constraint(field, "tenants", type_="check")
    for field in ("extra_users", "extra_entities", "financing_enabled", "legacy_channels", "single_channel"):
        op.drop_column("tenants", field)
