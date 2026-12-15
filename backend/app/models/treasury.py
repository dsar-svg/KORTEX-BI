"""Tesorería: cuentas de caja y bancos, gastos y cierres de caja diarios."""
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Identity, TenantScoped
from app.models.financing import RATE
from app.models.unified import MONEY


class CashAccount(Identity, TenantScoped, Base):
    __tablename__ = "cash_accounts"
    __table_args__ = (sa.UniqueConstraint("tenant_id", "name"),)

    name: Mapped[str] = mapped_column(sa.String(80))  # el banco de cada cobro guarda este nombre en 80 caracteres
    currency: Mapped[str] = mapped_column(sa.String(3))  # USD o VES
    kind: Mapped[str] = mapped_column(sa.String(10))  # cash | bank
    opening_balance: Mapped[Decimal] = mapped_column(MONEY, server_default="0")
    is_active: Mapped[bool] = mapped_column(server_default=sa.true())


class Expense(Identity, TenantScoped, Base):
    __tablename__ = "expenses"
    __table_args__ = (sa.UniqueConstraint("tenant_id", "number"), sa.UniqueConstraint("tenant_id", "attempt_id"),
                      sa.Index("ix_expenses_tenant_date", "tenant_id", "spent_date"))

    number: Mapped[int]
    account_id: Mapped[UUID] = mapped_column(sa.ForeignKey("cash_accounts.id", ondelete="RESTRICT"), index=True)
    spent_date: Mapped[date]
    currency: Mapped[str] = mapped_column(sa.String(3))
    amount: Mapped[Decimal] = mapped_column(MONEY)
    exchange_rate: Mapped[Decimal] = mapped_column(RATE)
    amount_usd: Mapped[Decimal] = mapped_column(MONEY)
    category: Mapped[str | None] = mapped_column(sa.String(80))
    description: Mapped[str] = mapped_column(sa.String(300))
    is_cancelled: Mapped[bool] = mapped_column(server_default=sa.false())
    attempt_id: Mapped[str | None] = mapped_column(sa.String(64))  # un reintento tras perder la respuesta no duplica
    attempt_payload: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), server_default=sa.func.now())
    updated_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))


class CashClosing(Identity, TenantScoped, Base):
    __tablename__ = "cash_closings"
    __table_args__ = (sa.UniqueConstraint("tenant_id", "account_id", "closing_date"),)

    account_id: Mapped[UUID] = mapped_column(sa.ForeignKey("cash_accounts.id", ondelete="CASCADE"))
    closing_date: Mapped[date]
    counted_amount: Mapped[Decimal] = mapped_column(MONEY)
    expected_amount: Mapped[Decimal] = mapped_column(MONEY)  # saldo esperado al cerrar: la diferencia histórica no cambia si luego entran movimientos retroactivos
    note: Mapped[str | None] = mapped_column(sa.String(300))
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), server_default=sa.func.now())
