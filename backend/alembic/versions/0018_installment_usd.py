"""Cuotas fijas en USD: el cliente las paga en Bs a la tasa BCV del día de pago (como Cashea)."""

from alembic import op
import sqlalchemy as sa


revision = '0018'
down_revision = '0017'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('financed_installments', sa.Column('amount_usd', sa.Numeric(20, 4), nullable=True))
    # Las cuotas existentes se fijaron en Bs con la tasa del día de la venta: se pasan a USD con esa misma tasa.
    op.execute("""
        UPDATE financed_installments i SET amount_usd = ROUND(i.amount_bs / s.base_rate, 2)
        FROM financed_sales s WHERE s.id = i.sale_id
    """)
    op.alter_column('financed_installments', 'amount_usd', nullable=False)


def downgrade():
    op.drop_column('financed_installments', 'amount_usd')
