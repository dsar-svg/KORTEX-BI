import math
import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from io import BytesIO
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import Response
from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.chart import BarChart, DoughnutChart, LineChart, Reference
from openpyxl.chart.axis import ChartLines
from openpyxl.chart.data_source import AxDataSource, StrData, StrRef, StrVal
from openpyxl.chart.series import DataPoint
from openpyxl.chart.shapes import GraphicalProperties
from openpyxl.chart.text import RichText
from openpyxl.drawing.text import CharacterProperties, Paragraph, ParagraphProperties
from openpyxl.formatting.rule import CellIsRule, FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

MIME_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
NAVY, BLUE, TEAL, WHITE = "0B132B", "0F4C81", "0D9488", "FFFFFF"
SLATE, LIGHT, ZEBRA, LINE, KPI_BORDER = "475569", "F1F5F9", "F8FAFC", "E2E8F0", "CBD5E1"
CRIMSON, AMBER = "E11D48", "D97706"
LETTERHEAD_ROWS = 3
Kind = Literal["text", "money", "percent", "integer", "decimal", "date", "status", "overdue", "stock", "auto"]


@dataclass(frozen=True)
class ExcelColumn:
    key: str
    label: str
    kind: Kind = "text"
    total: Literal["SUM", "AVERAGE"] | None = None


def fill(color):
    return PatternFill("solid", fgColor="FF" + color)


def font(color, size=10, bold=False):
    return Font(name="Calibri", color="FF" + color, size=size, bold=bold)


def safe_text(value):
    return ILLEGAL_CHARACTERS_RE.sub("", str(value))[:32767]


def chart_text(color, size, bold=False):
    return ParagraphProperties(defRPr=CharacterProperties(solidFill=color, sz=size * 100, b=bold))


