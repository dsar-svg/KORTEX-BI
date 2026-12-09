"""Ficha de cliente: contacto, límite y días de crédito, notas y estado."""

from alembic import op
import sqlalchemy as sa


revision = '0019'
down_revision = '0018'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('customers', sa.Column('contact_name', sa.String(length=120), nullable=True))
    op.add_column('customers', sa.Column('credit_limit', sa.Numeric(20, 4), nullable=True))
    op.add_column('customers', sa.Column('credit_days', sa.Integer(), server_default='0', nullable=False))
    op.add_column('customers', sa.Column('notes', sa.String(length=1000), nullable=True))
    op.add_column('customers', sa.Column('is_active', sa.Boolean(), server_default=sa.true(), nullable=False))


def downgrade():
    for column in ('is_active', 'notes', 'credit_days', 'credit_limit', 'contact_name'):
        op.drop_column('customers', column)
