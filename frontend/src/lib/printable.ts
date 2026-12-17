// Un solo modelo para imprimir, descargar en PDF y descargar en Excel cualquier documento (notas, recibos, estados de cuenta).
import { downloadExcel } from "@/lib/excel-download";

export type Align = "left" | "right";
export type Printable = {
  title: string; number?: string; badge?: string; date?: string; company: string; filename?: string;
  blocks: { label: string; lines: string[] }[];
  columns: { label: string; align?: Align; width?: number }[];
  rows: string[][];
  totals: { label: string; value: string; strong?: boolean }[];
  notes?: string; footer?: string;
};

const escape = (value: string) => value.replace(/[&<>"']/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[char] ?? char);
const safeName = (value: string) => value.normalize("NFD").replace(/[^\w.-]+/g, "_").replace(/_+/g, "_").slice(0, 80);

function html(doc: Printable) {
  const align = (index: number) => doc.columns[index]?.align === "right" ? ' class="r"' : "";
  return `<!doctype html><html lang="es"><head><meta charset="utf-8"><title>${escape(doc.title)} ${escape(doc.number ?? "")}</title><style>
  @page { size: letter; margin: 14mm; }
  * { box-sizing: border-box; } body { font: 11px/1.45 Arial, Helvetica, sans-serif; color: #0f172a; margin: 0; }
  header { display: flex; justify-content: space-between; align-items: flex-start; border-bottom: 2px solid #0f4c81; padding-bottom: 10px; margin-bottom: 14px; }
  .company { font-size: 16px; font-weight: 700; color: #0f4c81; } .muted { color: #475569; }
  .doc { text-align: right; } .doc .kind { font-size: 10px; letter-spacing: .08em; text-transform: uppercase; color: #475569; }
  .doc .num { font-size: 20px; font-weight: 700; } .badge { display: inline-block; margin-top: 4px; padding: 1px 8px; border: 1px solid #0f4c81; border-radius: 10px; font-size: 10px; color: #0f4c81; }
  .blocks { display: grid; grid-template-columns: repeat(${Math.min(doc.blocks.length, 3) || 1}, 1fr); gap: 10px; margin-bottom: 14px; }
  .block { background: #f1f5f9; border-radius: 6px; padding: 8px 10px; min-width: 0; overflow-wrap: anywhere; } .block b { display: block; font-size: 9px; text-transform: uppercase; letter-spacing: .06em; color: #475569; margin-bottom: 2px; }
  table { width: 100%; border-collapse: collapse; } th { background: #0f4c81; color: #fff; font-weight: 600; text-align: left; padding: 6px 8px; font-size: 10px; }
  td { padding: 6px 8px; border-bottom: 1px solid #e2e8f0; vertical-align: top; overflow-wrap: anywhere; } tr:nth-child(even) td { background: #f8fafc; } .r { text-align: right; }
  .totals { margin: 12px 0 0 auto; width: 260px; } .totals div { display: flex; justify-content: space-between; padding: 3px 0; }
  .totals .strong { border-top: 1px solid #0f172a; font-weight: 700; font-size: 13px; padding-top: 5px; }
  .notes { margin-top: 16px; padding: 8px 10px; border-left: 3px solid #0f4c81; background: #f8fafc; }
  footer { margin-top: 24px; font-size: 9px; color: #64748b; text-align: center; }
  </style></head><body>
  <header><div><div class="company">${escape(doc.company)}</div>${doc.date ? `<div class="muted">${escape(doc.date)}</div>` : ""}</div>
  <div class="doc"><div class="kind">${escape(doc.title)}</div>${doc.number ? `<div class="num">${escape(doc.number)}</div>` : ""}${doc.badge ? `<span class="badge">${escape(doc.badge)}</span>` : ""}</div></header>
  ${doc.blocks.length ? `<section class="blocks">${doc.blocks.map((block) => `<div class="block"><b>${escape(block.label)}</b>${block.lines.map(escape).join("<br>")}</div>`).join("")}</section>` : ""}
  <table><thead><tr>${doc.columns.map((column, index) => `<th${align(index)}>${escape(column.label)}</th>`).join("")}</tr></thead>
  <tbody>${doc.rows.map((row) => `<tr>${row.map((cell, index) => `<td${align(index)}>${escape(cell)}</td>`).join("")}</tr>`).join("")}</tbody></table>
  ${doc.totals.length ? `<div class="totals">${doc.totals.map((item) => `<div${item.strong ? ' class="strong"' : ""}><span>${escape(item.label)}</span><span>${escape(item.value)}</span></div>`).join("")}</div>` : ""}
  ${doc.notes ? `<div class="notes"><b>Notas:</b> ${escape(doc.notes)}</div>` : ""}
  <footer>${escape(doc.footer ?? "Documento generado con KÓRTEX")}</footer></body></html>`;
}

export function printDocument(doc: Printable) {
  const frame = document.createElement("iframe");
  frame.setAttribute("aria-hidden", "true");
  frame.style.cssText = "position:fixed;right:0;bottom:0;width:0;height:0;border:0";
  document.body.append(frame);
  const view = frame.contentWindow;
  if (!view) { frame.remove(); return; }
  view.document.open();
  view.document.write(html(doc));
  view.document.close();
  view.addEventListener("afterprint", () => frame.remove());
  window.setTimeout(() => { view.focus(); view.print(); window.setTimeout(() => frame.remove(), 60000); }, 150);
}

export async function pdfDocument(doc: Printable, filename: string) {
  const { jsPDF } = await import("jspdf");
  const pdf = new jsPDF({ unit: "pt", format: "letter" });
  const width = pdf.internal.pageSize.getWidth();
  const height = pdf.internal.pageSize.getHeight();
  const margin = 40;
  const inner = width - margin * 2;
  let y = margin;
  const blue: [number, number, number] = [15, 76, 129];
  const ensure = (needed: number) => { if (y + needed > height - margin) { pdf.addPage(); y = margin; } };
  // Encabezado
  pdf.setFont("helvetica", "bold").setFontSize(15);
  const companyLines = pdf.splitTextToSize(doc.company, inner - 230) as string[];
  pdf.setTextColor(...blue).text(companyLines, margin, y + 12);
  pdf.setFont("helvetica", "normal").setFontSize(9).setTextColor(71, 85, 105).text(doc.title.toUpperCase(), width - margin, y + 4, { align: "right" });
  if (doc.number) pdf.setFont("helvetica", "bold").setFontSize(17).setTextColor(15, 23, 42).text(doc.number, width - margin, y + 22, { align: "right" });
  if (doc.date) pdf.setFont("helvetica", "normal").setFontSize(9).setTextColor(71, 85, 105).text(doc.date, margin, y + 12 + companyLines.length * 18 + 2);
  if (doc.badge) pdf.setFontSize(9).setTextColor(...blue).text(doc.badge, width - margin, y + 36, { align: "right" });
  y += Math.max(44, 18 + companyLines.length * 18 + 12);
  pdf.setDrawColor(...blue).setLineWidth(1.5).line(margin, y, width - margin, y);
  y += 14;
  // Bloques de datos
  if (doc.blocks.length) {
    const count = Math.min(doc.blocks.length, 3);
    const boxWidth = (inner - (count - 1) * 8) / count;
    const lines = doc.blocks.map((block) => block.lines.flatMap((line) => pdf.splitTextToSize(line, boxWidth - 16) as string[]));
    const boxHeight = 24 + Math.max(...lines.map((item) => item.length)) * 11;
    doc.blocks.slice(0, 3).forEach((block, index) => {
      const x = margin + index * (boxWidth + 8);
      pdf.setFillColor(241, 245, 249).roundedRect(x, y, boxWidth, boxHeight, 4, 4, "F");
      pdf.setFont("helvetica", "bold").setFontSize(7.5).setTextColor(71, 85, 105).text(block.label.toUpperCase(), x + 8, y + 13);
      pdf.setFont("helvetica", "normal").setFontSize(9).setTextColor(15, 23, 42).text(lines[index], x + 8, y + 26);
    });
    y += boxHeight + 14;
  }
  // Tabla
  const weights = doc.columns.map((column) => column.width ?? 1);
  const unit = inner / weights.reduce((sum, value) => sum + value, 0);
  const widths = weights.map((value) => value * unit);
  const header = () => {
    pdf.setFillColor(...blue).rect(margin, y, inner, 18, "F");
    pdf.setFont("helvetica", "bold").setFontSize(8.5).setTextColor(255, 255, 255);
    let x = margin;
    doc.columns.forEach((column, index) => {
      pdf.text(column.label, column.align === "right" ? x + widths[index] - 5 : x + 5, y + 12, { align: column.align === "right" ? "right" : "left" });
      x += widths[index];
    });
    y += 18;
  };
  header();
  pdf.setFont("helvetica", "normal").setFontSize(9);
  doc.rows.forEach((row, rowIndex) => {
    const cells = row.map((cell, index) => pdf.splitTextToSize(cell, widths[index] - 10) as string[]);
    const rowHeight = Math.max(...cells.map((item) => item.length)) * 11 + 8;
    if (y + rowHeight > height - margin) { pdf.addPage(); y = margin; header(); pdf.setFont("helvetica", "normal").setFontSize(9); }
    if (rowIndex % 2) pdf.setFillColor(248, 250, 252).rect(margin, y, inner, rowHeight, "F");
    pdf.setTextColor(15, 23, 42);
    let x = margin;
    cells.forEach((lines, index) => {
      const right = doc.columns[index]?.align === "right";
      pdf.text(lines, right ? x + widths[index] - 5 : x + 5, y + 12, { align: right ? "right" : "left" });
      x += widths[index];
    });
    y += rowHeight;
    pdf.setDrawColor(226, 232, 240).setLineWidth(0.5).line(margin, y, width - margin, y);
  });
  // Totales
  if (doc.totals.length) {
    y += 10;
    ensure(doc.totals.length * 15 + 10);
    const left = width - margin - 220;
    doc.totals.forEach((item) => {
      if (item.strong) { pdf.setDrawColor(15, 23, 42).setLineWidth(0.8).line(left, y + 2, width - margin, y + 2); y += 4; }
      pdf.setFont("helvetica", item.strong ? "bold" : "normal").setFontSize(item.strong ? 11 : 9.5).setTextColor(15, 23, 42);
      pdf.text(item.label, left, y + 11).text(item.value, width - margin, y + 11, { align: "right" });
      y += item.strong ? 17 : 14;
    });
  }
  if (doc.notes) {
    const lines = pdf.splitTextToSize(`Notas: ${doc.notes}`, inner - 16) as string[];
    y += 12; ensure(lines.length * 11 + 14);
    pdf.setFillColor(248, 250, 252).rect(margin, y, inner, lines.length * 11 + 10, "F").setFillColor(...blue).rect(margin, y, 3, lines.length * 11 + 10, "F");
    pdf.setFont("helvetica", "normal").setFontSize(9).setTextColor(15, 23, 42).text(lines, margin + 10, y + 13);
  }
  const pages = pdf.getNumberOfPages();
  for (let page = 1; page <= pages; page += 1) {
    pdf.setPage(page).setFont("helvetica", "normal").setFontSize(8).setTextColor(100, 116, 139);
    pdf.text(`${doc.footer ?? "Documento generado con KÓRTEX"} · Página ${page} de ${pages}`, width / 2, height - 20, { align: "center" });
  }
  pdf.save(`${safeName(filename)}.pdf`);
}

export async function excelDocument(doc: Printable, path = "/facturacion/exportar") {
  await downloadExcel(path, doc);
}
