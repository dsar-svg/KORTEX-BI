"""Explicit cash rounding adjustment on sales documents (USD and VES)."""
from alembic import op
import sqlalchemy as sa

revision = "0036"
down_revision = "0035"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("sales_documents", sa.Column("cash_rounding", sa.Numeric(20, 4), nullable=False, server_default="0"))
    op.add_column("sales_documents", sa.Column("cash_rounding_bs", sa.Numeric(20, 4), nullable=False, server_default="0"))
    op.add_column("sales_documents", sa.Column("cash_rounding_step", sa.Numeric(10, 2), nullable=True))


def downgrade():
    op.drop_column("sales_documents", "cash_rounding_step", if_exists=True)
    op.drop_column("sales_documents", "cash_rounding_bs")
    op.drop_column("sales_documents", "cash_rounding")
