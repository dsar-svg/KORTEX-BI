"""Precio al mayor por producto y lista de precios por cliente (mayor o detal)."""

from alembic import op
import sqlalchemy as sa


revision = '0015'
down_revision = '0014'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('products', sa.Column('wholesale_price', sa.Numeric(20, 4), nullable=True))
    op.add_column('customers', sa.Column('price_list', sa.String(length=10), server_default='retail', nullable=False))


def downgrade():
    op.drop_column('customers', 'price_list')
    op.drop_column('products', 'wholesale_price')
