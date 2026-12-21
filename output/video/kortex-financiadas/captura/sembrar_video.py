"""Prepara la base kortex_video (copia de la local) para grabar el video de ventas financiadas.
Solo corre contra una base llamada kortex_video. Tasas ilustrativas del 1/10 al 8/12/2026 (antes no hay histórico)
y la muestra DEMO-FIN- de demo_service en Ferretería Industrial KÓRTEX.
Uso, desde backend: DATABASE_URL=...kortex_video python ../output/video/kortex-financiadas/captura/sembrar_video.py"""
import asyncio, math, os
from datetime import date, timedelta
from decimal import Decimal

assert os.environ.get("DATABASE_URL", "").endswith("/kortex_video"), "Solo para la base kortex_video"

from sqlalchemy import select, text  # noqa: E402
from sqlalchemy.dialects.postgresql import insert  # noqa: E402
from app.core.db import Session  # noqa: E402
from app.models import ExchangeRate, Tenant, User  # noqa: E402
from app.services.demo_service import publish_financed_demo  # noqa: E402

ANCHOR, START = date(2026, 12, 9), date(2026, 10, 1)


def series(day: date) -> tuple[Decimal | None, Decimal]:
    """BCV sube ~34 % y Binance ~44 % en el periodo: la brecha pasa de ~9 % a ~17 %."""
    n = (day - ANCHOR).days
    wobble = 1 + 0.006 * math.sin(n / 2.3)
    bcv = Decimal(937.35 * math.exp(0.00423 * n)).quantize(Decimal("0.0001"))
    binance = Decimal(1098.15 * math.exp(0.00533 * n) * wobble).quantize(Decimal("0.0001"))
    return (bcv if day.weekday() < 5 else None), binance


async def main():
    async with Session() as db:
        day = START
        while day < ANCHOR:
            bcv, binance = series(day)
            for source, rate in (("bcv", bcv), ("binance", binance)):
                if rate is not None:
                    await db.execute(insert(ExchangeRate).values(source=source, rate_date=day, rate=rate)
                                     .on_conflict_do_nothing())
            day += timedelta(days=1)
        tenant = await db.scalar(select(Tenant).join(User, User.tenant_id == Tenant.id)
                                 .where(User.email == "dueno@ferreteria.kortex.com"))
        print(tenant.company_name, tenant.plan_tier)
        await publish_financed_demo(db, tenant, date(2026, 12, 21))
        await db.commit()
        rows = await db.execute(text("select reference, sale_date from financed_sales where tenant_id=:t order by sale_date"),
                                {"t": tenant.id})
        print(rows.all())


asyncio.run(main())
