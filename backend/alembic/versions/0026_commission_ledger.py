"""Instantáneas de comisión y contra-movimientos de anulación por fecha."""

from alembic import op
import sqlalchemy as sa


revision = '0026'
down_revision = '0025'
branch_labels = None
depends_on = None


def snapshot_columns():
    return [
        sa.Column('commission_has_plan', sa.Boolean(), nullable=True),
        sa.Column('commission_margin_pct', sa.Numeric(precision=20, scale=6), nullable=True),
        sa.Column('commission_pct', sa.Numeric(precision=6, scale=3), nullable=True),
        sa.Column('commission_net', sa.Numeric(precision=20, scale=4), nullable=True),
        sa.Column('commission_profit', sa.Numeric(precision=20, scale=4), nullable=True),
        sa.Column('commission_amount', sa.Numeric(precision=20, scale=4), nullable=True),
    ]


def upgrade():
    op.alter_column('commission_plans', 'salesperson_key', type_=sa.Text(), existing_type=sa.String(length=120))
    op.add_column('sales_documents', sa.Column('cancellation_date', sa.Date(), nullable=True))
    op.add_column('returns', sa.Column('cancellation_date', sa.Date(), nullable=True))
    for column in snapshot_columns():
        op.add_column('sales_document_lines', column)
    for column in snapshot_columns():
        op.add_column('return_lines', column)
    op.execute("UPDATE sales_documents SET cancellation_date = doc_date WHERE status = 'cancelled'")
    op.execute("UPDATE returns SET cancellation_date = doc_date WHERE status = 'cancelled'")
    op.create_index('ix_sales_documents_tenant_cancellation', 'sales_documents', ['tenant_id', 'cancellation_date'])
    op.create_index('ix_returns_tenant_cancellation', 'returns', ['tenant_id', 'cancellation_date'])


def downgrade():
    op.drop_index('ix_returns_tenant_cancellation', table_name='returns')
    op.drop_index('ix_sales_documents_tenant_cancellation', table_name='sales_documents')
    for name in reversed([column.name for column in snapshot_columns()]):
        op.drop_column('return_lines', name)
        op.drop_column('sales_document_lines', name)
    op.drop_column('returns', 'cancellation_date')
    op.drop_column('sales_documents', 'cancellation_date')
    op.alter_column('commission_plans', 'salesperson_key', type_=sa.String(length=120), existing_type=sa.Text())
