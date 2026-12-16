from datetime import date, datetime
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Identity, TenantScoped


class HistoryBatch(Identity, TenantScoped, Base):
    __tablename__ = "history_batches"
    __table_args__ = (sa.Index("ix_history_batches_tenant", "tenant_id", "created_at"),)

    source: Mapped[str] = mapped_column(sa.String(80))
    kind: Mapped[str] = mapped_column(sa.String(20))
    cutoff: Mapped[date]
    digest: Mapped[str] = mapped_column(sa.String(64))
    summary: Mapped[dict] = mapped_column(JSONB)
    author: Mapped[UUID]
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), server_default=sa.func.now())
    reversed_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    reversed_by: Mapped[UUID | None]


class HistoryEntry(Identity, TenantScoped, Base):
    __tablename__ = "history_entries"
    __table_args__ = (sa.UniqueConstraint("tenant_id", "source", "kind", "external_id"),)

    batch_id: Mapped[UUID] = mapped_column(sa.ForeignKey("history_batches.id"), index=True)
    source: Mapped[str] = mapped_column(sa.String(80))
    kind: Mapped[str] = mapped_column(sa.String(20))
    external_id: Mapped[str] = mapped_column(sa.String(80))
    document: Mapped[str] = mapped_column(sa.String(80))
    sale_date: Mapped[date]
    data: Mapped[dict] = mapped_column(JSONB)
    financed_id: Mapped[UUID | None] = mapped_column(sa.ForeignKey("financed_sales.id"), unique=True)
    opening_id: Mapped[UUID | None] = mapped_column(sa.ForeignKey("sales_documents.id"), unique=True)
