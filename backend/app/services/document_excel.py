"""Excel de un documento imprimible (nota, recibo, estado de cuenta) con el mismo contenido que el PDF."""
import re
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

BLUE = "0F4C81"
NUMBER = re.compile(r"^-?(?:\$|Bs\.?\s*)?-?[\d.]+(?:,\d+)?%?$")


CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
MAX_EXPORT_BYTES = 1_000_000
MAX_EXPORT_ROWS = 500
MAX_CELL_CHARS = 500


def as_value(text: str):
    """'$1.234,50', '-$50,00' o 'Bs 9.876,10' pasan a número para sumar en Excel; el resto queda como texto."""
    clean = CONTROL_CHARS.sub("", text).strip()
    if not NUMBER.match(clean) or not any(char.isdigit() for char in clean):
        return text, None
    unsigned = clean.lstrip("-")
    fmt = '"$"#,##0.00' if unsigned.startswith("$") else '"Bs "#,##0.00' if unsigned.startswith("Bs") else "0.00%" if clean.endswith("%") else "#,##0.##"
    digits = re.sub(r"^(?:\$|Bs\.?\s*)", "", unsigned).rstrip("%").replace(".", "").replace(",", ".")
    if clean.startswith("-") and not digits.startswith("-"):
        digits = "-" + digits
    try:
        number = float(digits)
    except ValueError:
        return text, None
    return (number / 100 if clean.endswith("%") else number), fmt


def build(doc: dict) -> bytes:
    book = Workbook()
    sheet = book.active
    raw_title = (doc.get("number") or doc["title"]).strip()
    sheet.title = re.sub(r"[\\/*?:\[\]]", "-", raw_title)[:31].strip() or "Documento"
    columns = doc["columns"]
    width = max(len(columns), 2)
    bold, muted = Font(bold=True), Font(color="475569")
    sheet.append([doc["company"]]); sheet["A1"].font = Font(bold=True, size=14, color=BLUE)
    sheet.append([f"{doc['title']} {doc.get('number') or ''}".strip()]); sheet["A2"].font = Font(bold=True, size=12)
    for extra in (doc.get("badge"), doc.get("date")):
        if extra:
            sheet.append([extra]); sheet.cell(sheet.max_row, 1).font = muted
    sheet.append([])
    for block in doc.get("blocks", []):
        sheet.append([block["label"], " · ".join(block["lines"])])
        sheet.cell(sheet.max_row, 1).font = bold
    sheet.append([])
    sheet.append([column["label"] for column in columns])
    header = sheet.max_row
    thin = Side(style="thin", color="E2E8F0")
    for index, column in enumerate(columns, 1):
        cell = sheet.cell(header, index)
        cell.font, cell.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor=BLUE)
        cell.alignment = Alignment(horizontal="right" if column.get("align") == "right" else "left")
    for row in doc["rows"]:
        sheet.append([None] * len(row))
        for index, text in enumerate(row, 1):
            value, fmt = as_value(text) if columns[index - 1].get("align") == "right" else (text, None)
            cell = sheet.cell(sheet.max_row, index, value)
            cell.border = Border(bottom=thin)
            if fmt:
                cell.number_format = fmt
            cell.alignment = Alignment(horizontal="right" if columns[index - 1].get("align") == "right" else "left", wrap_text=True, vertical="top")
    if doc.get("totals"):
        sheet.append([])
        for item in doc["totals"]:
            value, fmt = as_value(item["value"])
            sheet.append([None] * (width - 2) + [item["label"], value])
            label, cell = sheet.cell(sheet.max_row, width - 1), sheet.cell(sheet.max_row, width)
            label.font = cell.font = Font(bold=bool(item.get("strong")))
            cell.alignment = Alignment(horizontal="right")
            if fmt:
                cell.number_format = fmt
    if doc.get("notes"):
        sheet.append([]); sheet.append(["Notas", doc["notes"]]); sheet.cell(sheet.max_row, 1).font = bold
    for index in range(1, width + 1):
        longest = max((len(str(cell.value or "")) for cell in sheet[get_column_letter(index)][header - 1:]), default=10)
        sheet.column_dimensions[get_column_letter(index)].width = min(max(12, longest + 2), 60)
    output = BytesIO()
    from app.services.migration import as_text

    as_text(sheet)  # descripciones y notas que empiezan con «=» no deben volverse fórmulas
    book.save(output)
    return output.getvalue()


if __name__ == "__main__":  # autoprueba de la conversión de montos
    assert as_value("$1.234,50") == (1234.5, '"$"#,##0.00') and as_value("-$50,00") == (-50.0, '"$"#,##0.00')
    assert as_value("Bs 9.876,10") == (9876.1, '"Bs "#,##0.00')
    assert as_value("16%") == (0.16, "0.00%")
    assert as_value("NEV-01") == ("NEV-01", None) and as_value("—") == ("—", None)
    data = build({"title": "Nota de entrega", "number": "NE-00001", "company": "Demo", "blocks": [{"label": "Cliente", "lines": ["A"]}],
                  "columns": [{"label": "SKU"}, {"label": "Importe", "align": "right"}], "rows": [["X", "$10,00"]],
                  "totals": [{"label": "Total", "value": "$10,00", "strong": True}]})
    assert data[:2] == b"PK"
    print("ok")
