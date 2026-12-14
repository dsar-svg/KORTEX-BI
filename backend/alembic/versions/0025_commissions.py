"""Comisiones por vendedor según tramos de margen de utilidad."""

from alembic import op
import sqlalchemy as sa


revision = '0025'
down_revision = '0024'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('commission_plans',
        sa.Column('salesperson', sa.String(length=120), nullable=False),
        sa.Column('salesperson_key', sa.String(length=120), nullable=False),
        sa.Column('valid_from', sa.Date(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('tenant_id', sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name=op.f('fk_commission_plans_tenant_id_tenants'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_commission_plans')),
        sa.UniqueConstraint('tenant_id', 'salesperson_key', 'valid_from', name=op.f('uq_commission_plans_tenant_id_salesperson_key_valid_from')),
    )

    op.create_table('commission_rules',
        sa.Column('plan_id', sa.Uuid(), nullable=False),
        sa.Column('min_margin_pct', sa.Numeric(precision=9, scale=3), nullable=False),
        sa.Column('commission_pct', sa.Numeric(precision=9, scale=3), nullable=False),
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.CheckConstraint('commission_pct >= 0 AND commission_pct <= 100', name=op.f('ck_commission_rules_commission_percentage')),
        sa.ForeignKeyConstraint(['plan_id'], ['commission_plans.id'], name=op.f('fk_commission_rules_plan_id_commission_plans'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_commission_rules')),
        sa.UniqueConstraint('plan_id', 'min_margin_pct', name=op.f('uq_commission_rules_plan_id_min_margin_pct')),
    )
    op.create_index(op.f('ix_commission_rules_plan_id'), 'commission_rules', ['plan_id'], unique=False)


def downgrade():
    op.drop_index(op.f('ix_commission_rules_plan_id'), table_name='commission_rules')
    op.drop_table('commission_rules')
    op.drop_table('commission_plans')
