"""Liquidaciones de financiadoras y detalle histórico de las cuotas cubiertas."""
from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.access import business_today
from app.models import (CashAccount, FinancedInstallment, FinancedSale, FinancingDeposit,
                        FinancingDepositLine, FinancingProvider)
from app.services.documents import DocumentError, lock_tenant
from app.services.exchange_rates import RateBook
from app.services.financing import CENT, split_deposit


class DepositConflict(DocumentError):
    pass


def deposit_label(number: int) -> str:
    return f"LIQ-{number:05d}"


async def expected_commissions(db: AsyncSession, pairs) -> dict[UUID, Decimal]:
    """Prorratea la comisión de la venta completa entre sus cuotas, sin la inicial."""
    if not pairs:
        return {}
    totals = await db.execute(select(
        FinancedInstallment.sale_id, func.sum(FinancedInstallment.amount_usd),
        func.sum(FinancedInstallment.amount_usd).filter(FinancedInstallment.number > 0)
    ).where(FinancedInstallment.sale_id.in_({sale.id for _, sale in pairs})).group_by(FinancedInstallment.sale_id))
    bases = {sale_id: (total, financed) for sale_id, total, financed in totals}
    expected = {}
    for item, sale in pairs:
        total, financed = bases[sale.id]
        base = sale.commission_base_usd if sale.commission_base_usd is not None else total
        expected[item.id] = (base * sale.commission_pct / 100 * item.amount_usd / financed
                             if item.number > 0 and financed else Decimal(0))
    return expected


async def prepare_deposit(db: AsyncSession, tenant_id: UUID, provider_id: UUID, deposit_date: date,
                          amount_bs: Decimal, installment_ids: list[UUID], full: bool = True):
    if deposit_date > business_today():
        raise DocumentError("La fecha del depósito no puede ser futura.")
    if amount_bs <= 0 or amount_bs != amount_bs.quantize(CENT):
        raise DocumentError("Indica un monto positivo en Bs con hasta dos decimales.")
    if not installment_ids or len(set(installment_ids)) != len(installment_ids):
        raise DocumentError("Selecciona cuotas sin repetir.")
    rate = (await RateBook.load(db)).get("bcv", deposit_date)
    if not rate:
        raise DocumentError(f"No hay tasa BCV para el {deposit_date:%d/%m/%Y}.")
    query = (select(FinancedInstallment, FinancedSale)
             .join(FinancedSale, FinancedSale.id == FinancedInstallment.sale_id)
             .join(FinancingProvider, FinancingProvider.id == FinancedSale.provider_id)
             .where(FinancedSale.tenant_id == tenant_id, FinancingProvider.tenant_id == tenant_id,
                    FinancedSale.provider_id == provider_id, FinancedInstallment.number > 0,
                    FinancedInstallment.id.in_(installment_ids))
             .order_by(FinancedInstallment.due_date, FinancedSale.id, FinancedInstallment.number)
             .execution_options(populate_existing=True))
    pairs = (await db.execute(query)).all()
    if len(pairs) != len(installment_ids):
        raise DocumentError("Selecciona solo cuotas de la financiadora, sin incluir la inicial.")
    for item, sale in pairs:
        if item.paid_date or item.deposit_id:
            raise DepositConflict(f"La cuota {item.number} de {sale.reference or sale.customer_name} ya se cobró.")
        if deposit_date < sale.sale_date:
            raise DocumentError(f"El depósito es anterior a la venta de {sale.customer_name}.")
    expected = await expected_commissions(db, pairs) if full else {}
    return rate, pairs, expected


async def create_deposit(db: AsyncSession, tenant_id: UUID, user_id: UUID | None, provider_id: UUID,
                         deposit_date: date, account_id: UUID, amount_bs: Decimal, reference: str | None,
                         notes: str | None, installment_ids: list[UUID]) -> FinancingDeposit:
    await lock_tenant(db, tenant_id)
    account = await db.get(CashAccount, account_id, populate_existing=True)
    if not account or account.tenant_id != tenant_id or not account.is_active or account.currency != "VES":
        raise DocumentError("Selecciona una cuenta activa en bolívares de la empresa.")
    rate, pairs, expected = await prepare_deposit(db, tenant_id, provider_id, deposit_date, amount_bs, installment_ids)
    amounts = split_deposit([item.amount_usd for item, _ in pairs], rate, amount_bs)
    await db.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"liq:{tenant_id}"))))
    last = await db.scalar(select(func.max(FinancingDeposit.number)).where(FinancingDeposit.tenant_id == tenant_id))
    deposit = FinancingDeposit(tenant_id=tenant_id, provider_id=provider_id, number=(last or 0) + 1,
                               account_id=account_id, deposit_date=deposit_date, amount_bs=amount_bs,
                               bcv_rate=rate, reference=reference, notes=notes, created_by=user_id)
    db.add(deposit)
    await db.flush()
    for (item, sale), (gross, withheld) in zip(pairs, amounts, strict=True):
        db.add(FinancingDepositLine(deposit_id=deposit.id, sale_id=sale.id, installment_id=item.id,
                                    customer_name=sale.customer_name, reference=sale.reference, number=item.number,
                                    amount_usd=item.amount_usd, gross_bs=gross, withheld_bs=withheld,
                                    expected_commission_usd=expected[item.id]))
        item.paid_date, item.paid_bs = deposit_date, gross
        item.deposit_id, item.withheld_bs = deposit.id, withheld
        item.currency, item.paid_amount, item.account_id = "VES", gross, None
        item.payment_method, item.bank, item.reference = "Depósito de financiadora", account.name[:80], reference
    await db.flush()
    return deposit


async def cancel_deposit(db: AsyncSession, deposit: FinancingDeposit, user_id: UUID, reason: str) -> None:
    await lock_tenant(db, deposit.tenant_id)
    await db.refresh(deposit)
    if deposit.is_cancelled:
        raise DocumentError("El depósito ya está anulado.")
    if not reason.strip() or len(reason.strip()) > 500:
        raise DocumentError("Indica el motivo de anulación en hasta 500 caracteres.")
    deposit.is_cancelled, deposit.cancelled_at = True, datetime.now(UTC)
    deposit.cancelled_by, deposit.cancellation_reason = user_id, reason.strip()
    for item in await db.scalars(select(FinancedInstallment).where(FinancedInstallment.deposit_id == deposit.id)):
        item.paid_date = item.paid_bs = item.payment_method = item.bank = item.reference = None
        item.currency = item.paid_amount = item.account_id = item.deposit_id = item.withheld_bs = None
    await db.flush()


if __name__ == "__main__":
    assert deposit_label(7) == "LIQ-00007"
