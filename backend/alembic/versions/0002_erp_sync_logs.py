"""Historial operativo de sincronización."""

from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "erp_sync_logs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("connection_id", sa.Uuid(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("action", sa.String(24), nullable=False),
        sa.Column("succeeded", sa.Boolean(), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["connection_id"], ["erp_connections.id"], ondelete="CASCADE",
            name="fk_erp_sync_logs_connection_id_erp_connections",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_erp_sync_logs"),
    )
    op.create_index("ix_erp_sync_logs_connection_id", "erp_sync_logs", ["connection_id"])


def downgrade():
    op.drop_table("erp_sync_logs")
