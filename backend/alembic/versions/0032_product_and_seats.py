"""Producto contratado y usuarios de Estratega por empresa."""

from alembic import op
import sqlalchemy as sa

revision = "0032"
down_revision = "0031"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("tenants", sa.Column("product_type", sa.String(12), nullable=False, server_default="erp"))
    op.add_column("tenants", sa.Column("paid_seats", sa.Integer(), nullable=False, server_default="8"))
    op.create_check_constraint("product_type", "tenants", "product_type IN ('erp', 'connected')")
    op.create_check_constraint("paid_seats", "tenants", "paid_seats >= 8")
    op.execute("""
        UPDATE tenants SET paid_seats = GREATEST(8, (
            SELECT count(*) FROM users WHERE users.tenant_id = tenants.id
        )) WHERE plan_tier = 'estratega'
    """)


def downgrade():
    op.drop_constraint("paid_seats", "tenants", type_="check")
    op.drop_constraint("product_type", "tenants", type_="check")
    op.drop_column("tenants", "paid_seats")
    op.drop_column("tenants", "product_type")
