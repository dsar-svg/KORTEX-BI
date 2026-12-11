"use client";

import { useState } from "react";
import { Button } from "./button";
import { SolarIcon } from "./solar-icon";
import { excelDocument, pdfDocument, printDocument, type Printable } from "@/lib/printable";

export function DocumentActions({ doc, filename, excelPath, onExcel, disabled }: {
  doc: () => Printable; filename: string; excelPath?: string; onExcel?: () => Promise<void>; disabled?: boolean;
}) {
  const [busy, setBusy] = useState<"pdf" | "excel">();
  const [error, setError] = useState("");
  async function run(kind: "pdf" | "excel") {
    setBusy(kind); setError("");
    try { await (kind === "pdf" ? pdfDocument(doc(), filename) : onExcel ? onExcel() : excelDocument(doc(), excelPath)); }
    catch (issue) { setError(issue instanceof Error ? issue.message : "No se pudo generar el archivo."); }
    finally { setBusy(undefined); }
  }
  return <div className="flex flex-wrap items-center gap-2">
    <Button variant="outline" disabled={disabled} onClick={() => printDocument(doc())}>Imprimir</Button>
    <Button variant="outline" disabled={!!busy || disabled} onClick={() => void run("pdf")}><SolarIcon name="download" />{busy === "pdf" ? "Generando…" : "PDF"}</Button>
    <Button variant="outline" disabled={!!busy || disabled} onClick={() => void run("excel")}><SolarIcon name="download" />{busy === "excel" ? "Generando…" : "Excel"}</Button>
    {error && <span role="alert" className="text-xs text-crimson">{error}</span>}
  </div>;
}
