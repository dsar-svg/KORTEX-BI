"""Fecha del último conjunto de datos de la empresa demo."""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("tenants", sa.Column("demo_data_updated_at", sa.DateTime(timezone=True)))


def downgrade():
    op.drop_column("tenants", "demo_data_updated_at")
