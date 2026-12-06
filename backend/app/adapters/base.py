from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from app.core.sales_channels import SalesChannel

@dataclass(frozen=True)
class Product:
    external_id: str
    sku: str
    name: str
    category: str
    cost_price: Decimal
    sale_price: Decimal
    stock: dict[str, Decimal]


@dataclass(frozen=True)
class InvoiceLine:
    product_external_id: str | None
    quantity: Decimal
    unit_price: Decimal
    unit_cost: Decimal
    subtotal: Decimal
    line_margin: Decimal


@dataclass(frozen=True)
class Invoice:
    external_id: str
    invoice_number: str
    customer_name: str
    salesperson_name: str | None
    warehouse_name: str | None
    invoice_date: date
    due_date: date
    total_amount: Decimal
    amount_due: Decimal
    lines: list[InvoiceLine]
    sales_channel: SalesChannel | None = None
    erp_partner_id: int | None = None
    erp_commercial_partner_id: int | None = None
    erp_salesperson_partner_id: int | None = None


@dataclass(frozen=True)
class Finance:
    cash_balance: Decimal | None
    payables: dict[date, Decimal] | None
    settled_invoices: dict[str, date]
    receipts: dict[str, dict[date, Decimal]] = field(default_factory=dict)
    vendor_settlements: dict[str, tuple[date, date]] = field(default_factory=dict)


@dataclass(frozen=True)
class Snapshot:
    products: list[Product]
    invoices: list[Invoice]
    currency: str
    finance: Finance | None = None


class ERPAdapter(ABC):
    @abstractmethod
    def test_connection(self) -> None:
        pass

    @abstractmethod
    def fetch_snapshot(self) -> Snapshot:
        pass
