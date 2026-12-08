"""Carga por Excel para empresas sin sistema administrativo."""

from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade():
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE erp_type ADD VALUE IF NOT EXISTS 'excel'")


def downgrade():
    pass  # PostgreSQL no permite quitar valores de un enum; las filas 'excel' quedan intactas.
