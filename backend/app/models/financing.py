from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Identity, TenantScoped
from app.models.unified import MONEY

RATE = sa.Numeric(20, 6)


class ExchangeRate(Base):
    """Bs por USD (BCV) o por USDT (Binance P2P) de cada día. Es común a todas las empresas."""
    __tablename__ = "exchange_rates"

    source: Mapped[str] = mapped_column(sa.String(20), primary_key=True)
    rate_date: Mapped[date] = mapped_column(primary_key=True)
    rate: Mapped[Decimal] = mapped_column(RATE)
    fetched_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), server_default=sa.func.now())


class FinancingProvider(Identity, TenantScoped, Base):
    __tablename__ = "financing_providers"
    __table_args__ = (sa.UniqueConstraint("tenant_id", "name"),)

    name: Mapped[str] = mapped_column(sa.String(80))
    commission_pct: Mapped[Decimal] = mapped_column(sa.Numeric(6, 3), server_default="0")
    down_payment_pct: Mapped[Decimal] = mapped_column(sa.Numeric(6, 3), server_default="0")
    installments: Mapped[int] = mapped_column(server_default="3")
    interval_days: Mapped[int] = mapped_column(server_default="14")
    # Condiciones según el nivel del cliente en la app: [{"name", "down_payment_pct", "installments": [3, 6]}]
    levels: Mapped[list[dict]] = mapped_column(JSONB, default=list, server_default=sa.text("'[]'::jsonb"))


class FinancedSale(Identity, TenantScoped, Base):
    __tablename__ = "financed_sales"
    __table_args__ = (sa.Index("ix_financed_sales_tenant_date", "tenant_id", "sale_date"),)

    provider_id: Mapped[UUID] = mapped_column(sa.ForeignKey("financing_providers.id", ondelete="RESTRICT"))
    reference: Mapped[str | None] = mapped_column(sa.String(80))
    customer_name: Mapped[str] = mapped_column(sa.String(200))
    sale_date: Mapped[date]
    commission_pct: Mapped[Decimal] = mapped_column(sa.Numeric(6, 3))
    base_rate: Mapped[Decimal] = mapped_column(RATE)
    level: Mapped[str | None] = mapped_column(sa.String(60))  # nivel del cliente en la app al comprar
    provider_ref: Mapped[str | None] = mapped_column(sa.String(80))  # número de orden en la financiadora
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), server_default=sa.func.now())


class FinancedSaleLine(Identity, Base):
    __tablename__ = "financed_sale_lines"

    sale_id: Mapped[UUID] = mapped_column(sa.ForeignKey("financed_sales.id", ondelete="CASCADE"), index=True)
    sku: Mapped[str | None] = mapped_column(sa.String(80))
    product_name: Mapped[str] = mapped_column(sa.String(200))
    quantity: Mapped[Decimal] = mapped_column(MONEY)
    unit_price: Mapped[Decimal] = mapped_column(MONEY)
    unit_cost: Mapped[Decimal] = mapped_column(MONEY)


class FinancedInstallment(Identity, Base):
    """Cuota fijada en Bs con la tasa del día de la venta. La cuota 0 es la inicial."""
    __tablename__ = "financed_installments"
    __table_args__ = (sa.UniqueConstraint("sale_id", "number"),)

    sale_id: Mapped[UUID] = mapped_column(sa.ForeignKey("financed_sales.id", ondelete="CASCADE"))
    number: Mapped[int]
    due_date: Mapped[date]
    amount_usd: Mapped[Decimal] = mapped_column(MONEY)  # la cuota se fija en USD; se paga en Bs a la tasa BCV del día
    amount_bs: Mapped[Decimal] = mapped_column(MONEY)
    paid_date: Mapped[date | None]
    paid_bs: Mapped[Decimal | None] = mapped_column(MONEY)
    payment_method: Mapped[str | None] = mapped_column(sa.String(40))
    bank: Mapped[str | None] = mapped_column(sa.String(80))
    reference: Mapped[str | None] = mapped_column(sa.String(80))
    # Lo que entró de verdad (moneda, monto y cuenta): con cuenta, el cobro cuenta en Tesorería
    currency: Mapped[str | None] = mapped_column(sa.String(3))
    paid_amount: Mapped[Decimal | None] = mapped_column(MONEY)
    account_id: Mapped[UUID | None] = mapped_column(sa.ForeignKey("cash_accounts.id", ondelete="RESTRICT"), index=True)
