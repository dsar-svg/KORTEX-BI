import type { Cell } from "@/lib/api";

type Grid = { columns: string[]; rows: Cell[][] };
type Image = { png: string; width: number; height: number };
type Section = Grid & { title: string; image?: Image };

async function chartImage(chart: HTMLElement): Promise<Image | undefined> {
  const svg = chart.querySelector<SVGSVGElement>("svg.recharts-surface");
  if (!svg) return;
  const { width, height } = svg.getBoundingClientRect();
  if (!width || !height) return;
  const clone = svg.cloneNode(true) as SVGSVGElement;
  clone.setAttribute("xmlns", "http://www.w3.org/2000/svg");
  clone.setAttribute("width", String(width));
  clone.setAttribute("height", String(height));
  clone.removeAttribute("style");
  clone.querySelectorAll("text").forEach((text) => text.setAttribute("font-family", "Arial, sans-serif"));
  const url = URL.createObjectURL(new Blob([new XMLSerializer().serializeToString(clone)], { type: "image/svg+xml;charset=utf-8" }));
  try {
    const image = new window.Image();
    image.src = url;
    await image.decode();
    const canvas = document.createElement("canvas");
    const legend = Array.from(chart.querySelectorAll<HTMLElement>("li")).map((item) => ({
      text: item.innerText.replace(/\s+/g, " ").trim(),
      color: item.querySelector("svg")?.getAttribute("fill") ??
        item.querySelector<HTMLElement>("[style*='background']")?.style.backgroundColor ?? "#0F4C81",
    })).filter(({ text }) => text);
    const imageHeight = height + legend.length * 19;
    canvas.width = Math.ceil(width * 2);
    canvas.height = Math.ceil(imageHeight * 2);
    const context = canvas.getContext("2d");
    if (!context) throw new Error("El navegador no pudo preparar la gráfica.");
    context.scale(2, 2);
    context.fillStyle = "#FFFFFF";
    context.fillRect(0, 0, width, imageHeight);
    context.drawImage(image, 0, 0, width, height);
    context.font = "12px Arial";
    legend.forEach(({ text, color }, index) => {
      const y = height + index * 19;
      context.fillStyle = color;
      context.fillRect(8, y + 4, 8, 8);
      context.fillStyle = "#334155";
      context.fillText(text, 23, y + 12, Math.max(width - 30, 10));
    });
    return { png: canvas.toDataURL("image/png"), width, height: imageHeight };
  } finally {
    URL.revokeObjectURL(url);
  }
}

async function collect(root: HTMLElement): Promise<Section[]> {
  const metrics = Array.from(root.querySelectorAll<HTMLElement>("[data-report-metric]"), (node) =>
    JSON.parse(node.dataset.reportMetric!) as Cell[]);
  const content = await Promise.all(Array.from(root.querySelectorAll<HTMLElement>("[data-report-chart], [data-report-table], [data-report-values]"),
    async (node) => {
      const chart = node.dataset.reportChart;
      const values = JSON.parse(chart ?? node.dataset.reportTable ?? node.dataset.reportValues!) as Grid;
      const title = node.closest("[data-report-panel]")?.getAttribute("data-report-panel") ?? "Resultados";
      return { ...values, title, image: chart ? await chartImage(node) : undefined };
    }));
  const narrative = root.querySelector<HTMLElement>("[data-report-narrative]")?.innerText.trim();
  return [
    ...(metrics.length ? [{ title: "Indicadores", columns: ["Indicador", "Valor"], rows: metrics }] : []),
    ...(narrative ? [{ title: "Análisis", columns: ["Respuesta"], rows: narrative.split(/\n+/).map((line) => [line]) }] : []),
    ...content,
  ];
}

