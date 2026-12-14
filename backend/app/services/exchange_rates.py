"""Tasas diarias: BCV oficial (Bs/USD) y Binance P2P (Bs/USDT, mediana de anuncios)."""
import asyncio
import logging
import re
import ssl
from bisect import bisect_right
from datetime import date, timedelta
from decimal import Decimal
from statistics import median

import httpx
from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.access import business_today
from app.core.db import Session
from app.models import ExchangeRate

log = logging.getLogger(__name__)
SOURCES = ("bcv", "binance")
BCV_URL = "https://www.bcv.org.ve/"
BINANCE_URL = "https://p2p.binance.com/bapi/c2c/v2/friendly/c2c/adv/search"


def parse_bcv(html: str) -> tuple[date, Decimal]:
    rate = re.search(r'id="dolar".*?<strong[^>]*>\s*([\d.,]+)\s*</strong>', html, re.S)
    day = re.search(r'Fecha Valor:.*?content="(\d{4}-\d{2}-\d{2})', html, re.S)
    if not rate or not day:
        raise ValueError("La página del BCV cambió de formato.")
    return date.fromisoformat(day.group(1)), Decimal(rate.group(1).replace(".", "").replace(",", "."))


def parse_binance(payload: dict) -> Decimal:
    prices = [Decimal(item["adv"]["price"]) for item in payload.get("data") or []]
    if not prices:
        raise ValueError("Binance P2P no devolvió anuncios USDT/VES.")
    return median(prices)


async def fetch_bcv(client: httpx.AsyncClient) -> tuple[date, Decimal]:
    try:
        response = await client.get(BCV_URL)
    except httpx.ConnectError as error:
        if not isinstance(error.__cause__, ssl.SSLError) and "CERTIFICATE" not in str(error):
            raise
        # shortcut: el BCV publica una cadena de certificados incompleta; se acepta sin verificar porque
        # solo se lee una tasa pública. Quitar si el BCV corrige su certificado.
        log.warning("Certificado del BCV inválido; se lee sin verificar.")
        async with httpx.AsyncClient(verify=False, timeout=client.timeout, headers=client.headers) as insecure:
            response = await insecure.get(BCV_URL)
    response.raise_for_status()
    return parse_bcv(response.text)


async def fetch_binance(client: httpx.AsyncClient) -> Decimal:
    response = await client.post(BINANCE_URL, json={
        "asset": "USDT", "fiat": "VES", "tradeType": "BUY", "page": 1, "rows": 10, "payTypes": [], "publisherType": None})
    response.raise_for_status()
    return parse_binance(response.json())


async def save(db: AsyncSession, source: str, day: date, rate: Decimal, overwrite: bool = True):
    statement = insert(ExchangeRate).values(source=source, rate_date=day, rate=rate)
    if not overwrite:  # la descarga automática nunca cambia una tasa ya guardada (por ejemplo, una cargada a mano)
        await db.execute(statement.on_conflict_do_nothing())
        return
    await db.execute(statement.on_conflict_do_update(
        index_elements=["source", "rate_date"], set_={"rate": statement.excluded.rate, "fetched_at": statement.excluded.fetched_at}))


async def refresh_rates() -> dict[str, str]:
    """Descarga las tasas que falten hoy. Devuelve el resultado por fuente para mostrarlo a soporte."""
    today = business_today()
    result = {}
    async with Session() as db, httpx.AsyncClient(timeout=20, headers={"User-Agent": "Mozilla/5.0"}) as client:
        # BCV publica con fecha valor adelantada; Binance es del día: una tasa futura de Binance no cubre hoy
        stored = set(await db.scalars(select(ExchangeRate.source).where(or_(
            ExchangeRate.rate_date == today, (ExchangeRate.source == "bcv") & (ExchangeRate.rate_date >= today)))))
        for source in SOURCES:
            if source in stored:
                result[source] = "al día"
                continue
            try:
                if source == "bcv":
                    day, rate = await fetch_bcv(client)
                else:
                    day, rate = today, await fetch_binance(client)
                rate = rate.quantize(Decimal("0.000001")) if rate.is_finite() else rate  # la precisión de la columna
                # el BCV publica con «fecha valor» del siguiente día hábil: se admiten hasta 4 días adelante (fin de semana y feriado)
                if day > today + timedelta(days=4) or not rate.is_finite() or rate <= 0 or rate >= Decimal("1e14"):
                    raise ValueError(f"tasa {rate} del {day:%d/%m/%Y} no válida")
                last = await db.scalar(select(ExchangeRate.rate).where(ExchangeRate.source == source, ExchangeRate.rate_date <= day)
                                       .order_by(ExchangeRate.rate_date.desc()).limit(1))
                if last and abs(rate / last - 1) > Decimal("0.25"):
                    # el BCV se lee sin verificar su certificado: una tasa fuera de rango no se publica sin revisión
                    raise ValueError(f"la tasa {rate} varía más de 25 % frente a la anterior ({last}); cárgala a mano si es correcta")
                await save(db, source, day, rate, overwrite=False)
                result[source] = f"{rate} ({day:%d/%m/%Y})"
            except Exception as error:  # una fuente caída no debe frenar la otra
                log.warning("No se pudo descargar la tasa %s: %s", source, error)
                result[source] = f"error: {error}"
        await db.commit()
    return result


