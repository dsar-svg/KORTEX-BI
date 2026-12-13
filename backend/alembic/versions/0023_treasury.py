"""Tesorería: cuentas de caja y bancos, gastos y cierres de caja. Los cobros y pagos enlazan su cuenta."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB


revision = '0023'
down_revision = '0022'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('cash_accounts',
        sa.Column('name', sa.String(length=120), nullable=False),
        sa.Column('currency', sa.String(length=3), nullable=False),
        sa.Column('kind', sa.String(length=10), nullable=False),
        sa.Column('opening_balance', sa.Numeric(precision=20, scale=4), server_default='0', nullable=False),
        sa.Column('is_active', sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('tenant_id', sa.Uuid(), nullable=False),
        sa.CheckConstraint("kind IN ('cash', 'bank')", name=op.f('ck_cash_accounts_kind')),
        sa.CheckConstraint("currency IN ('USD', 'VES')", name=op.f('ck_cash_accounts_currency')),
        sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name=op.f('fk_cash_accounts_tenant_id_tenants'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_cash_accounts')),
        sa.UniqueConstraint('tenant_id', 'name', name=op.f('uq_cash_accounts_tenant_id_name')),
    )

    op.create_table('expenses',
        sa.Column('number', sa.Integer(), nullable=False),
        sa.Column('account_id', sa.Uuid(), nullable=False),
        sa.Column('spent_date', sa.Date(), nullable=False),
        sa.Column('currency', sa.String(length=3), nullable=False),
        sa.Column('amount', sa.Numeric(precision=20, scale=4), nullable=False),
        sa.Column('exchange_rate', sa.Numeric(precision=20, scale=6), nullable=False),
        sa.Column('amount_usd', sa.Numeric(precision=20, scale=4), nullable=False),
        sa.Column('category', sa.String(length=80), nullable=True),
        sa.Column('description', sa.String(length=300), nullable=False),
        sa.Column('is_cancelled', sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column('attempt_id', sa.String(length=64), nullable=True),
        sa.Column('attempt_payload', JSONB(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('tenant_id', sa.Uuid(), nullable=False),
        sa.CheckConstraint("currency IN ('USD', 'VES')", name=op.f('ck_expenses_currency')),
        sa.ForeignKeyConstraint(['account_id'], ['cash_accounts.id'], name=op.f('fk_expenses_account_id_cash_accounts'), ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name=op.f('fk_expenses_tenant_id_tenants'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_expenses')),
        sa.UniqueConstraint('tenant_id', 'attempt_id', name=op.f('uq_expenses_tenant_id_attempt_id')),
        sa.UniqueConstraint('tenant_id', 'number', name=op.f('uq_expenses_tenant_id_number')),
    )
    op.create_index(op.f('ix_expenses_account_id'), 'expenses', ['account_id'], unique=False)
    op.create_index('ix_expenses_tenant_date', 'expenses', ['tenant_id', 'spent_date'], unique=False)

    op.create_table('cash_closings',
        sa.Column('account_id', sa.Uuid(), nullable=False),
        sa.Column('closing_date', sa.Date(), nullable=False),
        sa.Column('counted_amount', sa.Numeric(precision=20, scale=4), nullable=False),
        sa.Column('expected_amount', sa.Numeric(precision=20, scale=4), nullable=False),
        sa.Column('note', sa.String(length=300), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('tenant_id', sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(['account_id'], ['cash_accounts.id'], name=op.f('fk_cash_closings_account_id_cash_accounts'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name=op.f('fk_cash_closings_tenant_id_tenants'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_cash_closings')),
        sa.UniqueConstraint('tenant_id', 'account_id', 'closing_date', name=op.f('uq_cash_closings_tenant_id_account_id_closing_date')),
    )

    op.add_column('payments', sa.Column('account_id', sa.Uuid(), nullable=True))
    op.create_foreign_key(op.f('fk_payments_account_id_cash_accounts'), 'payments', 'cash_accounts', ['account_id'], ['id'], ondelete='RESTRICT')
    op.create_index(op.f('ix_payments_account_id'), 'payments', ['account_id'], unique=False)

    op.add_column('supplier_payments', sa.Column('account_id', sa.Uuid(), nullable=True))
    op.create_foreign_key(op.f('fk_supplier_payments_account_id_cash_accounts'), 'supplier_payments', 'cash_accounts', ['account_id'], ['id'], ondelete='RESTRICT')
    op.create_index(op.f('ix_supplier_payments_account_id'), 'supplier_payments', ['account_id'], unique=False)


def downgrade():
    op.drop_index(op.f('ix_supplier_payments_account_id'), table_name='supplier_payments')
    op.drop_constraint(op.f('fk_supplier_payments_account_id_cash_accounts'), 'supplier_payments', type_='foreignkey')
    op.drop_column('supplier_payments', 'account_id')
    op.drop_index(op.f('ix_payments_account_id'), table_name='payments')
    op.drop_constraint(op.f('fk_payments_account_id_cash_accounts'), 'payments', type_='foreignkey')
    op.drop_column('payments', 'account_id')
    op.drop_table('cash_closings')
    op.drop_index('ix_expenses_tenant_date', table_name='expenses')
    op.drop_index(op.f('ix_expenses_account_id'), table_name='expenses')
    op.drop_table('expenses')
    op.drop_table('cash_accounts')
