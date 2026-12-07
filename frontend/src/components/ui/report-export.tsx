"use client";

import { useState, type RefObject } from "react";
import { Button } from "./button";
import { SolarIcon } from "./solar-icon";
import { exportPdf } from "@/lib/report-export";
import { downloadExcel } from "@/lib/excel-download";

export function ReportExport({ source, title, context, filename, excelPath, excelPayload }: {
  source: RefObject<HTMLElement | null>; title: string; context: string; filename: string; excelPath: string; excelPayload?: unknown;
}) {
  const [busy, setBusy] = useState<"excel" | "pdf">();
  const [error, setError] = useState("");
  async function download(format: "excel" | "pdf") {
    if (format === "pdf" && !source.current) return;
    setBusy(format);
    setError("");
    try {
      if (format === "excel") await downloadExcel(excelPath, excelPayload);
      else if (source.current) await exportPdf(source.current, title, context, filename);
    } catch (issue) { setError(issue instanceof Error ? issue.message : "No se pudo generar el reporte."); }
    finally { setBusy(undefined); }
  }
  return <div className="flex flex-wrap items-center gap-2">
    <Button variant="outline" disabled={!!busy} onClick={() => void download("excel")}>
      <SolarIcon name="download" />{busy === "excel" ? "Exportando…" : <><span className="max-sm:hidden">Exportar a </span>Excel</>}
    </Button>
    <Button variant="outline" disabled={!!busy} onClick={() => void download("pdf")}>
      <SolarIcon name="download" />{busy === "pdf" ? "Exportando…" : <><span className="max-sm:hidden">Exportar a </span>PDF</>}
    </Button>
    {error && <span className="text-xs text-crimson" role="alert">{error}</span>}
  </div>;
}
