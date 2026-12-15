"""Depósitos de financiadoras, historial de cuotas e iniciales mixtas."""

from alembic import op
import sqlalchemy as sa


revision = '0030'
down_revision = '0029'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('financing_deposits',
        sa.Column('provider_id', sa.Uuid(), nullable=False),
        sa.Column('number', sa.Integer(), nullable=False),
        sa.Column('deposit_date', sa.Date(), nullable=False),
        sa.Column('account_id', sa.Uuid(), nullable=False),
        sa.Column('amount_bs', sa.Numeric(20, 4), nullable=False),
        sa.Column('bcv_rate', sa.Numeric(20, 6), nullable=False),
        sa.Column('reference', sa.String(80), nullable=True),
        sa.Column('notes', sa.String(500), nullable=True),
        sa.Column('is_cancelled', sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column('cancelled_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('cancelled_by', sa.Uuid(), nullable=True),
        sa.Column('cancellation_reason', sa.String(500), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.Uuid(), nullable=True),
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('tenant_id', sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "(is_cancelled AND cancelled_at IS NOT NULL AND cancellation_reason IS NOT NULL "
            "AND cancellation_reason ~ '[^[:space:]]') OR "
            "(NOT is_cancelled AND cancelled_at IS NULL AND cancelled_by IS NULL AND cancellation_reason IS NULL)",
            name=op.f('ck_financing_deposits_cancellation'),
        ),
        sa.CheckConstraint('number > 0 AND amount_bs > 0 AND bcv_rate > 0',
                           name=op.f('ck_financing_deposits_positive_values')),
        sa.ForeignKeyConstraint(['account_id'], ['cash_accounts.id'],
                                name=op.f('fk_financing_deposits_account_id_cash_accounts'),
                                ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['cancelled_by'], ['users.id'],
                                name=op.f('fk_financing_deposits_cancelled_by_users'),
                                ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['created_by'], ['users.id'],
                                name=op.f('fk_financing_deposits_created_by_users'),
                                ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['provider_id'], ['financing_providers.id'],
                                name=op.f('fk_financing_deposits_provider_id_financing_providers'),
                                ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'],
                                name=op.f('fk_financing_deposits_tenant_id_tenants'),
                                ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_financing_deposits')),
        sa.UniqueConstraint('tenant_id', 'number', name=op.f('uq_financing_deposits_tenant_id_number'))
    )
    op.create_index(op.f('ix_financing_deposits_account_id'), 'financing_deposits', ['account_id'])

    op.create_table('financing_deposit_lines',
        sa.Column('deposit_id', sa.Uuid(), nullable=False),
        sa.Column('sale_id', sa.Uuid(), nullable=False),
        sa.Column('installment_id', sa.Uuid(), nullable=False),
        sa.Column('reference', sa.String(80), nullable=True),
        sa.Column('customer_name', sa.String(200), nullable=False),
        sa.Column('number', sa.Integer(), nullable=False),
        sa.Column('amount_usd', sa.Numeric(20, 4), nullable=False),
        sa.Column('gross_bs', sa.Numeric(20, 4), nullable=False),
        sa.Column('withheld_bs', sa.Numeric(20, 4), nullable=False),
        sa.Column('expected_commission_usd', sa.Numeric(20, 4), nullable=False),
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.CheckConstraint('number > 0 AND amount_usd > 0 AND gross_bs >= 0 AND expected_commission_usd >= 0',
                           name=op.f('ck_financing_deposit_lines_valid_installment')),
        sa.ForeignKeyConstraint(['deposit_id'], ['financing_deposits.id'],
                                name=op.f('fk_financing_deposit_lines_deposit_id_financing_deposits'),
                                ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_financing_deposit_lines')),
        sa.UniqueConstraint('deposit_id', 'installment_id', name=op.f('uq_financing_deposit_lines_deposit_id_installment_id'))
    )

    op.create_table('financed_installment_parts',
        sa.Column('installment_id', sa.Uuid(), nullable=False),
        sa.Column('currency', sa.String(3), nullable=False),
        sa.Column('amount', sa.Numeric(20, 4), nullable=False),
        sa.Column('amount_usd', sa.Numeric(20, 4), nullable=False),
        sa.Column('payment_method', sa.String(40), nullable=False),
        sa.Column('bank', sa.String(80), nullable=True),
        sa.Column('reference', sa.String(80), nullable=True),
        sa.Column('account_id', sa.Uuid(), nullable=True),
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.CheckConstraint("currency IN ('VES', 'USD') AND amount > 0 AND amount_usd >= 0",
                           name=op.f('ck_financed_installment_parts_payment')),
        sa.ForeignKeyConstraint(['account_id'], ['cash_accounts.id'],
                                name=op.f('fk_financed_installment_parts_account_id_cash_accounts'),
                                ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['installment_id'], ['financed_installments.id'],
                                name=op.f('fk_financed_installment_parts_installment_id_financed_installments'),
                                ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_financed_installment_parts'))
    )
    op.create_index(op.f('ix_financed_installment_parts_installment_id'), 'financed_installment_parts', ['installment_id'])
    op.create_index(op.f('ix_financed_installment_parts_account_id'), 'financed_installment_parts', ['account_id'])

    # Exigir responsable al anular sin impedir el SET NULL al eliminar un usuario después.
    op.execute("""
        CREATE FUNCTION require_financing_deposit_actor() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF NEW.is_cancelled AND NEW.cancelled_by IS NULL
               AND (TG_OP = 'INSERT' OR NOT OLD.is_cancelled) THEN
                RAISE EXCEPTION 'La anulación requiere un responsable' USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER financing_deposit_actor BEFORE INSERT OR UPDATE OF is_cancelled
        ON financing_deposits FOR EACH ROW EXECUTE FUNCTION require_financing_deposit_actor()
    """)
    op.execute("""
        CREATE FUNCTION protect_financing_deposit_lines() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'El detalle histórico del depósito es inmutable' USING ERRCODE = '23514';
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER immutable_financing_deposit_lines BEFORE UPDATE OR DELETE OR TRUNCATE
        ON financing_deposit_lines FOR EACH STATEMENT EXECUTE FUNCTION protect_financing_deposit_lines()
    """)

    op.add_column('financed_installments', sa.Column('deposit_id', sa.Uuid(), nullable=True))
    op.add_column('financed_installments', sa.Column('withheld_bs', sa.Numeric(20, 4), nullable=True))
    op.create_foreign_key(op.f('fk_financed_installments_deposit_id_financing_deposits'),
                          'financed_installments', 'financing_deposits', ['deposit_id'], ['id'], ondelete='RESTRICT')
    op.create_index(op.f('ix_financed_installments_deposit_id'), 'financed_installments', ['deposit_id'])
    op.create_check_constraint(
        op.f('ck_financed_installments_deposit_payment'), 'financed_installments',
        "(deposit_id IS NULL AND withheld_bs IS NULL) OR "
        "(deposit_id IS NOT NULL AND withheld_bs IS NOT NULL AND number > 0 AND account_id IS NULL)",
    )
    op.add_column('sales_documents', sa.Column('igtf_base', sa.Numeric(20, 4), nullable=True))
    op.create_check_constraint(op.f('ck_sales_documents_igtf_base_nonnegative'), 'sales_documents', 'igtf_base >= 0')


def downgrade():
    op.drop_constraint(op.f('ck_sales_documents_igtf_base_nonnegative'), 'sales_documents', type_='check')
    op.drop_column('sales_documents', 'igtf_base')
    op.drop_constraint(op.f('ck_financed_installments_deposit_payment'), 'financed_installments', type_='check')
    op.drop_index(op.f('ix_financed_installments_deposit_id'), 'financed_installments')
    op.drop_constraint(op.f('fk_financed_installments_deposit_id_financing_deposits'),
                       'financed_installments', type_='foreignkey')
    op.drop_column('financed_installments', 'withheld_bs')
    op.drop_column('financed_installments', 'deposit_id')
    op.execute('DROP TRIGGER immutable_financing_deposit_lines ON financing_deposit_lines')
    op.execute('DROP FUNCTION protect_financing_deposit_lines()')
    op.execute('DROP TRIGGER financing_deposit_actor ON financing_deposits')
    op.execute('DROP FUNCTION require_financing_deposit_actor()')
    op.drop_index(op.f('ix_financed_installment_parts_account_id'), table_name='financed_installment_parts')
    op.drop_index(op.f('ix_financed_installment_parts_installment_id'), table_name='financed_installment_parts')
    op.drop_table('financed_installment_parts')
    op.drop_table('financing_deposit_lines')
    op.drop_index(op.f('ix_financing_deposits_account_id'), table_name='financing_deposits')
    op.drop_table('financing_deposits')
