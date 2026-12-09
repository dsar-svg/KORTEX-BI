"""Forma de pago, banco y referencia del cobro de cada cuota (la inicial se cobra en caja)."""

from alembic import op
import sqlalchemy as sa


revision = '0017'
down_revision = '0016'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('financed_installments', sa.Column('payment_method', sa.String(length=40), nullable=True))
    op.add_column('financed_installments', sa.Column('bank', sa.String(length=80), nullable=True))
    op.add_column('financed_installments', sa.Column('reference', sa.String(length=80), nullable=True))


def downgrade():
    op.drop_column('financed_installments', 'reference')
    op.drop_column('financed_installments', 'bank')
    op.drop_column('financed_installments', 'payment_method')
