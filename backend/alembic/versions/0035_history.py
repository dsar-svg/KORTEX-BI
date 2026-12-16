"""Historical sales, financing imports and settlement evidence."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0035"
down_revision = "0034"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("history_batches",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source", sa.String(80), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("cutoff", sa.Date(), nullable=False),
        sa.Column("digest", sa.String(64), nullable=False),
        sa.Column("summary", JSONB(), nullable=False),
        sa.Column("author", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("reversed_at", sa.DateTime(timezone=True)),
        sa.Column("reversed_by", sa.Uuid()))
    op.create_index("ix_history_batches_tenant", "history_batches", ["tenant_id", "created_at"])
    op.create_table("history_entries",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("batch_id", sa.Uuid(), sa.ForeignKey("history_batches.id"), nullable=False),
        sa.Column("source", sa.String(80), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("external_id", sa.String(80), nullable=False),
        sa.Column("document", sa.String(80), nullable=False),
        sa.Column("sale_date", sa.Date(), nullable=False),
        sa.Column("data", JSONB(), nullable=False),
        sa.Column("financed_id", sa.Uuid(), sa.ForeignKey("financed_sales.id"), unique=True),
        sa.Column("opening_id", sa.Uuid(), sa.ForeignKey("sales_documents.id"), unique=True),
        sa.UniqueConstraint("tenant_id", "source", "kind", "external_id"))
    op.create_index("ix_history_entries_batch_id", "history_entries", ["batch_id"])
    op.add_column("financed_sales", sa.Column("commission_base_usd", sa.Numeric(20, 4)))
    op.add_column("financed_installments", sa.Column("historical_rate", sa.Numeric(20, 6)))
    op.add_column("financed_installments", sa.Column("historical_withheld_bs", sa.Numeric(20, 4)))


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT EXISTS(SELECT 1 FROM history_batches)")):
        raise RuntimeError("Hay lotes de migración. Conserva el historial y restaura desde respaldo.")
    op.drop_column("financed_installments", "historical_withheld_bs")
    op.drop_column("financed_installments", "historical_rate")
    op.drop_column("financed_sales", "commission_base_usd")
    op.drop_table("history_entries")
    op.drop_table("history_batches")
