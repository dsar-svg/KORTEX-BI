from collections.abc import Iterable
from enum import StrEnum


class SalesChannel(StrEnum):
    WHOLESALE = "wholesale"
    RETAIL = "retail"


class SalesChannelRule(StrEnum):
    JOURNAL_POS = "journal_pos"
    SALES_TEAM = "sales_team"
    PRICELIST = "pricelist"


def normalize_source(value: str) -> str:
    return " ".join(value.casefold().split())


def classify_sources(names: Iterable[str | None], mapping: dict[str, SalesChannel]) -> SalesChannel | None:
    channels = {mapping.get(normalize_source(name)) if name else None for name in names}
    return next(iter(channels)) if len(channels) == 1 else None
