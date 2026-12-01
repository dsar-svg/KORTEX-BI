"""Contacto del vendedor para excluir ventas registradas por empleados."""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("unified_invoices", sa.Column("erp_salesperson_partner_id", sa.Integer()))


def downgrade():
    op.drop_column("unified_invoices", "erp_salesperson_partner_id")