class KortexExcelBuilder:
    def __init__(self, title, company, start: date | None, end: date | None, channel="Todos", currency="USD"):
        self.title = title
        self.currency = currency
        self.generated = datetime.now(ZoneInfo("America/Caracas"))
        period = f"{start.isoformat()} al {end.isoformat()}" if start and end else "Sin período fijo"
        self.metadata = f"Empresa: {company}   •   Período: {period}   •   Canal: {channel}   •   Generado: {self.generated:%Y-%m-%d %H:%M} VET"
        self.workbook = Workbook()
        self.workbook.remove(self.workbook.active)

    def _value(self, cell, value, kind):
        if value is None or value == "":
            return ""
        numeric = kind in {"money", "percent", "integer", "decimal", "overdue", "stock"}
        if numeric and not isinstance(value, bool):
            try:
                amount = Decimal(str(value))
                if amount.is_finite() and math.isfinite(float(amount)):
                    cell.value = amount / 100 if kind == "percent" else amount
                    template = {"money": "$#,##0.00" if self.currency == "USD" else f'"{self.currency} "#,##0.00',
                                "percent": "0.0%", "decimal": "#,##0.00", "stock": "#,##0.##"}
                    cell.number_format = template.get(kind, "#,##0")
                    if kind == "money":
                        return f"{self.currency} {amount:,.2f}"
                    return f"{amount:,.1f}%" if kind == "percent" else f"{amount:,.2f}"
            except (InvalidOperation, ValueError):
                pass
        if kind in {"date", "auto"}:
            try:
                day = value.date() if isinstance(value, datetime) else value if isinstance(value, date) else date.fromisoformat(str(value))
                cell.value, cell.number_format = day, "YYYY-MM-DD"
                return day.isoformat()
            except ValueError:
                pass
        if kind == "auto" and isinstance(value, (int, float, Decimal, bool)) and math.isfinite(float(value)):
            cell.value = value
            if not isinstance(value, bool):
                cell.number_format = "#,##0" if float(value).is_integer() else "#,##0.00"
            return str(value)
        rendered = safe_text(value)
        cell.value, cell.data_type = rendered, "s"
        return rendered

    def _band(self, sheet, row, left, right, value, bg, fg, size, bold=False, kind="text", edge=None):
        if right > left:
            sheet.merge_cells(start_row=row, end_row=row, start_column=left, end_column=right)
        for pos in range(left, right + 1):
            cell = sheet.cell(row, pos)
            cell.fill = fill(bg)
            if edge:
                cell.border = Border(top=edge, bottom=edge, left=edge if pos == left else None, right=edge if pos == right else None)
        top = sheet.cell(row, left)
        self._value(top, value, kind)
        top.font = font(fg, size, bold)
        top.alignment = Alignment(horizontal="center" if edge else "left", vertical="center", shrink_to_fit=True, indent=0 if edge else 1)

    def add_table(self, name, columns, rows, *, kpis=(), chart=None):
        title = re.sub(r"[\\/*?:\[\]]", " ", safe_text(name)).strip(" '") or "Reporte"
        sheet = self.workbook.create_sheet(title[:28])
        sheet.sheet_view.showGridLines = False
        width = max(len(columns), len(kpis), 2)
        self._band(sheet, 1, 1, width, f"KÓRTEX  |  {self.title}", NAVY, WHITE, 14, True)
        self._band(sheet, 2, 1, width, self.metadata, BLUE, WHITE, 10)
        self._band(sheet, 3, 1, width, "", TEAL, WHITE, 10)
        header_row = 8 if kpis else 5
        for row, height in ((1, 36), (2, 22), (3, 6), (4, 6), (header_row, 26)):
            sheet.row_dimensions[row].height = height
        if kpis:
            for row, height in ((5, 21), (6, 26), (7, 6)):
                sheet.row_dimensions[row].height = height
        edge = Side(style="thin", color="FF" + KPI_BORDER)
        for index, (label, value, kind) in enumerate(kpis):
            first = index * width // len(kpis) + 1
            last = (index + 1) * width // len(kpis)
            self._band(sheet, 5, first, last, label.upper(), LIGHT, SLATE, 9, True, edge=edge)
            self._band(sheet, 6, first, last, value, WHITE, NAVY, 13, True, kind, edge)
        lengths = [len(c.label) for c in columns]
        for i, column in enumerate(columns, 1):
            cell = sheet.cell(header_row, i)
            self._value(cell, column.label, "text")
            cell.fill, cell.font = fill(BLUE), font(WHITE, bold=True)
            cell.alignment = Alignment(horizontal="left" if column.kind in {"text", "status"} else "center", vertical="center", wrap_text=True)
        thin = Border(bottom=Side(style="hair", color="FF" + LINE))
        texts = []
        for row_index, row in enumerate(rows, header_row + 1):
            band = fill(WHITE if (row_index - header_row) % 2 else ZEBRA)
            row_text = []
            for i, column in enumerate(columns, 1):
                cell = sheet.cell(row_index, i)
                display = self._value(cell, row.get(column.key), column.kind)
                cell.fill, cell.border, cell.font = band, thin, font(NAVY)
                cell.alignment = Alignment(vertical="center", wrap_text=cell.data_type == "s", shrink_to_fit=cell.data_type != "s")
                lengths[i - 1] = max(lengths[i - 1], *(len(line) for line in display.split("\n")))
                row_text.append(display if cell.data_type == "s" else "")
            texts.append(row_text)
        widths = [max(14, min(42, length + 5)) for length in lengths]
        for i in range(1, width + 1):
            sheet.column_dimensions[get_column_letter(i)].width = widths[i - 1] if i <= len(widths) else 18
        for row, values in enumerate(texts, header_row + 1):
            lines = max(1, *(sum(max(1, math.ceil(len(line) / max(1, widths[i] - 4))) for line in value.split("\n")) for i, value in enumerate(values)))
            sheet.row_dimensions[row].height = min(409, max(21, lines * 13 + 6))
        last_row = header_row + len(texts)
        sheet.freeze_panes = f"A{LETTERHEAD_ROWS + 1}"
        sheet.auto_filter.ref = f"A{header_row}:{get_column_letter(len(columns))}{last_row}"
        if texts:
            bottom = self._finish_table(sheet, columns, header_row, last_row)
            if chart:
                self._chart(sheet, columns, header_row, last_row, bottom, chart)
        return sheet

    def _finish_table(self, sheet, columns, header_row, last_row):
        total_row = last_row + 1
        has_totals = any(item.total for item in columns)
        for i, column in enumerate(columns, 1):
            letter = get_column_letter(i)
            first = f"{letter}{header_row + 1}"
            data = f"{first}:{letter}{last_row}"
            if column.kind == "overdue":
                sheet.conditional_formatting.add(data, CellIsRule(operator="greaterThan", formula=["30"], font=font(CRIMSON, bold=True)))
            elif column.kind == "stock":
                sheet.conditional_formatting.add(data, FormulaRule(formula=[f"AND(ISNUMBER({first}),{first}<=0)"], font=font(AMBER, bold=True)))
            elif column.kind == "status":
                for tokens, color in ((["+30d", "en riesgo", "vencido", "at_risk"], CRIMSON), (["stock crítico", "stock critico", "crítico"], AMBER)):
                    formula = "OR(" + ",".join(f'ISNUMBER(SEARCH("{token}",{first}))' for token in tokens) + ")"
                    sheet.conditional_formatting.add(data, FormulaRule(formula=[formula], font=font(color, bold=True)))
            if not has_totals:
                continue
            cell = sheet.cell(total_row, i)
            cell.fill, cell.font = fill(LINE), font(NAVY, bold=True)
            cell.border = Border(top=Side(style="double", color="FF" + BLUE))
            if column.total:
                cell.value = f"={column.total}({data})"
                sample = next((sheet.cell(j, i) for j in range(header_row + 1, last_row + 1) if sheet.cell(j, i).data_type == "n" and sheet.cell(j, i).value is not None), None)
                if sample:
                    cell.number_format = sample.number_format
            elif i == 1:
                cell.value = "Totales"
        if has_totals:
            sheet.row_dimensions[total_row].height = 24
        return total_row if has_totals else last_row

    def _chart(self, sheet, columns, header_row, last_row, bottom, kind):
        chart = {"line": LineChart, "bar": BarChart, "donut": DoughnutChart}[kind]()
        chart.title = sheet.title
        for paragraph in chart.title.tx.rich.p:
            paragraph.pPr = chart_text(NAVY, 13, True)
        chart.graphical_properties = GraphicalProperties(solidFill=WHITE)
        chart.graphical_properties.line.solidFill = LINE
        chart.width, chart.height = 22, 8
        count = last_row - header_row
        last_column = 2 if kind == "donut" else len(columns)
        chart.add_data(Reference(sheet, min_col=2, max_col=last_column, min_row=header_row, max_row=last_row), titles_from_data=True)
        labels = []
        for index, row in enumerate(range(header_row + 1, last_row + 1)):
            value = sheet.cell(row, 1).value
            label = value.date().isoformat() if isinstance(value, datetime) else str(value) if value is not None else ""
            labels.append(StrVal(idx=index, v=label))
        label_range = Reference(sheet, min_col=1, min_row=header_row + 1, max_row=last_row)
        categories = AxDataSource(strRef=StrRef(f=str(label_range), strCache=StrData(ptCount=count, pt=labels)))

        if kind == "donut":
            chart.holeSize = 68
            chart.firstSliceAng = 270
            chart.legend.position = "r"
            chart.height = max(8, min(20, 4 + count * 0.55))
        else:
            if kind == "bar":
                chart.type = "bar"
                chart.gapWidth = 68
                chart.x_axis.axPos, chart.y_axis.axPos = "l", "b"
                chart.x_axis.scaling.orientation = "maxMin"
                chart.y_axis.crosses = "max"
                chart.height = max(8, min(24, 4 + count * 0.65))
            else:
                chart.x_axis.axPos, chart.y_axis.axPos = "b", "l"
            chart.x_axis.tickLblSkip = max(1, math.ceil(count / (20 if kind == "bar" else 9)))
            chart.y_axis.majorGridlines = ChartLines(spPr=GraphicalProperties())
            chart.y_axis.majorGridlines.spPr.line.solidFill = LINE
            units = {column.kind for column in columns[1:last_column]}
            if units == {"money"}:
                chart.y_axis.numFmt = "$#,##0" if self.currency == "USD" else f'"{self.currency} "#,##0'
            elif units == {"percent"}:
                chart.y_axis.numFmt = "0%"
            else:
                chart.y_axis.numFmt = "#,##0.##"
            for axis in (chart.x_axis, chart.y_axis):
                axis.delete = False
                axis.tickLblPos = "low"
                axis.majorTickMark = axis.minorTickMark = "none"
                axis.spPr = GraphicalProperties()
                axis.spPr.line.solidFill = KPI_BORDER
                axis.txPr = RichText(p=[Paragraph(pPr=chart_text(SLATE, 9))])
            if len(chart.series) == 1:
                chart.legend = None
            else:
                chart.legend.position = "b"
        if chart.legend:
            chart.legend.overlay = False
            chart.legend.txPr = RichText(p=[Paragraph(pPr=chart_text(SLATE, 9))])

        palette = (BLUE, TEAL, NAVY, "38BDF8", "94A3B8", AMBER, CRIMSON)
        for i, series in enumerate(chart.series):
            color = palette[i % len(palette)]
            series.cat = categories
            if kind == "line":
                series.smooth = False
                series.graphicalProperties.line.solidFill = color
                series.graphicalProperties.line.width = 28575
                if count <= 16:
                    series.marker.symbol, series.marker.size = "circle", 5
                    series.marker.graphicalProperties.solidFill = color
                    series.marker.graphicalProperties.line.solidFill = WHITE
            elif kind == "bar":
                series.graphicalProperties.solidFill = color
                series.graphicalProperties.line.noFill = True
            else:
                for j in range(count):
                    point = DataPoint(idx=j)
                    point.graphicalProperties.solidFill = palette[j % len(palette)]
                    point.graphicalProperties.line.solidFill = WHITE
                    series.data_points.append(point)
        sheet.row_dimensions[bottom + 1].height = 6
        sheet.add_chart(chart, f"A{bottom + 2}")

    def response(self):
        stream = BytesIO()
        self.workbook.save(stream)
        plain = unicodedata.normalize("NFKD", self.title).encode("ascii", "ignore").decode()
        slug = re.sub(r"[^a-zA-Z0-9]+", "_", plain).strip("_") or "Reporte"
        return Response(stream.getvalue(), media_type=MIME_TYPE, headers={
            "Content-Disposition": f'attachment; filename="KORTEX_{slug}_{self.generated:%Y-%m-%d}.xlsx"',
            "Cache-Control": "private, no-store",
        })
