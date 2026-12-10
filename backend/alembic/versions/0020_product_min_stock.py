"""Existencia mínima por producto, para avisar cuándo reponer."""

from alembic import op
import sqlalchemy as sa


revision = '0020'
down_revision = '0019'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('products', sa.Column('min_stock', sa.Numeric(20, 4), nullable=True))


def downgrade():
    op.drop_column('products', 'min_stock')
