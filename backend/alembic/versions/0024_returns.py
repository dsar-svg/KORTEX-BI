"""Devoluciones de clientes: notas de crédito parciales y su aplicación a otras notas."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ENUM, JSONB


revision = '0024'
down_revision = '0023'
branch_labels = None
depends_on = None

DOC_STATUS = ENUM('draft', 'confirmed', 'cancelled', name='document_status', create_type=False)


def upgrade():
    op.create_table('returns',
        sa.Column('number', sa.Integer(), nullable=False),
        sa.Column('status', DOC_STATUS, server_default='confirmed', nullable=False),
        sa.Column('invoice_id', sa.Uuid(), nullable=False),
        sa.Column('customer_id', sa.Uuid(), nullable=False),
        sa.Column('warehouse_id', sa.Uuid(), nullable=False),
        sa.Column('doc_date', sa.Date(), nullable=False),
        sa.Column('exchange_rate', sa.Numeric(precision=20, scale=6), nullable=False),
        sa.Column('subtotal', sa.Numeric(precision=20, scale=4), server_default='0', nullable=False),
        sa.Column('tax', sa.Numeric(precision=20, scale=4), server_default='0', nullable=False),
        sa.Column('igtf', sa.Numeric(precision=20, scale=4), server_default='0', nullable=False),
        sa.Column('total', sa.Numeric(precision=20, scale=4), server_default='0', nullable=False),
        sa.Column('credit_amount', sa.Numeric(precision=20, scale=4), server_default='0', nullable=False),
        sa.Column('refund_method', sa.String(length=10), server_default='credit', nullable=False),
        sa.Column('account_id', sa.Uuid(), nullable=True),
        sa.Column('refund_currency', sa.String(length=3), nullable=True),
        sa.Column('refund_amount', sa.Numeric(precision=20, scale=4), server_default='0', nullable=False),
        sa.Column('refund_rate', sa.Numeric(precision=20, scale=6), nullable=True),
        sa.Column('refunded_usd', sa.Numeric(precision=20, scale=4), server_default='0', nullable=False),
        sa.Column('notes', sa.String(length=1000), nullable=True),
        sa.Column('attempt_id', sa.String(length=64), nullable=True),
        sa.Column('attempt_payload', JSONB(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('tenant_id', sa.Uuid(), nullable=False),
        sa.CheckConstraint("refund_method IN ('credit', 'cash')", name=op.f('ck_returns_refund_method')),
        sa.ForeignKeyConstraint(['account_id'], ['cash_accounts.id'], name=op.f('fk_returns_account_id_cash_accounts'), ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['customer_id'], ['customers.id'], name=op.f('fk_returns_customer_id_customers'), ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['invoice_id'], ['sales_documents.id'], name=op.f('fk_returns_invoice_id_sales_documents'), ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name=op.f('fk_returns_tenant_id_tenants'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['warehouse_id'], ['warehouses.id'], name=op.f('fk_returns_warehouse_id_warehouses'), ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_returns')),
        sa.UniqueConstraint('tenant_id', 'attempt_id', name=op.f('uq_returns_tenant_id_attempt_id')),
        sa.UniqueConstraint('tenant_id', 'number', name=op.f('uq_returns_tenant_id_number')),
    )
    op.create_index('ix_returns_tenant_invoice', 'returns', ['tenant_id', 'invoice_id'], unique=False)

    op.create_table('return_lines',
        sa.Column('return_id', sa.Uuid(), nullable=False),
        sa.Column('position', sa.Integer(), nullable=False),
        sa.Column('source_line_id', sa.Uuid(), nullable=False),
        sa.Column('product_id', sa.Uuid(), nullable=False),
        sa.Column('description', sa.String(length=200), nullable=False),
        sa.Column('quantity', sa.Numeric(precision=20, scale=4), nullable=False),
        sa.Column('unit_price', sa.Numeric(precision=20, scale=4), nullable=False),
        sa.Column('discount_pct', sa.Numeric(precision=6, scale=3), server_default='0', nullable=False),
        sa.Column('tax_rate', sa.Numeric(precision=6, scale=3), nullable=False),
        sa.Column('unit_cost', sa.Numeric(precision=20, scale=4), nullable=False),
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(['product_id'], ['products.id'], name=op.f('fk_return_lines_product_id_products'), ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['return_id'], ['returns.id'], name=op.f('fk_return_lines_return_id_returns'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['source_line_id'], ['sales_document_lines.id'], name=op.f('fk_return_lines_source_line_id_sales_document_lines'), ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_return_lines')),
    )
    op.create_index(op.f('ix_return_lines_return_id'), 'return_lines', ['return_id'], unique=False)

    op.create_table('return_allocations',
        sa.Column('return_id', sa.Uuid(), nullable=False),
        sa.Column('document_id', sa.Uuid(), nullable=False),
        sa.Column('amount_usd', sa.Numeric(precision=20, scale=4), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['document_id'], ['sales_documents.id'], name=op.f('fk_return_allocations_document_id_sales_documents'), ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['return_id'], ['returns.id'], name=op.f('fk_return_allocations_return_id_returns'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('return_id', 'document_id', name=op.f('pk_return_allocations')),
    )
    op.create_index(op.f('ix_return_allocations_document_id'), 'return_allocations', ['document_id'], unique=False)

    op.create_table('return_attempts',
        sa.Column('attempt_id', sa.String(length=64), nullable=False),
        sa.Column('payload', JSONB(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('tenant_id', sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name=op.f('fk_return_attempts_tenant_id_tenants'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_return_attempts')),
        sa.UniqueConstraint('tenant_id', 'attempt_id', name=op.f('uq_return_attempts_tenant_id_attempt_id')),
    )

    op.add_column('inventory_layers', sa.Column('return_id', sa.Uuid(), nullable=True))
    op.create_foreign_key(op.f('fk_inventory_layers_return_id_returns'), 'inventory_layers', 'returns', ['return_id'], ['id'], ondelete='SET NULL')
    op.create_index(op.f('ix_inventory_layers_return_id'), 'inventory_layers', ['return_id'], unique=False)


def downgrade():
    op.drop_index(op.f('ix_inventory_layers_return_id'), table_name='inventory_layers')
    op.drop_constraint(op.f('fk_inventory_layers_return_id_returns'), 'inventory_layers', type_='foreignkey')
    op.drop_column('inventory_layers', 'return_id')
    op.drop_table('return_attempts')
    op.drop_index(op.f('ix_return_allocations_document_id'), table_name='return_allocations')
    op.drop_table('return_allocations')
    op.drop_index(op.f('ix_return_lines_return_id'), table_name='return_lines')
    op.drop_table('return_lines')
    op.drop_index('ix_returns_tenant_invoice', table_name='returns')
    op.drop_table('returns')
