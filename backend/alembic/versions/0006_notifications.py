"""Preferencias y cola de notificaciones."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("email_digest_frequency", sa.String(6), server_default="none", nullable=False))
    op.add_column("users", sa.Column("email_alerts_enabled", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.create_table("notification_state",
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("active_keys", JSONB(), nullable=False),
    )
    op.create_table("notification_deliveries",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("alert_type", sa.String(32), nullable=False),
        sa.Column("summary", JSONB(), nullable=False),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("delivered_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_notification_deliveries_pending", "notification_deliveries", ["next_attempt_at"],
                    postgresql_where=sa.text("delivered_at IS NULL"))
    op.execute("""
        UPDATE users SET allowed_modules = allowed_modules || '["clientes"]'::jsonb
        WHERE role = 'sales_rep' AND allowed_modules ? 'ventas' AND NOT allowed_modules ? 'clientes'
    """)


def downgrade():
    op.execute("UPDATE users SET allowed_modules = allowed_modules - 'clientes' WHERE allowed_modules ? 'clientes'")
    op.drop_table("notification_deliveries")
    op.drop_table("notification_state")
    op.drop_column("users", "email_alerts_enabled")
    op.drop_column("users", "email_digest_frequency")