function download(bytes: Uint8Array<ArrayBuffer>, type: string, filename: string) {
  const url = URL.createObjectURL(new Blob([bytes], { type }));
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.append(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export async function exportReport(root: HTMLElement, format: "excel" | "pdf", title: string, context: string, filename: string) {
  const sections = await collect(root);
  if (format === "excel") {
    const { default: ExcelJS } = await import("exceljs");
    const workbook = new ExcelJS.Workbook();
    const summary = workbook.addWorksheet("Reporte");
    summary.getColumn(1).width = 60;
    summary.addRow([title]).font = { bold: true, size: 15 };
    summary.addRow([context]);
    const plots = sections.some(({ image }) => image) ? workbook.addWorksheet("Gráficas") : null;
    let chartRow = 1;
    for (const [index, section] of sections.entries()) {
      const tab = workbook.addWorksheet(`${index + 1} ${section.title.replace(/[:\\/\[\]?*]/g, "").slice(0, 25)}`);
      tab.addRow(section.columns).font = { bold: true, color: { argb: "FF0F4C81" } };
      tab.views = [{ state: "frozen", ySplit: 1 }];
      for (const row of section.rows) tab.addRow(row);
      tab.columns.forEach((column, index) => { column.width = Math.max(18, Math.min(46, section.columns[index].length + 8)); });
      if (section.columns.length === 1) {
        tab.getColumn(1).width = 95;
        tab.getColumn(1).alignment = { wrapText: true, vertical: "top" };
      }
      if (section.image && plots) {
        const { png, height, width } = section.image;
        const scaledWidth = Math.min(width, 720);
        const scaledHeight = (height * scaledWidth) / width;
        plots.getCell(chartRow, 1).value = section.title;
        plots.getCell(chartRow, 1).font = { bold: true };
        const image = workbook.addImage({ base64: png, extension: "png" });
        plots.addImage(image, { tl: { col: 0, row: chartRow }, ext: { width: scaledWidth, height: scaledHeight } });
        chartRow += Math.ceil(scaledHeight / 20) + 3;
      }
    }
    const buffer = await workbook.xlsx.writeBuffer();
    download(new Uint8Array(buffer), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", `${filename}.xlsx`);
    return;
  }
  const { jsPDF } = await import("jspdf");
  const pdf = new jsPDF({ orientation: "landscape", unit: "mm", format: "a4", compress: true });
  const left = 15;
  const usable = 267;
  let y = 16;
  function space(height: number) {
    if (y + height > 195) { pdf.addPage(); y = 16; }
  }
  pdf.setTextColor("#0F4C81").setFont("helvetica", "bold").setFontSize(18).text(title, left, y);
  pdf.setTextColor("#334155").setFont("helvetica", "normal").setFontSize(10);
  const caption = pdf.splitTextToSize(context, usable) as string[];
  pdf.text(caption, left, y + 7);
  y += 14 + caption.length * 4;
  for (const section of sections) {
    const imageHeight = section.image ? Math.min(92, usable * section.image.height / section.image.width) : 0;
    space(24 + imageHeight);
    pdf.setFont("helvetica", "bold").setFontSize(12).text(section.title, left, y);
    y += 6;
    if (section.image) {
      const imageWidth = imageHeight * section.image.width / section.image.height;
      pdf.addImage(section.image.png, "PNG", left, y, imageWidth, imageHeight);
      y += imageHeight + 4;
    }
    const cellWidth = usable / section.columns.length;
    function row(values: Cell[], header = false) {
      pdf.setFont("helvetica", header ? "bold" : "normal").setFontSize(8);
      const cells = values.map((value) => pdf.splitTextToSize(String(value ?? "—"), cellWidth - 4) as string[]);
      const height = Math.max(1, ...cells.map((lines) => lines.length)) * 4 + 2;
      if (y + height > 195 && !header) {
        pdf.addPage();
        y = 16;
        row(section.columns, true);
        pdf.setFont("helvetica", "normal");
      }
      if (header) {
        pdf.setFillColor("#E6F0F8").rect(left, y - 3.5, usable, height, "F");
      }
      cells.forEach((lines, index) => pdf.text(lines, left + 2 + index * cellWidth, y));
      y += height;
    }
    if (section.columns.length) {
      row(section.columns, true);
      section.rows.forEach((values) => row(values));
    }
    y += 6;
  }
  download(new Uint8Array(pdf.output("arraybuffer")), "application/pdf", `${filename}.pdf`);
}
