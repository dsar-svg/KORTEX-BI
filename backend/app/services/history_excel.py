"""Versioned exchange format. Data sheets never contain example transactions."""
from datetime import time
from decimal import Decimal, InvalidOperation
from io import BytesIO
from zipfile import ZipFile

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from app.services.excel_import import day, number

VERSION = "KORTEX v1"
HEADERS = {
    "Ventas": "Venta Linea Documento Fecha Hora Cliente SKU Almacen Canal Vendedor Cantidad Precio Costo Descuento Impuesto Moneda Tasa Estado Original? Financiada SaldoUSD",
    "Condiciones": "Venta Documento Fecha Cliente Financiadora Orden Nivel? TotalUSD CostoUSD Tasa InicialUSD ComisionPct BaseUSD SaldoUSD",
    "Cuotas": "Venta Numero Vencimiento ImporteUSD FechaCobro? Moneda? Cobrado? TasaCobro? Referencia? Deposito? Retenido?",
    "Liquidaciones": "Deposito Financiadora Fecha Moneda Tasa Neto Retenido Referencia",
}
SHEETS = {"historicas": ("Ventas",), "financiadas": ("Condiciones", "Cuotas", "Liquidaciones")}
CHOICES = {"Estado": ("VENTA", "DEVOLUCION", "ANULACION"), "Moneda": ("USD", "VES"),
           "Canal": ("MAYOR", "DETAL"), "Financiada": ("SI", "NO")}
NUMBERS = set("Cantidad Precio Costo Descuento Impuesto Tasa SaldoUSD TotalUSD CostoUSD InicialUSD ComisionPct BaseUSD Numero ImporteUSD Cobrado TasaCobro Retenido Neto".split())
EXAMPLES = {
    "Ventas": [("V01", "1", "F001", "01/12/2026", "10:30", "Ana", "A01", "Principal", "DETAL", "Luis", 1, 100, 60, 0, 0, "USD", 100, "VENTA", None, "SI", 40)],
    "Condiciones": [("V01", "F001", "01/12/2026", "Ana", "Cashea", "C01", "1", 100, 60, 100, 20, 4, 100, 40)],
    "Cuotas": [("V01", 0, "01/12/2026", 20, "01/12/2026", "USD", 20, 100, "INI"),
               ("V01", 1, "08/12/2026", 20, "15/12/2026", "VES", 2000, 100, "R01", "D1", 100),
               ("V01", 2, "15/12/2026", 20, "15/12/2026", "VES", 2000, 100, "R01", "D1", 100),
               ("V01", 3, "29/12/2026", 40)],
    "Liquidaciones": [("D1", "Cashea", "15/12/2026", "VES", 100, 3800, 200, "R01")],
}


def template(kind):
    book = Workbook()
    info = book.active
    info.title = "Instrucciones"
    info.column_dimensions["A"].width = 130
    for line in (f"{VERSION} · {kind}", "Carga solo las hojas de datos. * obligatorio. No cambies encabezados ni uses fórmulas.",
                 "Usa los mismos IDs de Venta, sistema y corte en ambos archivos. Fechas dd/mm/aaaa. Tasa en Bs por USD.",
                 "Ventas: una fila por línea. Precio y costo unitarios. Descuento e impuesto son importes de línea en la moneda indicada.",
                 "Repite el saldo USD del documento en todas sus líneas. Carga primero los fiados pendientes en Saldos con el mismo documento.",
                 "Devoluciones y anulaciones: importes positivos, ID de Venta propio y Original = ID de venta afectada, saldo cero.",
                 "Las ventas financiadas dentro de los 12 meses requieren Ventas primero. Las anteriores solo se admiten abiertas.",
                 "Condiciones: costo y saldo totales en USD, comisión en puntos porcentuales y base de cálculo en USD.",
                 "Cuotas: número 0 para la inicial. Deja los datos de cobro vacíos si está pendiente. Cobrado es bruto, antes de retención.",
                 "Una fila por depósito en Liquidaciones. Repite su ID en las cuotas y reparte la retención en la moneda del depósito.",
                 "Los ejemplos usan corte 16/12/2026. Adapta fechas, importes y nombre de la financiadora a tu empresa."):
        info.append([line])
    for title in SHEETS[kind]:
        fields = HEADERS[title].split()
        for example in (False, True):
            sheet = book.create_sheet(("Ejemplo " if example else "") + title)
            sheet.freeze_panes = "B2"
            for index, field in enumerate(fields, 1):
                name = field.rstrip("?")
                cell = sheet.cell(1, index, name + ("" if field.endswith("?") else "*"))
                cell.font = Font(bold=True, color="FFFFFF")
                cell.fill = PatternFill("solid", fgColor="11675F" if not example else "475569")
                col = get_column_letter(index)
                sheet.column_dimensions[col].width = max(16, len(name) + 5)
                if name not in NUMBERS:
                    sheet.column_dimensions[col].number_format = "@"
                if name in CHOICES and not example:
                    rule = DataValidation(type="list", formula1='"' + ",".join(CHOICES[name]) + '"',
                                          showErrorMessage=True, allow_blank=field.endswith("?"))
                    sheet.add_data_validation(rule)
                    rule.add(f"{col}2:{col}50001")
            if example:
                for row in EXAMPLES[title]:
                    sheet.append(row)
    stream = BytesIO()
    book.save(stream)
    return stream.getvalue()


