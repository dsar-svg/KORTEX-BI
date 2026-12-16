"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { api } from "@/lib/api";
import { downloadExcel } from "@/lib/excel-download";
import { money, number } from "@/lib/utils";
import { HistoryImport } from "./history";
import { GettingStarted } from "./getting-started";

type Kind = "productos" | "clientes" | "saldos";
type Summary = { history_enabled: boolean; financing_enabled: boolean; products: number; customers: number; warehouses: number; opening_balances: number };
type Result = { rows: number; created: number; updated?: number; skipped?: number; stock_changes?: number; new_customers?: number; total_usd?: number };

const steps: { kind: Kind; title: string; detail: string; columns: string; link: { href: string; label: string } }[] = [
  { kind: "productos", title: "1. Productos y existencias",
    detail: "Crea o actualiza productos y deja la existencia de cada almacén igual a la del archivo. Si no hay código, se busca por nombre.",
    columns: "Obligatorias: Nombre y Precio. Opcionales: Código/SKU, Categoría, Costo, Precio mayor, IVA, Cantidad/Existencia, Almacén.",
    link: { href: "/almacen", label: "Ver productos" } },
  { kind: "clientes", title: "2. Clientes",
    detail: "Crea o actualiza clientes por RIF/cédula o por nombre, con sus condiciones de crédito.",
    columns: "Obligatoria: Nombre. Opcionales: RIF/Cédula, Teléfono, Correo, Dirección, Contacto, Lista de precios (mayor o detal), Límite de crédito, Días de crédito, Notas.",
    link: { href: "/facturacion/clientes", label: "Ver clientes" } },
  { kind: "saldos", title: "3. Saldos por cobrar (fiados)",
    detail: "Cada deuda queda como una nota de entrega a crédito sin mover inventario, lista para cobrarla en Cuentas por cobrar. Subir el mismo archivo otra vez no duplica.",
    columns: "Obligatorias: Cliente y Saldo/Deuda. Opcionales: RIF/Cédula, Documento, Fecha, Vencimiento, Moneda (USD o Bs; Bs se pasa a USD con la tasa BCV).",
    link: { href: "/cobranzas/notas", label: "Ver notas por cobrar" } },
];

function describe(kind: Kind, result: Result) {
  if (kind === "saldos") return `${result.created} saldos cargados por ${money(result.total_usd ?? 0)}${result.skipped ? `, ${result.skipped} ya existían` : ""}${result.new_customers ? `, ${result.new_customers} clientes nuevos` : ""}.`;
  return `${result.rows} filas: ${result.created} nuevos y ${result.updated ?? 0} actualizados${result.stock_changes ? `, ${result.stock_changes} existencias ajustadas` : ""}.`;
}

export function MigrationPage() {
  const [summary, setSummary] = useState<Summary>();
  const [busy, setBusy] = useState<Kind | null>(null);
  const [notices, setNotices] = useState<Partial<Record<Kind, { error: boolean; text: string }>>>({});
  const [version, setVersion] = useState(0);
  useEffect(() => { api<Summary>("/migracion/resumen").then(setSummary).catch(() => undefined); }, [version]);
  async function upload(kind: Kind, file: File) {
    setBusy(kind); setNotices((current) => ({ ...current, [kind]: undefined }));
    try {
      const result = await api<Result>(`/migracion/${kind}`, { method: "POST", body: file, headers: { "Content-Type": "application/octet-stream" } });
      setNotices((current) => ({ ...current, [kind]: { error: false, text: describe(kind, result) } }));
      setVersion((value) => value + 1);
    } catch (reason) {
      setNotices((current) => ({ ...current, [kind]: { error: true, text: (reason as Error).message } }));
    } finally { setBusy(null); }
  }
  async function template(kind: Kind) {
    try { await downloadExcel(`/migracion/plantilla/${kind}`); }
    catch (reason) { setNotices((current) => ({ ...current, [kind]: { error: true, text: (reason as Error).message } })); }
  }
  const counts: Record<Kind, string> = summary ? {
    productos: `${number(summary.products)} productos en ${number(summary.warehouses)} almacenes`,
    clientes: `${number(summary.customers)} clientes`,
    saldos: `${number(summary.opening_balances)} saldos iniciales`,
  } : { productos: "", clientes: "", saldos: "" };
  return <main className="workspace grid max-w-4xl gap-5">
    <GettingStarted key={version} />
    <Card className="grid gap-2">
      <h2>Migración inicial</h2>
      <p className="text-sm text-muted">Trae lo que tienes en tu sistema actual (Treinta, otro programa o un Excel propio) en tres pasos, en este orden.
        En Treinta, descarga el reporte de inventario y la lista de clientes y deudas en Excel; también sirve copiar los datos a la plantilla de KÓRTEX.
        En los pasos 1 a 3 las columnas se reconocen por su nombre, sin importar el orden, y el encabezado puede estar en cualquiera de las primeras 10 filas.</p>
      <p className="text-xs text-muted">Formato .xlsx. Si tu sistema exporta .csv, ábrelo en Excel y guárdalo como .xlsx.</p>
    </Card>
    {steps.map((step) => {
      const notice = notices[step.kind];
      return <Card key={step.kind} className="grid gap-3">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div><h3 className="text-lg font-semibold">{step.title}</h3><p className="text-sm text-muted">{counts[step.kind]}</p></div>
          <Link className="text-sm font-semibold text-primary hover:underline" href={step.link.href}>{step.link.label}</Link>
        </div>
        <p className="text-sm">{step.detail}</p>
        <p className="text-xs text-muted">{step.columns}</p>
        <div className="flex flex-wrap gap-2">
          <label className="inline-flex cursor-pointer items-center rounded-xl bg-primary px-4 py-2 text-sm font-semibold text-white focus-within:ring-2 focus-within:ring-primary/40">
            {busy === step.kind ? "Importando…" : "Subir Excel"}
            <input type="file" accept=".xlsx" className="sr-only" disabled={busy !== null}
              onChange={(event) => { const file = event.target.files?.[0]; event.target.value = ""; if (file) void upload(step.kind, file); }} /></label>
          <Button variant="outline" onClick={() => void template(step.kind)}>Descargar plantilla</Button>
        </div>
        {notice && <p role={notice.error ? "alert" : "status"} className={notice.error ? "notice-error" : "notice-ok"}>{notice.text}</p>}
      </Card>;
    })}
    {summary?.history_enabled && <HistoryImport financing={summary.financing_enabled} />}
  </main>;
}
