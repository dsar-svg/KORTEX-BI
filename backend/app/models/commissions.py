"""Reglas de comisión por vendedor y tramos de margen de utilidad."""
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Identity, TenantScoped

PERCENT = sa.Numeric(9, 3)


class CommissionPlan(Identity, TenantScoped, Base):
    __tablename__ = "commission_plans"
    __table_args__ = (sa.UniqueConstraint("tenant_id", "salesperson_key", "valid_from"),)

    salesperson: Mapped[str] = mapped_column(sa.String(120))
    salesperson_key: Mapped[str] = mapped_column(sa.Text)
    valid_from: Mapped[date]
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), server_default=sa.func.now())


class CommissionRule(Identity, Base):
    __tablename__ = "commission_rules"
    __table_args__ = (
        sa.UniqueConstraint("plan_id", "min_margin_pct"),
        sa.CheckConstraint("commission_pct >= 0 AND commission_pct <= 100", name="commission_percentage"),
    )

    plan_id: Mapped[UUID] = mapped_column(sa.ForeignKey("commission_plans.id", ondelete="CASCADE"), index=True)
    min_margin_pct: Mapped[Decimal] = mapped_column(PERCENT)
    commission_pct: Mapped[Decimal] = mapped_column(PERCENT)
