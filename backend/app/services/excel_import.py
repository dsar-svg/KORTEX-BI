"""Carga de datos para empresas sin sistema administrativo: soporte normaliza sus archivos en esta plantilla."""
import unicodedata
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from io import BytesIO

from openpyxl import Workbook, load_workbook

from app.adapters.base import Invoice, InvoiceLine, Product, Snapshot

INVENTORY = ("SKU", "Producto", "Categoría", "Costo", "Precio", "Existencia", "Almacén")
SALES = ("Factura", "Fecha", "Vencimiento", "Cliente", "Vendedor", "SKU", "Cantidad", "Precio", "Costo", "Saldo pendiente")
REQUIRED = {"Inventario": ("SKU", "Producto", "Costo", "Precio", "Existencia"),
            "Ventas": ("Factura", "Fecha", "Cliente", "Cantidad", "Precio")}
MAX_ROWS = 200_000


def template() -> bytes:
    book = Workbook()
    for index, (title, headers, example) in enumerate((
        ("Inventario", INVENTORY, ("A-104", "Harina PAN 1 kg", "Víveres", 0.85, 1.20, 340, "Principal")),
        ("Ventas", SALES, ("F-0001", date(2026, 12, 1), date(2026, 12, 31), "Bodega Central", "Ana Pérez", "A-104", 24, 1.20, 0.85, 28.80)),
    )):
        sheet = book.active if index == 0 else book.create_sheet()
        sheet.title = title
        sheet.append(headers)
        sheet.append(example)
    output = BytesIO()
    book.save(output)
    return output.getvalue()


def key(value) -> str:
    text = unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode()
    return " ".join(text.lower().split())


def number(value, label: str) -> Decimal:
    if value in (None, ""):
        return Decimal(0)
    if isinstance(value, (int, float, Decimal)):
        return Decimal(str(value))
    text = str(value).strip().replace("$", "").replace(" ", "")
    if "," in text:  # formato venezolano 1.234,56
        text = text.replace(".", "").replace(",", ".")
    try:
        return Decimal(text)
    except InvalidOperation:
        raise ValueError(f"{label}: «{value}» no es un número.") from None


def day(value, label: str) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    for pattern in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y"):
        try:
            return datetime.strptime(str(value).strip(), pattern).date()
        except ValueError:
            pass
    raise ValueError(f"{label}: «{value}» no es una fecha (usa dd/mm/aaaa).")


def rows(book, title: str, headers: tuple[str, ...]):
    names = {key(name): name for name in book.sheetnames}
    if key(title) not in names:
        raise ValueError(f"Falta la hoja «{title}».")
    sheet = book[names[key(title)]]
    found = None
    for number_, values in enumerate(sheet.iter_rows(values_only=True), start=1):
        if found is None:
            found = {key(cell): position for position, cell in enumerate(values) if cell is not None}
            missing = [name for name in REQUIRED[title] if key(name) not in found]
            if missing:
                raise ValueError(f"La hoja «{title}» no tiene las columnas: {', '.join(missing)}.")
            continue
        if number_ > MAX_ROWS:
            raise ValueError(f"La hoja «{title}» supera {MAX_ROWS} filas.")
        if all(cell in (None, "") for cell in values):
            continue
        yield number_, {name: values[found[key(name)]] if key(name) in found and found[key(name)] < len(values) else None
                        for name in headers}


def open_book(content: bytes):
    try:
        return load_workbook(BytesIO(content), read_only=True, data_only=True)
    except Exception:
        raise ValueError("El archivo no es un Excel .xlsx válido.") from None


def parse_inventory(content: bytes) -> list[Product]:
    """Solo la hoja Inventario: productos con su existencia por almacén."""
    return list(inventory(open_book(content)).values())


def parse_workbook(content: bytes, currency: str) -> Snapshot:
    book = open_book(content)
    products = inventory(book)
    result = sales_rows(book, products)
    if not products and not result:
        raise ValueError("El archivo no tiene filas de inventario ni de ventas.")
    return Snapshot(list(products.values()), result, currency)


def inventory(book) -> dict[str, Product]:
    products = {}
    for line, row in rows(book, "Inventario", INVENTORY):
        where = f"Inventario, fila {line}"
        sku = str(row["SKU"] or "").strip()
        if not sku or not row["Producto"]:
            raise ValueError(f"{where}: SKU y Producto son obligatorios.")
        stock = number(row["Existencia"], where)
        warehouse = str(row["Almacén"] or "Principal").strip()
        if sku in products:  # el mismo SKU en otro almacén suma existencia
            products[sku].stock[warehouse] = products[sku].stock.get(warehouse, Decimal(0)) + stock
            continue
        products[sku] = Product(sku, sku, str(row["Producto"]).strip(), str(row["Categoría"] or "Sin categoría").strip(),
                                number(row["Costo"], where), number(row["Precio"], where), {warehouse: stock})
    return products


def sales_rows(book, products):
    invoices = defaultdict(list)
    for line, row in rows(book, "Ventas", SALES):
        number_ = str(row["Factura"] or "").strip()
        if not number_ or not row["Cliente"]:
            raise ValueError(f"Ventas, fila {line}: Factura y Cliente son obligatorios.")
        invoices[number_].append((line, row))
    result = []
    for number_, items in invoices.items():
        first_line, first = items[0]
        where = f"Ventas, fila {first_line}"
        lines = []
        for line, row in items:
            sku = str(row["SKU"] or "").strip() or None
            quantity, price = number(row["Cantidad"], f"Ventas, fila {line}"), number(row["Precio"], f"Ventas, fila {line}")
            cost = number(row["Costo"], f"Ventas, fila {line}") if row["Costo"] not in (None, "") else (
                products[sku].cost_price if sku in products else Decimal(0))
            subtotal = quantity * price
            lines.append(InvoiceLine(sku if sku in products else None, quantity, price, cost, subtotal, subtotal - quantity * cost))
        issued = day(first["Fecha"], where)
        total = sum((line.subtotal for line in lines), Decimal(0))
        pending = max((number(row["Saldo pendiente"], where) for _, row in items), default=Decimal(0))
        result.append(Invoice(number_, number_, str(first["Cliente"]).strip(), str(first["Vendedor"] or "").strip() or None, None,
                              issued, day(first["Vencimiento"], where) if first["Vencimiento"] else issued, total, min(pending, total), lines))
    return result


if __name__ == "__main__":  # autoprueba con la plantilla
    snapshot = parse_workbook(template(), "USD")
    assert len(snapshot.products) == 1 and snapshot.products[0].stock == {"Principal": Decimal(340)}
    invoice = snapshot.invoices[0]
    assert invoice.total_amount == Decimal("28.80") and invoice.amount_due == Decimal("28.80")
    assert invoice.lines[0].line_margin == Decimal("8.40") and invoice.lines[0].product_external_id == "A-104"
    assert number("1.234,56", "x") == Decimal("1234.56") and day("05/12/2026", "x") == date(2026, 12, 5)
    try:
        parse_workbook(b"no excel", "USD")
        raise AssertionError
    except ValueError:
        pass
    assert [item.sku for item in parse_inventory(template())] == ["A-104"]
    print("ok")
