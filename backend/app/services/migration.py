"""Migración inicial desde otro sistema (Treinta, Excel propio, etc.): productos, clientes y saldos por cobrar.

Cada archivo se lee por los nombres de sus columnas, con sinónimos, así sirve el Excel que exporta Treinta o la
plantilla de KÓRTEX sin reordenar nada."""
import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from io import BytesIO

from openpyxl import Workbook

from app.services.excel_import import day, key, number, open_book

MAX_ROWS = 100_000

COLUMNS = {
    "productos": {
        "sku": ("sku", "codigo", "codigo de barras", "codigo del producto", "referencia", "ref", "cod"),
        "name": ("producto", "nombre", "nombre del producto", "descripcion", "articulo"),
        "category": ("categoria", "grupo", "linea", "departamento"),
        "cost": ("costo", "costo unitario", "precio de compra", "costo usd"),
        "price": ("precio", "precio de venta", "precio detal", "precio al detal", "precio unitario", "pvp"),
        "wholesale_price": ("precio mayor", "precio al mayor", "precio mayorista"),
        "tax_rate": ("iva", "iva %", "impuesto", "alicuota"),
        "stock": ("existencia", "cantidad", "stock", "inventario", "unidades", "cantidad disponible"),
        "warehouse": ("almacen", "bodega", "deposito", "sucursal", "tienda"),
        "min_stock": ("stock minimo", "existencia minima", "minimo", "punto de reorden"),
    },
    "clientes": {
        "name": ("nombre", "cliente", "razon social", "nombre del cliente", "nombre completo"),
        "tax_id": ("rif", "cedula", "documento", "rif/cedula", "cedula/rif", "numero de documento", "identificacion", "ci"),
        "phone": ("telefono", "celular", "telefono movil", "whatsapp", "numero de telefono"),
        "email": ("correo", "email", "correo electronico", "e-mail"),
        "address": ("direccion", "direccion fiscal", "ubicacion"),
        "contact_name": ("contacto", "persona de contacto"),
        "price_list": ("lista de precios", "tipo de precio", "tipo de cliente"),
        "credit_limit": ("limite de credito", "limite", "credito maximo"),
        "credit_days": ("dias de credito", "plazo", "dias", "condicion de pago"),
        "notes": ("notas", "observaciones", "comentarios"),
    },
    "saldos": {
        "customer": ("cliente", "nombre", "nombre del cliente", "razon social"),
        "tax_id": ("rif", "cedula", "documento del cliente", "rif/cedula", "identificacion"),
        "document": ("documento", "factura", "numero", "nro", "referencia", "nota", "concepto"),
        "doc_date": ("fecha", "fecha de emision", "emision", "fecha de la venta"),
        "due_date": ("vencimiento", "fecha de vencimiento", "vence"),
        "balance": ("saldo", "deuda", "saldo pendiente", "monto", "por cobrar", "valor", "total"),
        "currency": ("moneda",),
    },
}
REQUIRED = {"productos": ("name", "price"), "clientes": ("name",), "saldos": ("customer", "balance")}
LABELS = {"name": "Nombre", "price": "Precio", "customer": "Cliente", "balance": "Saldo"}


@dataclass
class ProductRow:
    sku: str
    name: str
    category: str
    cost: Decimal
    price: Decimal
    wholesale_price: Decimal | None
    tax_rate: Decimal | None
    stock: dict[str, Decimal] = field(default_factory=dict)
    min_stock: Decimal | None = None


@dataclass
class CustomerRow:
    name: str
    tax_id: str | None = None
    phone: str | None = None
    email: str | None = None
    address: str | None = None
    contact_name: str | None = None
    price_list: str = "retail"
    credit_limit: Decimal | None = None
    credit_days: int = 0
    notes: str | None = None


@dataclass
class BalanceRow:
    customer: str
    tax_id: str | None
    document: str
    doc_date: date | None
    due_date: date | None
    balance: Decimal
    currency: str  # USD o VES


def text(value) -> str | None:
    if value is None:
        return None
    if isinstance(value, float) and value.is_integer():
        value = int(value)  # teléfonos y cédulas que Excel guardó como número
    result = str(value).strip()
    return result or None


