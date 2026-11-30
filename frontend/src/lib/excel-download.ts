const mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";

export async function downloadExcel(path: string, payload?: unknown) {
  const response = await fetch(`/api${path}`, payload === undefined ? { cache: "no-store" } : {
    method: "POST", cache: "no-store", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload),
  });
  if (!response.ok || !response.headers.get("Content-Type")?.startsWith(mime)) {
    const error = await response.json().catch(() => null);
    throw new Error(typeof error?.detail === "string" ? error.detail : "No se pudo descargar el Excel.");
  }
  const filename = /filename="([A-Za-z0-9_.-]+\.xlsx)"/i.exec(response.headers.get("Content-Disposition") ?? "")?.[1];
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = filename ?? "KORTEX_Reporte.xlsx";
  document.body.append(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
