"""Niveles por financiadora, condiciones de cada venta financiada e inicial en Tesorería."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB


revision = '0029'
down_revision = '0028'
branch_labels = None
depends_on = None


def upgrade():
    # [{"name": "Nivel 3", "down_payment_pct": 40, "installments": [3, 6]}]: condiciones según el nivel del cliente en la app
    op.add_column('financing_providers', sa.Column('levels', JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False))
    # Condiciones aprobadas por la financiadora para esta nota: nivel, inicial en USD, cuotas y número de orden
    op.add_column('sales_documents', sa.Column('financing_terms', JSONB(), nullable=True))
    op.add_column('financed_sales', sa.Column('level', sa.String(60), nullable=True))
    op.add_column('financed_sales', sa.Column('provider_ref', sa.String(80), nullable=True))
    # Lo que entró de verdad por la cuota (moneda, monto y cuenta): así la inicial cuenta en caja y bancos
    op.add_column('financed_installments', sa.Column('currency', sa.String(3), nullable=True))
    op.add_column('financed_installments', sa.Column('paid_amount', sa.Numeric(20, 4), nullable=True))
    op.add_column('financed_installments', sa.Column('account_id', sa.Uuid(), nullable=True))
    op.create_foreign_key(op.f('fk_financed_installments_account_id_cash_accounts'), 'financed_installments', 'cash_accounts',
                          ['account_id'], ['id'], ondelete='RESTRICT')
    op.create_index(op.f('ix_financed_installments_account_id'), 'financed_installments', ['account_id'])


def downgrade():
    op.drop_index(op.f('ix_financed_installments_account_id'), 'financed_installments')
    op.drop_constraint(op.f('fk_financed_installments_account_id_cash_accounts'), 'financed_installments', type_='foreignkey')
    for column in ('account_id', 'paid_amount', 'currency'):
        op.drop_column('financed_installments', column)
    op.drop_column('financed_sales', 'provider_ref')
    op.drop_column('financed_sales', 'level')
    op.drop_column('sales_documents', 'financing_terms')
    op.drop_column('financing_providers', 'levels')
