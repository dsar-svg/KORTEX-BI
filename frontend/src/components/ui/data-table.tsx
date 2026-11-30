"use client";

import { useState } from "react";
import { SolarIcon } from "@/components/ui/solar-icon";
import { Button } from "@/components/ui/button";
import type { DataRow } from "@/lib/api";
import { downloadExcel } from "@/lib/excel-download";
import { cn, localDate, money, number } from "@/lib/utils";

export type Column = { key: string; label: string; display?: "money" | "number" | "date" | "sku" | "overdue" | "percent" };
const numeric = new Set<Column["display"]>(["money", "number", "overdue", "percent"]);

export function DataTable({ columns, rows, currency = "USD", initialRows }: {
  columns: Column[]; rows: DataRow[]; currency?: string; initialRows?: number;
}) {
  const [expanded, setExpanded] = useState(false);
  if (!rows.length) return <p className="empty">No hay registros para este período.</p>;
  const visible = expanded || !initialRows ? rows : rows.slice(0, initialRows);
  return <>
    <div className="overflow-x-auto" data-report-table={JSON.stringify({
      columns: columns.map(({ label }) => label), rows: rows.map((row) => columns.map(({ key }) => row[key])),
    })}><table className="data-table">
      <thead><tr>{columns.map((column) => <th key={column.key} scope="col" className={cn(numeric.has(column.display) && "text-right")}>{column.label}</th>)}</tr></thead>
      <tbody>{visible.map((row, i) => <tr key={i}>{columns.map((column, index) => {
        const value = row[column.key];
        const style = column.display;
        const display = style === "money" || style === "overdue" ? money(value, currency) :
          style === "number" ? number(value, Number(value) % 1 ? 2 : 0) :
          style === "percent" ? (value == null ? "—" : `${number(value, 1)}%`) :
          style === "date" && typeof value === "string" ? localDate(value) : value == null ? "—" : String(value);
        return <td key={column.key} className={cn(index === 0 && "font-medium", style === "sku" && "font-mono text-xs", numeric.has(style) && "text-right whitespace-nowrap", style === "overdue" && "font-semibold text-crimson")}>{display}</td>;
      })}</tr>)}</tbody>
    </table></div>
    {initialRows && rows.length > initialRows ? <Button variant="ghost" className="mt-2" onClick={() => setExpanded(!expanded)}>{expanded ? "Ver menos" : `Ver los ${rows.length} registros`}</Button> : null}
  </>;
}

export function ExcelButton({ path }: { path: string }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function download() {
    setBusy(true);
    setError("");
    try { await downloadExcel(path); }
    catch (issue) { setError(issue instanceof Error ? issue.message : "No se pudo descargar el archivo."); }
    finally { setBusy(false); }
  }
  return <div className="flex flex-wrap items-center gap-2">
    <Button variant="outline" disabled={busy} onClick={() => void download()}><SolarIcon name="download" />{busy ? "Exportando…" : "Exportar a Excel"}</Button>
    {error && <small role="alert" className="text-crimson">{error}</small>}
  </div>;
}