def convert(field, raw):
    name = field.rstrip("?")
    value = "" if raw is None else str(raw).strip()
    if not value:
        if field.endswith("?"):
            return None
        raise ValueError(f"Falta {name}.")
    if value.startswith("=") or len(value) > 80 or "\x00" in value:
        raise ValueError(f"{name} inválido. Usa valores de hasta 80 caracteres sin fórmulas.")
    if name in CHOICES:
        if value.upper() not in CHOICES[name]:
            raise ValueError(f"{name} debe ser " + " / ".join(CHOICES[name]))
        return value.upper()
    if name in ("Fecha", "FechaCobro", "Vencimiento"):
        return day(raw, name).isoformat()
    if name == "Hora":
        try:
            return time.fromisoformat(value).isoformat()
        except ValueError:
            raise ValueError("Hora inválida. Usa HH:MM.") from None
    if name in NUMBERS:
        n = number(raw, name)
        scale = 6 if name.startswith("Tasa") else 3 if name == "ComisionPct" else 4
        if not n.is_finite() or not 0 <= n < 10**12 or n != n.quantize(Decimal(1).scaleb(-scale)):
            raise ValueError(f"{name} fuera de rango. Admite hasta {scale} decimales.")
        if name in ("Cantidad", "Tasa", "TasaCobro", "ImporteUSD", "TotalUSD", "Cobrado") and not n:
            raise ValueError(f"{name} debe ser positivo.")
        if name == "Numero" and (n != int(n) or n > 9999):
            raise ValueError("Número de cuota inválido.")
        return format(n.normalize(), "f")
    return value


def read(kind, content):
    try:
        with ZipFile(BytesIO(content)) as archive:
            if sum(x.file_size for x in archive.infolist()) > 80 * 1024**2:
                raise ValueError("El Excel descomprimido supera 80 MB.")
        book = load_workbook(BytesIO(content), read_only=True, keep_links=False)
    except Exception:
        raise ValueError("Excel inválido o demasiado grande. Usa la plantilla .xlsx de KÓRTEX.") from None
    errors, result = [], {}
    try:
        if "Instrucciones" not in book or book["Instrucciones"]["A1"].value != f"{VERSION} · {kind}":
            raise ValueError("Versión incorrecta. Descarga de nuevo la plantilla.")
        for title in SHEETS[kind]:
            fields = HEADERS[title].split()
            if title not in book:
                raise ValueError(f"Falta la hoja {title}.")
            sheet = book[title]
            sheet.reset_dimensions()
            rows = sheet.iter_rows(values_only=True)
            header = tuple(f.rstrip("?") + ("" if f.endswith("?") else "*") for f in fields)
            if next(rows, ())[:len(fields)] != header:
                raise ValueError(f"{title} · fila 1: encabezados modificados.")
            records = result[title] = []
            for index, values in enumerate(rows, 2):
                if index > 50001:
                    raise ValueError(f"{title} supera las 50.000 filas.")
                if not any(x not in (None, "") for x in values):
                    continue
                try:
                    if any(x not in (None, "") for x in values[len(fields):]):
                        raise ValueError("Hay datos fuera de las columnas de la plantilla.")
                    values += (None,) * len(fields)
                    records.append((index, {f.rstrip("?"): convert(f, v) for f, v in zip(fields, values)}))
                except (ValueError, InvalidOperation) as exc:
                    errors.append(f"{title} · fila {index}: {exc}")
                    if len(errors) == 100:
                        return result, errors
        if not result[SHEETS[kind][0]]:
            errors.append("No hay ventas para importar.")
        return result, errors
    except ValueError:
        raise
    except Exception:
        raise ValueError("No se pudieron leer las hojas. Guarda una copia nueva en formato .xlsx.") from None
    finally:
        book.close()