async def rates_worker():
    while True:
        await refresh_rates()
        await asyncio.sleep(3600)


class RateBook:
    """Tasa vigente de un día: la última publicada en esa fecha o antes (fines de semana y feriados).
    Si no hay ninguna en esa fecha ni antes, se usa la más cercana publicada hasta 4 días después:
    el BCV adelanta la «fecha valor» al siguiente día hábil, y esa es la tasa que rige esos días."""

    MAX_AHEAD = timedelta(days=4)

    def __init__(self, rows: list[ExchangeRate]):
        self.days: dict[str, list[date]] = {source: [] for source in SOURCES}
        self.values: dict[str, list[Decimal]] = {source: [] for source in SOURCES}
        for row in sorted(rows, key=lambda item: item.rate_date):
            self.days.setdefault(row.source, []).append(row.rate_date)
            self.values.setdefault(row.source, []).append(row.rate)

    def get(self, source: str, day: date) -> Decimal | None:
        days = self.days.get(source, [])
        index = bisect_right(days, day)
        # Binance cotiza todos los días: una cotización de más de 4 días atrás no es la del cobro.
        if index and (source != "binance" or day - days[index - 1] <= self.MAX_AHEAD):
            return self.values[source][index - 1]
        if index:
            return None
        # Hacia adelante solo el BCV: publica la «fecha valor» adelantada; una cotización futura de
        # Binance no cubre el día (es la tasa del momento del cobro).
        if source == "bcv" and days and days[0] - day <= self.MAX_AHEAD:
            return self.values[source][0]
        return None

    @classmethod
    async def load(cls, db: AsyncSession) -> "RateBook":
        return cls(list(await db.scalars(select(ExchangeRate))))


if __name__ == "__main__":  # autoprueba de los lectores y de la tasa vigente
    html = ('<div id="dolar"><span> USD</span><strong class="strong-tb"> 36,53250000 </strong></div>'
            '<div>Fecha Valor: <span class="date-display-single" content="2026-12-10T00:00:00-04:00">x</span></div>')
    assert parse_bcv(html) == (date(2026, 12, 10), Decimal("36.53250000"))
    assert parse_binance({"data": [{"adv": {"price": p}} for p in ("10", "12", "11")]}) == Decimal("11")
    book = RateBook([ExchangeRate(source="bcv", rate_date=date(2026, 12, 4), rate=Decimal(5)),
                     ExchangeRate(source="bcv", rate_date=date(2026, 12, 8), rate=Decimal(6))])
    assert book.get("bcv", date(2026, 12, 6)) == 5 and book.get("bcv", date(2026, 12, 9)) == 6
    assert book.get("bcv", date(2026, 12, 1)) == 5 and book.get("bcv", date(2026, 11, 28)) is None
    assert book.get("binance", date(2026, 12, 9)) is None
    ahead = RateBook([ExchangeRate(source="bcv", rate_date=date(2026, 12, 15), rate=Decimal(7))])
    assert ahead.get("bcv", date(2026, 12, 12)) == 7 and ahead.get("bcv", date(2026, 12, 11)) == 7
    assert ahead.get("bcv", date(2026, 12, 10)) is None
    crypto = RateBook([ExchangeRate(source="binance", rate_date=date(2026, 12, 15), rate=Decimal(7))])
    assert crypto.get("binance", date(2026, 12, 12)) is None  # la futura de Binance no cubre hoy
    assert crypto.get("binance", date(2026, 12, 15)) == 7
    print("ok")
