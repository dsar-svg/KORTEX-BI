"""Cupo compartido del agente y paquetes mensuales de Estratega."""

from alembic import op
import sqlalchemy as sa

revision = "0034"
down_revision = "0033"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("tenants", sa.Column("ai_packages", sa.Integer(), nullable=False, server_default="0"))
    op.create_check_constraint("ai_packages", "tenants", "ai_packages >= 0 AND (ai_packages = 0 OR plan_tier = 'estratega')")
    op.create_table(
        "agent_queries",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("business_day", sa.Date(), nullable=False),
        sa.Column("reserved_until", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_agent_queries_tenant_day", "agent_queries", ["tenant_id", "business_day"])


def downgrade():
    op.drop_table("agent_queries")
    op.drop_constraint("ai_packages", "tenants", type_="check")
    op.drop_column("tenants", "ai_packages")