def table(content: bytes, kind: str):
    """Filas de la primera hoja cuyo encabezado tenga las columnas obligatorias; el encabezado puede no estar en la fila 1."""
    aliases = {field_: {key(name) for name in names} for field_, names in COLUMNS[kind].items()}
    book = open_book(content)
    for sheet in book.worksheets:
        found = None
        for line, values in enumerate(sheet.iter_rows(values_only=True), start=1):
            if found is None:
                if line > 10:
                    break
                cells = {key(cell): position for position, cell in enumerate(values) if cell not in (None, "")}
                mapping = {}
                for field_, names in aliases.items():
                    position = next((cells[name] for name in names if name in cells), None)
                    if position is not None and position not in mapping.values():
                        mapping[field_] = position
                if all(name in mapping for name in REQUIRED[kind]):
                    found = mapping
                continue
            if line > MAX_ROWS:
                raise ValueError(f"El archivo supera {MAX_ROWS} filas.")
            if all(cell in (None, "") for cell in values):
                continue
            yield line, {field_: values[position] if position < len(values) else None for field_, position in found.items()}
        if found is not None:
            return
    needed = ", ".join(LABELS[name] for name in REQUIRED[kind])
    raise ValueError(f"No se encontró una tabla de {kind} con las columnas {needed} en las primeras 10 filas.")


def sku_for(name: str, used: set[str]) -> str:
    base = re.sub(r"[^A-Z0-9]+", "-", key(name).upper()).strip("-")[:30] or "PRODUCTO"
    sku, index = base, 2
    while sku in used:
        sku, index = f"{base}-{index}", index + 1
    return sku


def products(content: bytes) -> list[ProductRow]:
    result: dict[str, ProductRow] = {}
    for line, row in table(content, "productos"):
        where = f"Fila {line}"
        name = text(row.get("name"))
        if not name:
            raise ValueError(f"{where}: falta el nombre del producto.")
        sku = text(row.get("sku")) or next((item.sku for item in result.values() if key(item.name) == key(name)), None) \
            or sku_for(name, set(result))
        warehouse = text(row.get("warehouse")) or "Principal"
        stock = number(row.get("stock"), where)
        if sku in result:  # el mismo producto en otro almacén suma existencia
            result[sku].stock[warehouse] = result[sku].stock.get(warehouse, Decimal(0)) + stock
            continue
        wholesale = row.get("wholesale_price")
        tax = row.get("tax_rate")
        tax_rate = None if tax in (None, "") else number(tax, where)
        if tax_rate is not None and 0 < tax_rate < 1:
            tax_rate *= 100  # 0,16 en vez de 16
        minimum = row.get("min_stock")
        result[sku] = ProductRow(sku, name, text(row.get("category")) or "Sin categoría", number(row.get("cost"), where),
                                 number(row.get("price"), where), None if wholesale in (None, "") else number(wholesale, where),
                                 tax_rate, {warehouse: stock}, None if minimum in (None, "") else number(minimum, where))
    return list(result.values())


def customers(content: bytes) -> list[CustomerRow]:
    result: dict[str, CustomerRow] = {}
    for line, row in table(content, "clientes"):
        where = f"Fila {line}"
        name = text(row.get("name"))
        if not name:
            continue
        kind = key(row.get("price_list"))
        days = re.search(r"\d+", text(row.get("credit_days")) or "")  # "15", 15 o "Crédito 15 días"
        limit = row.get("credit_limit")
        result[key(name)] = CustomerRow(
            name=name, tax_id=text(row.get("tax_id")), phone=text(row.get("phone")), email=text(row.get("email")),
            address=text(row.get("address")), contact_name=text(row.get("contact_name")),
            price_list="wholesale" if "mayor" in kind or "wholesale" in kind else "retail",
            credit_limit=None if limit in (None, "") else number(limit, where),
            credit_days=int(days.group()) if days else 0, notes=text(row.get("notes")))
    return list(result.values())


def balances(content: bytes) -> list[BalanceRow]:
    result = []
    for line, row in table(content, "saldos"):
        where = f"Fila {line}"
        customer = text(row.get("customer"))
        amount = number(row.get("balance"), where)
        if not customer or amount <= 0:
            continue
        currency = key(row.get("currency"))
        result.append(BalanceRow(customer, text(row.get("tax_id")), text(row.get("document")) or f"Saldo fila {line}",
                                 day(row["doc_date"], where) if row.get("doc_date") not in (None, "") else None,
                                 day(row["due_date"], where) if row.get("due_date") not in (None, "") else None,
                                 amount, "VES" if currency in {"bs", "ves", "bolivares", "bs.", "bsd"} else "USD"))
    return result


