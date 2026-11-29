from datetime import datetime
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Identity, TenantScoped


class NotificationState(Base):
    __tablename__ = "notification_state"

    tenant_id: Mapped[UUID] = mapped_column(sa.ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True)
    active_keys: Mapped[dict] = mapped_column(JSONB)


class NotificationDelivery(Identity, TenantScoped, Base):
    __tablename__ = "notification_deliveries"
    __table_args__ = (sa.Index("ix_notification_deliveries_pending", "next_attempt_at",
                              postgresql_where=sa.text("delivered_at IS NULL")),)

    alert_type: Mapped[str] = mapped_column(sa.String(32))
    summary: Mapped[dict] = mapped_column(JSONB)
    attempts: Mapped[int] = mapped_column(server_default="0")
    next_attempt_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), server_default=sa.func.now())
    delivered_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
