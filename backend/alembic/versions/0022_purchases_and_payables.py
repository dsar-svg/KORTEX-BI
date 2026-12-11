"""Compras y proveedores (cuentas por pagar) y método de valuación de inventario por empresa."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ENUM, JSONB


revision = '0022'
down_revision = '0021'
branch_labels = None
depends_on = None

DOC_STATUS = ENUM('draft', 'confirmed', 'cancelled', name='document_status', create_type=False)
PAYMENT_METHOD = ENUM('cash', 'credit', 'financed', name='payment_method', create_type=False)


def upgrade():
    op.add_column('tenants', sa.Column('valuation_method', sa.String(length=10), server_default='average', nullable=False))
    op.create_check_constraint(op.f('ck_tenants_valuation_method'), 'tenants',
                               "valuation_method IN ('average', 'fifo', 'lifo')")

    op.create_table('suppliers',
        sa.Column('name', sa.String(length=200), nullable=False),
        sa.Column('name_key', sa.String(length=200), nullable=False),
        sa.Column('tax_id', sa.String(length=30), nullable=True),
        sa.Column('phone', sa.String(length=40), nullable=True),
        sa.Column('email', sa.String(length=200), nullable=True),
        sa.Column('address', sa.String(length=300), nullable=True),
        sa.Column('contact_name', sa.String(length=120), nullable=True),
        sa.Column('credit_days', sa.Integer(), server_default='0', nullable=False),
        sa.Column('notes', sa.String(length=1000), nullable=True),
        sa.Column('is_active', sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('tenant_id', sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name=op.f('fk_suppliers_tenant_id_tenants'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_suppliers')),
        sa.UniqueConstraint('tenant_id', 'name_key', name=op.f('uq_suppliers_tenant_id_name_key')),
    )
    op.create_table('purchases',
        sa.Column('number', sa.Integer(), nullable=False),
        sa.Column('status', DOC_STATUS, server_default='draft', nullable=False),
        sa.Column('supplier_id', sa.Uuid(), nullable=False),
        sa.Column('warehouse_id', sa.Uuid(), nullable=False),
        sa.Column('doc_date', sa.Date(), nullable=False),
        sa.Column('due_date', sa.Date(), nullable=True),
        sa.Column('supplier_ref', sa.String(length=80), nullable=True),
        sa.Column('rate_source', sa.String(length=10), server_default='bcv', nullable=False),
        sa.Column('exchange_rate', sa.Numeric(precision=20, scale=6), nullable=False),
        sa.Column('payment_method', PAYMENT_METHOD, server_default='credit', nullable=False),
        sa.Column('payment_currency', sa.String(length=3), server_default='USD', nullable=False),
        sa.Column('notes', sa.String(length=1000), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('tenant_id', sa.Uuid(), nullable=False),
        sa.CheckConstraint("payment_method IN ('cash', 'credit')", name=op.f('ck_purchases_payment_method_purchase')),
        sa.ForeignKeyConstraint(['supplier_id'], ['suppliers.id'], name=op.f('fk_purchases_supplier_id_suppliers'), ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name=op.f('fk_purchases_tenant_id_tenants'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['warehouse_id'], ['warehouses.id'], name=op.f('fk_purchases_warehouse_id_warehouses'), ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_purchases')),
        sa.UniqueConstraint('tenant_id', 'number', name=op.f('uq_purchases_tenant_id_number')),
    )
    op.create_table('purchase_lines',
        sa.Column('purchase_id', sa.Uuid(), nullable=False),
        sa.Column('position', sa.Integer(), nullable=False),
        sa.Column('product_id', sa.Uuid(), nullable=False),
        sa.Column('description', sa.String(length=200), nullable=False),
        sa.Column('quantity', sa.Numeric(precision=20, scale=4), nullable=False),
        sa.Column('unit_price', sa.Numeric(precision=20, scale=4), nullable=False),
        sa.Column('tax_rate', sa.Numeric(precision=6, scale=3), nullable=False),
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(['product_id'], ['products.id'], name=op.f('fk_purchase_lines_product_id_products'), ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['purchase_id'], ['purchases.id'], name=op.f('fk_purchase_lines_purchase_id_purchases'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_purchase_lines')),
    )
    op.create_index(op.f('ix_purchase_lines_purchase_id'), 'purchase_lines', ['purchase_id'], unique=False)

    op.create_table('supplier_payments',
        sa.Column('number', sa.Integer(), nullable=False),
        sa.Column('supplier_id', sa.Uuid(), nullable=False),
        sa.Column('paid_date', sa.Date(), nullable=False),
        sa.Column('currency', sa.String(length=3), nullable=False),
        sa.Column('amount', sa.Numeric(precision=20, scale=4), nullable=False),
        sa.Column('exchange_rate', sa.Numeric(precision=20, scale=6), nullable=False),
        sa.Column('amount_usd', sa.Numeric(precision=20, scale=4), nullable=False),
        sa.Column('method', sa.String(length=40), nullable=False),
        sa.Column('reference', sa.String(length=80), nullable=True),
        sa.Column('bank', sa.String(length=80), nullable=True),
        sa.Column('notes', sa.String(length=500), nullable=True),
        sa.Column('is_cancelled', sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column('source_purchase_id', sa.Uuid(), nullable=True),
        sa.Column('attempt_id', sa.String(length=64), nullable=True),
        sa.Column('attempt_payload', JSONB(), nullable=True),
        sa.Column('version', sa.Integer(), server_default='1', nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('tenant_id', sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(['source_purchase_id'], ['purchases.id'], name=op.f('fk_supplier_payments_source_purchase_id_purchases'), ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['supplier_id'], ['suppliers.id'], name=op.f('fk_supplier_payments_supplier_id_suppliers'), ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name=op.f('fk_supplier_payments_tenant_id_tenants'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_supplier_payments')),
        sa.UniqueConstraint('tenant_id', 'number', name=op.f('uq_supplier_payments_tenant_id_number')),
        sa.UniqueConstraint('tenant_id', 'attempt_id', name=op.f('uq_supplier_payments_tenant_id_attempt_id')),
    )
    op.create_index('ix_supplier_payments_tenant_supplier', 'supplier_payments', ['tenant_id', 'supplier_id'], unique=False)

    op.create_table('supplier_payment_allocations',
        sa.Column('payment_id', sa.Uuid(), nullable=False),
        sa.Column('purchase_id', sa.Uuid(), nullable=False),
        sa.Column('amount_usd', sa.Numeric(precision=20, scale=4), nullable=False),
        sa.ForeignKeyConstraint(['payment_id'], ['supplier_payments.id'], name=op.f('fk_supplier_payment_allocations_payment_id_supplier_payments'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['purchase_id'], ['purchases.id'], name=op.f('fk_supplier_payment_allocations_purchase_id_purchases'), ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('payment_id', 'purchase_id', name=op.f('pk_supplier_payment_allocations')),
    )
    op.create_index(op.f('ix_supplier_payment_allocations_purchase_id'), 'supplier_payment_allocations', ['purchase_id'], unique=False)

    op.create_table('supplier_payment_applications',
        sa.Column('payment_id', sa.Uuid(), nullable=False),
        sa.Column('purchase_id', sa.Uuid(), nullable=False),
        sa.Column('amount_usd', sa.Numeric(precision=20, scale=4), nullable=False),
        sa.Column('attempt_id', sa.String(length=64), nullable=False),
        sa.Column('payload', JSONB(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('tenant_id', sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(['payment_id'], ['supplier_payments.id'], name=op.f('fk_supplier_payment_applications_payment_id_supplier_payments'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['purchase_id'], ['purchases.id'], name=op.f('fk_supplier_payment_applications_purchase_id_purchases'), ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name=op.f('fk_supplier_payment_applications_tenant_id_tenants'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_supplier_payment_applications')),
        sa.UniqueConstraint('tenant_id', 'attempt_id', name=op.f('uq_supplier_payment_applications_tenant_id_attempt_id')),
    )

    op.add_column('stock_moves', sa.Column('purchase_id', sa.Uuid(), nullable=True))
    op.create_foreign_key(op.f('fk_stock_moves_purchase_id_purchases'), 'stock_moves', 'purchases', ['purchase_id'], ['id'], ondelete='SET NULL')
    op.create_index(op.f('ix_stock_moves_purchase_id'), 'stock_moves', ['purchase_id'], unique=False)

    op.add_column('sales_document_lines', sa.Column('source_line_id', sa.Uuid(), nullable=True))
    op.create_foreign_key(op.f('fk_sales_document_lines_source_line_id_sales_document_lines'), 'sales_document_lines',
                          'sales_document_lines', ['source_line_id'], ['id'], ondelete='SET NULL')
    op.create_index(op.f('ix_sales_document_lines_source_line_id'), 'sales_document_lines', ['source_line_id'], unique=False)

    op.create_table('inventory_layers',
        sa.Column('product_id', sa.Uuid(), nullable=False),
        sa.Column('warehouse_id', sa.Uuid(), nullable=False),
        sa.Column('purchase_id', sa.Uuid(), nullable=True),
        sa.Column('move_id', sa.Uuid(), nullable=True),
        sa.Column('quantity_in', sa.Numeric(precision=20, scale=4), nullable=False),
        sa.Column('remaining', sa.Numeric(precision=20, scale=4), nullable=False),
        sa.Column('unit_cost', sa.Numeric(precision=20, scale=4), nullable=False),
        sa.Column('seq', sa.BigInteger(), nullable=False),
        sa.Column('is_baseline', sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column('active', sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('tenant_id', sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(['move_id'], ['stock_moves.id'], name=op.f('fk_inventory_layers_move_id_stock_moves'), ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['product_id'], ['products.id'], name=op.f('fk_inventory_layers_product_id_products'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['purchase_id'], ['purchases.id'], name=op.f('fk_inventory_layers_purchase_id_purchases'), ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name=op.f('fk_inventory_layers_tenant_id_tenants'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['warehouse_id'], ['warehouses.id'], name=op.f('fk_inventory_layers_warehouse_id_warehouses'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_inventory_layers')),
    )
    op.create_index(op.f('ix_inventory_layers_product_id'), 'inventory_layers', ['product_id'], unique=False)
    op.create_index(op.f('ix_inventory_layers_purchase_id'), 'inventory_layers', ['purchase_id'], unique=False)
    op.create_index(op.f('ix_inventory_layers_move_id'), 'inventory_layers', ['move_id'], unique=False)

    op.create_table('inventory_layer_consumptions',
        sa.Column('layer_id', sa.Uuid(), nullable=False),
        sa.Column('move_id', sa.Uuid(), nullable=False),
        sa.Column('quantity', sa.Numeric(precision=20, scale=4), nullable=False),
        sa.Column('unit_cost', sa.Numeric(precision=20, scale=4), nullable=False),
        sa.ForeignKeyConstraint(['layer_id'], ['inventory_layers.id'], name=op.f('fk_inventory_layer_consumptions_layer_id_inventory_layers'), ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['move_id'], ['stock_moves.id'], name=op.f('fk_inventory_layer_consumptions_move_id_stock_moves'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('layer_id', 'move_id', name=op.f('pk_inventory_layer_consumptions')),
    )


def downgrade():
    op.drop_table('inventory_layer_consumptions')
    op.drop_index(op.f('ix_inventory_layers_move_id'), table_name='inventory_layers', if_exists=True)
    op.drop_index(op.f('ix_inventory_layers_purchase_id'), table_name='inventory_layers')
    op.drop_index(op.f('ix_inventory_layers_product_id'), table_name='inventory_layers')
    op.drop_table('inventory_layers')
    op.drop_index(op.f('ix_sales_document_lines_source_line_id'), table_name='sales_document_lines')
    op.drop_constraint(op.f('fk_sales_document_lines_source_line_id_sales_document_lines'), 'sales_document_lines', type_='foreignkey')
    op.drop_column('sales_document_lines', 'source_line_id')
    op.drop_index(op.f('ix_stock_moves_purchase_id'), table_name='stock_moves')
    op.drop_constraint(op.f('fk_stock_moves_purchase_id_purchases'), 'stock_moves', type_='foreignkey')
    op.drop_column('stock_moves', 'purchase_id')
    op.drop_table('supplier_payment_applications')
    op.drop_index(op.f('ix_supplier_payment_allocations_purchase_id'), table_name='supplier_payment_allocations')
    op.drop_table('supplier_payment_allocations')
    op.drop_index('ix_supplier_payments_tenant_supplier', table_name='supplier_payments')
    op.drop_table('supplier_payments')
    op.drop_index(op.f('ix_purchase_lines_purchase_id'), table_name='purchase_lines')
    op.drop_table('purchase_lines')
    op.drop_table('purchases')
    op.drop_table('suppliers')
    op.drop_constraint(op.f('ck_tenants_valuation_method'), 'tenants', type_='check')
    op.drop_column('tenants', 'valuation_method')
