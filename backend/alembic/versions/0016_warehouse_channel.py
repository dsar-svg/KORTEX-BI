"""Canal de cada almacén: inventario al mayor o al detal."""

from alembic import op
import sqlalchemy as sa


revision = '0016'
down_revision = '0015'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('warehouses', sa.Column('channel', sa.String(length=10), server_default='wholesale', nullable=False))


def downgrade():
    op.drop_column('warehouses', 'channel')
