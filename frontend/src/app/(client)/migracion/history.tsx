"use client";

import { useCallback, useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { api } from "@/lib/api";
import { downloadExcel } from "@/lib/excel-download";

type Summary = { count: number; duplicates: number; duplicate_ids: string[]; pending: string;
  totals: Record<string, string>; net: Record<string, string>; deposits: number };
type Preview = { errors: string[]; token?: string; batch_id?: string; summary?: Summary;
  preview?: { sale: string; document: string; customer: string; total: string; pending: string }[] };
type Batch = { id: string; kind: string; source: string; cutoff: string; created_at: string; reversed_at: string | null; summary: Summary };
const base = "/migracion/historial";
const totals = (values: Record<string, string>) => Object.entries(values).map(([currency, value]) =>
  new Intl.NumberFormat("es-VE", { style: "currency", currency }).format(Number(value))).join(" · ");

export function HistoryImport({ financing }: { financing: boolean }) {
  const [source, setSource] = useState("");
  const [cutoff, setCutoff] = useState("");
  const [kind, setKind] = useState("historicas");
  const [file, setFile] = useState<File>();
  const [result, setResult] = useState<Preview>();
  const [batches, setBatches] = useState<Batch[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const reload = useCallback(async () => {
    const list = await api<Batch[]>(base + "/lotes");
    setBatches(list);
    const active = list.find(b => !b.reversed_at);
    if (active) setCutoff(active.cutoff);
  }, []);
  useEffect(() => { void reload().catch(e => setError(e.message)); }, [reload]);

  async function run(action: () => Promise<void>) {
    setBusy(true); setError("");
    try { await action(); } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }
  async function upload(confirm?: string) {
    if (!file) return;
    const query = new URLSearchParams({ source, cutoff });
    if (confirm) query.set("confirm", confirm);
    setResult(undefined);
    const response = await api<Preview>(base + "/" + kind + "?" + query, {
      method: "POST", body: file, headers: { "Content-Type": "application/octet-stream" },
    });
    setResult(response);
    if (response.batch_id) await reload();
  }
  const summary = result?.summary;
  return <Card className="grid gap-4">
    <h3 className="text-lg font-semibold">4. Ventas históricas y financiadas</h3>
    <p className="text-sm">Carga primero las ventas de los últimos 12 meses. Para los fiados pendientes usa antes el paso 3 con el mismo cliente y documento. Excluye de ese paso las deudas financiadas.</p>
    <p className="text-sm text-muted">{financing ? "Después importa las financiadas con el mismo origen, corte e ID de venta. Incluye operaciones anteriores si aún tienen cuotas pendientes." : "Para importar financiadas debes activar el complemento o un plan compatible."} Estas cargas no mueven caja ni existencias.</p>
    <fieldset disabled={busy} className="grid gap-3 md:grid-cols-3" onChange={() => { setResult(undefined); setError(""); }}>
      <label className="field-label">Archivo
        <select className="field" value={kind} onChange={e => { setKind(e.target.value); setFile(undefined); }}>
          <option value="historicas">Ventas históricas</option>
          {financing && <option value="financiadas">Ventas financiadas</option>}
        </select></label>
      <label className="field-label">Sistema de origen
        <input className="field" maxLength={80} placeholder="Ej. Treinta" value={source} onChange={e => setSource(e.target.value)} /></label>
      <label className="field-label">Corte inclusive
        <input className="field" type="date" value={cutoff} disabled={batches.some(b => !b.reversed_at)} onChange={e => setCutoff(e.target.value)} /></label>
      <input key={kind} aria-label="Archivo Excel de ventas" type="file" accept=".xlsx" className="min-w-0 text-sm" onChange={e => setFile(e.target.files?.[0])} />
      <Button variant="outline" onClick={() => void run(async () => { await downloadExcel(base + "/plantilla/" + kind); })}>Descargar plantilla v1</Button>
      <Button disabled={!file || !source.trim() || !cutoff || busy} onClick={() => void run(() => upload())}>Vista previa</Button>
    </fieldset>
    {busy && <p role="status">Procesando…</p>}
    {error && <p role="alert" className="notice-error">{error}</p>}
    {!!result?.errors.length && <ul role="alert" className="notice-error max-h-56 overflow-auto">
      {result.errors.map((msg, i) => <li key={i}>{msg}</li>)}</ul>}
    {summary && <div className="grid gap-2 text-sm">
      <p>{summary.count} nuevos · {summary.duplicates} duplicados omitidos {summary.duplicate_ids.join(", ")}</p>
      <p>Total de documentos · {totals(summary.totals) || "—"} · Saldo al corte USD {summary.pending}</p>
      {!!Object.keys(summary.net).length && <p>{summary.deposits} depósitos · Cobros netos históricos {totals(summary.net)}</p>}
      {!!result.preview?.length && <div className="overflow-auto"><table className="w-full text-left">
        <caption>Primeros 10 documentos nuevos</caption>
        <thead><tr>{["ID", "Documento", "Cliente", "Total USD", "Saldo USD"].map(h => <th key={h}>{h}</th>)}</tr></thead>
        <tbody>{result.preview.map(row => <tr key={row.sale}><td>{row.sale}</td><td>{row.document}</td><td>{row.customer}</td><td>{row.total}</td><td>{row.pending}</td></tr>)}</tbody>
      </table></div>}
      {result.batch_id ? <p role="status" className="notice-ok">Lote registrado · {result.batch_id}</p>
        : !result.errors.length && summary.count > 0 && result.token &&
          <Button disabled={busy} onClick={() => void run(() => upload(result.token))}>Confirmar importación</Button>}
    </div>}
    {!!batches.length && <details><summary className="cursor-pointer font-semibold">Lotes de ventas ({batches.length})</summary>
      {batches.map(b => <div key={b.id} className="flex flex-wrap items-center justify-between gap-2 border-t border-line py-3 text-sm">
        <div>{b.kind} · {b.source} · corte {b.cutoff} · {b.summary.count} documentos
          <p className="text-xs text-muted">{new Date(b.created_at).toLocaleString("es-VE")} · {b.id}</p></div>
        {b.reversed_at ? <span>Revertido</span> : <Button disabled={busy} variant="outline" onClick={() => {
          if (!window.confirm("¿Revertir este lote y retirar sus cuotas importadas? Se conservarán los saldos del paso 3.")) return;
          void run(async () => {
            await api(base + "/lotes/" + b.id + "/revertir", { method: "POST" });
            setResult(undefined); await reload();
          });
        }}>Revertir lote</Button>}
      </div>)}</details>}
  </Card>;
}