PRODUCT_HEADERS = ("SKU", "Producto", "Categoría", "Costo", "Precio", "Precio mayor", "IVA", "Existencia", "Almacén", "Stock mínimo")
TEMPLATES = {
    "productos": (PRODUCT_HEADERS, ("A-104", "Harina PAN 1 kg", "Víveres", 0.85, 1.20, 1.05, 0, 340, "Principal", 50)),
    "clientes": (("Nombre", "RIF/Cédula", "Teléfono", "Correo", "Dirección", "Contacto", "Lista de precios", "Límite de crédito",
                  "Días de crédito", "Notas"),
                 ("Bodega Central", "J-12345678-9", "0414-1234567", "compras@bodega.com", "Av. Principal, Valencia", "Ana Pérez",
                  "Mayor", 500, 15, "")),
    "saldos": (("Cliente", "RIF/Cédula", "Documento", "Fecha", "Vencimiento", "Saldo", "Moneda"),
               ("Bodega Central", "J-12345678-9", "F-0001", date(2026, 11, 20), date(2026, 12, 5), 120.50, "USD")),
}


def template(kind: str) -> bytes:
    book = Workbook()
    sheet = book.active
    sheet.title = kind.capitalize()
    headers, example = TEMPLATES[kind]
    sheet.append(headers)
    sheet.append(example)
    output = BytesIO()
    book.save(output)
    return output.getvalue()


def inventory_book(rows: list[tuple]) -> bytes:
    """El inventario actual en el mismo formato de la plantilla: se corrige el conteo y se vuelve a subir."""
    book = Workbook()
    sheet = book.active
    sheet.title = "Productos"
    sheet.append(PRODUCT_HEADERS)
    for row in rows:
        sheet.append(row)
    output = BytesIO()
    book.save(output)
    return output.getvalue()


def workbook(rows: list[tuple]) -> bytes:
    book = Workbook()
    for row in rows:
        book.active.append(row)
    output = BytesIO()
    book.save(output)
    return output.getvalue()


if __name__ == "__main__":  # autoprueba con las plantillas y un archivo estilo Treinta (encabezado en la fila 3, sin SKU)
    assert products(template("productos"))[0].wholesale_price == Decimal("1.05") and products(template("productos"))[0].min_stock == 50
    assert products(inventory_book([("X-1", "Uno", "Cat", 1, 2, None, 16, 3, "Principal", None)]))[0].stock == {"Principal": 3}
    client = customers(template("clientes"))[0]
    assert client.price_list == "wholesale" and client.credit_days == 15 and client.credit_limit == 500 and client.tax_id == "J-12345678-9"
    assert balances(template("saldos"))[0].balance == Decimal("120.5")
    treinta = workbook([("Reporte de inventario",), (), ("Nombre del producto", "Precio de venta", "Costo", "Cantidad"),
                        ("Arroz 1kg", "1,50", "1,10", 20), ("Arroz 1kg", 1.5, 1.1, 5), ("Café 500g", 4, 3, 2.0)])
    rows = products(treinta)
    assert [row.sku for row in rows] == ["ARROZ-1KG", "CAFE-500G"] and rows[0].stock == {"Principal": Decimal(25)}
    assert rows[0].price == Decimal("1.50")
    people = customers(workbook([("Nombre", "Teléfono", "Documento"), ("José Gómez", 4141234567.0, 12345678), (None, None, None)]))
    assert people[0].phone == "4141234567" and people[0].tax_id == "12345678" and people[0].credit_limit is None
    debts = balances(workbook([("Cliente", "Deuda", "Fecha", "Moneda"), ("José Gómez", 35, "01/12/2026", "Bs"), ("Otro", 0, None, None)]))
    assert len(debts) == 1 and debts[0].currency == "VES" and debts[0].doc_date == date(2026, 12, 1)
    try:
        list(table(workbook([("A", "B")]), "clientes"))
        raise AssertionError
    except ValueError:
        pass
    print("ok")
