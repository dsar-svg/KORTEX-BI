import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function money(value: unknown, currency = "USD", compact = false) {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return "—";
  return new Intl.NumberFormat("en-US", {
    style: "currency", currency, notation: compact ? "compact" : "standard",
    maximumFractionDigits: compact ? 1 : 2, minimumFractionDigits: compact ? 0 : 2,
  }).format(Number(value));
}

export function number(value: unknown, digits = 0) {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return "—";
  return new Intl.NumberFormat("es-VE", { minimumFractionDigits: digits, maximumFractionDigits: digits }).format(Number(value));
}

export function localDate(iso: string) {
  return new Intl.DateTimeFormat("es-VE", { dateStyle: "medium", timeZone: "UTC" }).format(new Date(`${iso.slice(0, 10)}T12:00:00Z`));
}

export function businessDate() {
  return new Intl.DateTimeFormat("sv-SE", { timeZone: "America/Caracas" }).format(new Date());
}

export async function exportExcel(filename: string, columns: string[], rows: (string | number | boolean | null)[][]) {
  const { default: ExcelJS } = await import("exceljs");
  const workbook = new ExcelJS.Workbook();
  const sheet = workbook.addWorksheet("KÓRTEX");
  sheet.addRow(columns).font = { bold: true, color: { argb: "FFFFFFFF" } };
  sheet.getRow(1).fill = { type: "pattern", pattern: "solid", fgColor: { argb: "FF0F4C81" } };
  for (const row of rows) sheet.addRow(row);
  sheet.columns.forEach((column, index) => { column.width = Math.min(52, Math.max(16, columns[index].length + 4)); });
  const buffer = await workbook.xlsx.writeBuffer();
  const url = URL.createObjectURL(new Blob([new Uint8Array(buffer)], { type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = `${filename}.xlsx`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
