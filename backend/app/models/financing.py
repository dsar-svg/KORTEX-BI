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
    commission_base_usd: Mapped[Decimal | None] = mapped_column(MONEY)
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


class FinancingDeposit(Identity, TenantScoped, Base):
    __tablename__ = "financing_deposits"
    __table_args__ = (
        sa.UniqueConstraint("tenant_id", "number"),
        sa.CheckConstraint("number > 0 AND amount_bs > 0 AND bcv_rate > 0", name="positive_values"),
        sa.CheckConstraint(
            "(is_cancelled AND cancelled_at IS NOT NULL AND cancellation_reason IS NOT NULL "
            "AND cancellation_reason ~ '[^[:space:]]') OR "
            "(NOT is_cancelled AND cancelled_at IS NULL AND cancelled_by IS NULL AND cancellation_reason IS NULL)",
            name="cancellation",
        ),
    )

    provider_id: Mapped[UUID] = mapped_column(sa.ForeignKey("financing_providers.id", ondelete="RESTRICT"))
    number: Mapped[int]
    deposit_date: Mapped[date]
    account_id: Mapped[UUID] = mapped_column(sa.ForeignKey("cash_accounts.id", ondelete="RESTRICT"), index=True)
    amount_bs: Mapped[Decimal] = mapped_column(MONEY)
    bcv_rate: Mapped[Decimal] = mapped_column(RATE)
    reference: Mapped[str | None] = mapped_column(sa.String(80))
    notes: Mapped[str | None] = mapped_column(sa.String(500))
    is_cancelled: Mapped[bool] = mapped_column(server_default=sa.false())
    cancelled_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    cancelled_by: Mapped[UUID | None] = mapped_column(sa.ForeignKey("users.id", ondelete="SET NULL"))
    cancellation_reason: Mapped[str | None] = mapped_column(sa.String(500))
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), server_default=sa.func.now())
    created_by: Mapped[UUID | None] = mapped_column(sa.ForeignKey("users.id", ondelete="SET NULL"))


class FinancingDepositLine(Identity, Base):
    """Historial inmutable. Los UUID de origen sobreviven al borrado de una venta manual."""
    __tablename__ = "financing_deposit_lines"
    __table_args__ = (
        sa.UniqueConstraint("deposit_id", "installment_id"),
        sa.CheckConstraint("number > 0 AND amount_usd > 0 AND gross_bs >= 0 AND expected_commission_usd >= 0",
                           name="valid_installment"),
    )

    deposit_id: Mapped[UUID] = mapped_column(sa.ForeignKey("financing_deposits.id", ondelete="RESTRICT"))
    sale_id: Mapped[UUID]
    installment_id: Mapped[UUID]
    reference: Mapped[str | None] = mapped_column(sa.String(80))
    customer_name: Mapped[str] = mapped_column(sa.String(200))
    number: Mapped[int]
    amount_usd: Mapped[Decimal] = mapped_column(MONEY)
    gross_bs: Mapped[Decimal] = mapped_column(MONEY)
    withheld_bs: Mapped[Decimal] = mapped_column(MONEY)  # negativo si hubo sobrante
    expected_commission_usd: Mapped[Decimal] = mapped_column(MONEY)


class FinancedInstallment(Identity, Base):
    """Cuota fijada en Bs con la tasa del día de la venta. La cuota 0 es la inicial."""
    __tablename__ = "financed_installments"
    __table_args__ = (
        sa.UniqueConstraint("sale_id", "number"),
        sa.CheckConstraint(
            "(deposit_id IS NULL AND withheld_bs IS NULL) OR "
            "(deposit_id IS NOT NULL AND withheld_bs IS NOT NULL AND number > 0 AND account_id IS NULL)",
            name="deposit_payment",
        ),
    )

    sale_id: Mapped[UUID] = mapped_column(sa.ForeignKey("financed_sales.id", ondelete="CASCADE"))
    number: Mapped[int]
    due_date: Mapped[date]
    amount_usd: Mapped[Decimal] = mapped_column(MONEY)  # la cuota se fija en USD; se paga en Bs a la tasa BCV del día
    amount_bs: Mapped[Decimal] = mapped_column(MONEY)
    historical_rate: Mapped[Decimal | None] = mapped_column(RATE)
    historical_withheld_bs: Mapped[Decimal | None] = mapped_column(MONEY)
    paid_date: Mapped[date | None]
    paid_bs: Mapped[Decimal | None] = mapped_column(MONEY)
    payment_method: Mapped[str | None] = mapped_column(sa.String(40))
    bank: Mapped[str | None] = mapped_column(sa.String(80))
    reference: Mapped[str | None] = mapped_column(sa.String(80))
    # Lo que entró de verdad (moneda, monto y cuenta): con cuenta, el cobro cuenta en Tesorería
    currency: Mapped[str | None] = mapped_column(sa.String(3))
    paid_amount: Mapped[Decimal | None] = mapped_column(MONEY)
    account_id: Mapped[UUID | None] = mapped_column(sa.ForeignKey("cash_accounts.id", ondelete="RESTRICT"), index=True)
    deposit_id: Mapped[UUID | None] = mapped_column(sa.ForeignKey("financing_deposits.id", ondelete="RESTRICT"), index=True)
    withheld_bs: Mapped[Decimal | None] = mapped_column(MONEY)


class FinancedInstallmentPart(Identity, Base):
    """Partes adicionales del pago de la inicial."""
    __tablename__ = "financed_installment_parts"
    __table_args__ = (
        sa.CheckConstraint("currency IN ('VES', 'USD') AND amount > 0 AND amount_usd >= 0", name="payment"),
    )

    installment_id: Mapped[UUID] = mapped_column(sa.ForeignKey("financed_installments.id", ondelete="CASCADE"), index=True)
    currency: Mapped[str] = mapped_column(sa.String(3))
    amount: Mapped[Decimal] = mapped_column(MONEY)
    amount_usd: Mapped[Decimal] = mapped_column(MONEY)
    payment_method: Mapped[str] = mapped_column(sa.String(40))
    bank: Mapped[str | None] = mapped_column(sa.String(80))
    reference: Mapped[str | None] = mapped_column(sa.String(80))
    account_id: Mapped[UUID | None] = mapped_column(sa.ForeignKey("cash_accounts.id", ondelete="RESTRICT"), index=True)
