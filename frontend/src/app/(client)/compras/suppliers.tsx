"use client";

import Link from "next/link";
import { useEffect, useState, type FormEvent } from "react";
import { useSession } from "@/components/layout/session";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { DocumentActions } from "@/components/ui/document-actions";
import { KortexSpinner } from "@/components/ui/kortex-spinner";
import { api, purchasesPath } from "@/lib/api";
import { excelDocument, type Printable } from "@/lib/printable";
import { localDate, money } from "@/lib/utils";

type Supplier = { id: string; name: string; tax_id: string | null; phone: string | null; email: string | null; address: string | null; contact_name: string | null; credit_days: number; notes: string | null; is_active: boolean; balance: number; overdue: number };
type Statement = { supplier: Supplier; events: { date: string; document: string; purchase_id: string | null; kind: "invoice" | "payment"; detail: string; debit: number; credit: number; balance: number }[]; opening: number; balance: number; open_total: number; unapplied: number };
const CHUNK = 500;

export function SuppliersPage() {
  const [suppliers, setSuppliers] = useState<Supplier[]>();
  const [query, setQuery] = useState("");
  const [editing, setEditing] = useState<Supplier | "new" | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [version, setVersion] = useState(0);
  const [error, setError] = useState("");
  const reload = () => setVersion((value) => value + 1);
  useEffect(() => {
    const sync = () => setSelected(new URLSearchParams(window.location.search).get("proveedor"));
    sync();
    window.addEventListener("popstate", sync);
    return () => window.removeEventListener("popstate", sync);
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    api<Supplier[]>("/compras/proveedores", { signal: controller.signal }).then((rows) => {
      if (!controller.signal.aborted) setSuppliers(rows);
    }).catch((reason: Error) => {
      if (!controller.signal.aborted) setError(reason.message);
    });
    return () => controller.abort();
  }, [version]);
  const openSupplier = (id: string | null) => {
    setSelected(id);
    const url = id ? `${purchasesPath}/proveedores?proveedor=${id}` : `${purchasesPath}/proveedores`;
    window.history.pushState(null, "", url);
  };
  const visible = (suppliers ?? []).filter((item) => `${item.name} ${item.tax_id ?? ""}`.toLowerCase().includes(query.trim().toLowerCase()));
  return <main className="workspace grid gap-5">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <h2>Proveedores</h2>
      <div className="flex flex-wrap gap-2">
        <input className="field max-w-64" aria-label="Buscar proveedor" placeholder="Buscar por nombre o RIF" value={query} onChange={(event) => setQuery(event.target.value)} />
        {!editing && <Button onClick={() => setEditing("new")}><span aria-hidden="true">＋</span> Nuevo proveedor</Button>}
      </div>
    </div>
    {error && <p role="alert" className="notice-error">{error}</p>}
    {editing && <SupplierForm initial={editing === "new" ? undefined : editing} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); reload(); }} />}
    {!suppliers ? <KortexSpinner label="Cargando proveedores…" /> : visible.length ? <Card className="grid gap-3">
      <div className="overflow-x-auto"><table className="data-table">
        <thead><tr><th>Proveedor</th><th>RIF / Cédula</th><th>Contacto</th><th className="text-right">Crédito</th><th className="text-right">Por pagar</th><th className="text-right">Vencido</th><th>Estado</th></tr></thead>
        <tbody>{visible.map((item) => <tr key={item.id} className={!item.is_active ? "opacity-60" : undefined}>
          <td><button type="button" className="text-left font-semibold text-primary hover:underline" onClick={() => openSupplier(item.id)}>{item.name}</button></td>
          <td>{item.tax_id ?? "—"}</td><td>{[item.contact_name, item.phone].filter(Boolean).join(" · ") || "—"}</td>
          <td className="text-right">{item.credit_days ? `${item.credit_days} días` : "Contado"}</td>
          <td className="text-right font-semibold">{money(item.balance)}</td>
          <td className="text-right text-crimson">{item.overdue ? money(item.overdue) : "—"}</td>
          <td>{item.is_active ? "Activo" : "Inactivo"}</td>
        </tr>)}</tbody>
      </table></div>
    </Card> : <p className="empty">No hay proveedores registrados.</p>}
    {selected && <StatementCard key={`${selected}-${version}`} id={selected} onEdit={async (supplier) => {
      try { setEditing(await api<Supplier>(`/compras/proveedores/${supplier.id}`)); }
      catch (reason) { setError((reason as Error).message); }
    }} onClose={() => openSupplier(null)} />}
  </main>;
}

function SupplierForm({ initial, onClose, onSaved }: { initial?: Supplier; onClose: () => void; onSaved: () => void }) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true); setError("");
    try {
      await api(initial ? `/compras/proveedores/${initial.id}` : "/compras/proveedores", {
        method: initial ? "PUT" : "POST",
        body: JSON.stringify({ name: form.get("name"), tax_id: form.get("tax_id") || null, phone: form.get("phone") || null,
          email: form.get("email") || null, address: form.get("address") || null, contact_name: form.get("contact_name") || null,
          credit_days: Number(form.get("credit_days") ?? 0), notes: form.get("notes") || null, is_active: form.has("is_active") }),
      });
      onSaved();
    } catch (reason) { setError((reason as Error).message); } finally { setBusy(false); }
  }
  return <Card className="grid gap-4">
    <h2>{initial ? `Editar ${initial.name}` : "Nuevo proveedor"}</h2>
    <form className="grid gap-4" onSubmit={submit}>
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
        <label className="field-label">Nombre o razón social<input className="field" name="name" required maxLength={200} defaultValue={initial?.name ?? ""} /></label>
        <label className="field-label">RIF / Cédula<input className="field" name="tax_id" maxLength={30} defaultValue={initial?.tax_id ?? ""} /></label>
        <label className="field-label">Teléfono<input className="field" name="phone" maxLength={40} defaultValue={initial?.phone ?? ""} /></label>
        <label className="field-label">Correo<input className="field" type="email" name="email" maxLength={200} defaultValue={initial?.email ?? ""} /></label>
        <label className="field-label">Persona de contacto<input className="field" name="contact_name" maxLength={120} defaultValue={initial?.contact_name ?? ""} /></label>
        <label className="field-label">Días de crédito<input className="field" type="number" name="credit_days" min="0" max="365" defaultValue={initial?.credit_days ?? 0} /></label>
      </div>
      <label className="field-label">Dirección<input className="field" name="address" maxLength={300} defaultValue={initial?.address ?? ""} /></label>
      <label className="field-label">Notas<textarea className="field" name="notes" rows={2} maxLength={1000} defaultValue={initial?.notes ?? ""} /></label>
      <label className="flex items-center gap-2 text-sm"><input type="checkbox" className="size-5" name="is_active" defaultChecked={initial?.is_active ?? true} /> Proveedor activo</label>
      {error && <p role="alert" className="notice-error">{error}</p>}
      <div className="flex justify-end gap-2"><Button variant="outline" onClick={onClose}>Cancelar</Button><Button type="submit" disabled={busy}>Guardar proveedor</Button></div>
    </form>
  </Card>;
}

function StatementCard({ id, onEdit, onClose }: { id: string; onEdit: (supplier: Supplier) => void; onClose: () => void }) {
  const { tenant, can_view_margins } = useSession();
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [data, setData] = useState<Statement>();
  const [loadedRange, setLoadedRange] = useState<{ start: string; end: string }>({ start: "", end: "" });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    setLoading(true); setError("");
    if (!can_view_margins) {
      api<{ supplier: Supplier } & Supplier>(`/compras/proveedores/${id}`, { signal: controller.signal })
        .then((result) => { setData({ supplier: result, events: [], opening: 0, balance: 0, open_total: 0, unapplied: 0 }); setLoading(false); })
        .catch((reason: Error) => { if (!controller.signal.aborted) { setError(reason.message); setLoading(false); } });
      return () => controller.abort();
    }
    const query = `${start ? `&start=${start}` : ""}${end ? `&end=${end}` : ""}`;
    api<Statement>(`/compras/por-pagar/proveedores/${id}?${query}`, { signal: controller.signal })
      .then((result) => { setData(result); setLoadedRange({ start, end }); setLoading(false); })
      .catch((reason: Error) => { if (!controller.signal.aborted) { setError(reason.message); setLoading(false); } });
    return () => controller.abort();
  }, [id, start, end, can_view_margins]);
  if (!data) return <Card>{error ? <p role="alert" className="notice-error">{error}</p> : <KortexSpinner label="Cargando estado de cuenta…" />}</Card>;
  const company = tenant?.company_name ?? "";
  const rangeLabel = [loadedRange.start && `Desde ${localDate(loadedRange.start)}`, loadedRange.end && `Hasta ${localDate(loadedRange.end)}`].filter(Boolean).join(" · ") || "Todos los movimientos";
  const buildDoc = (events: Statement["events"], opening: number, part?: string, partIndex?: number, partTotal?: number): Printable => ({
    title: part ? `Estado de cuenta (${part.toLowerCase()})` : "Estado de cuenta de proveedor", number: data.supplier.name.slice(0, 40), company,
    filename: part && partIndex && partTotal ? `estado-proveedor-parte-${partIndex}-de-${partTotal}` : undefined,
    date: `${rangeLabel}${part ? ` · ${part}` : ""}`,
    blocks: [{ label: "Proveedor", lines: [data.supplier.name, data.supplier.tax_id ? `RIF: ${data.supplier.tax_id}` : "", data.supplier.phone ? `Tel.: ${data.supplier.phone}` : ""].filter(Boolean) },
      { label: "Resumen del período", lines: [`Saldo inicial: ${money(opening)}`, `Saldo final: ${money(events.length ? events[events.length - 1].balance : opening)}`, `Total por pagar: ${money(data.open_total)} · Anticipos a favor: ${money(data.unapplied)}`] }],
    columns: [{ label: "Fecha", width: 1.1 }, { label: "Documento", width: 1.1 }, { label: "Detalle", width: 2.4 }, { label: "Compra (Debe)", align: "right", width: 1.1 }, { label: "Pago (Haber)", align: "right", width: 1.1 }, { label: "Saldo", align: "right", width: 1.1 }],
    rows: events.map((event) => [localDate(event.date), event.document, event.detail, event.debit ? money(event.debit) : "—", event.credit ? money(event.credit) : "—", money(event.balance)]),
    totals: [{ label: "Saldo inicial", value: money(opening) }, { label: "Saldo final del estado", value: money(events.length ? events[events.length - 1].balance : opening), strong: true }],
  });
  async function exportChunks() {
    const total = data!.events.length;
    if (!total) { await excelDocument(buildDoc([], data!.opening), "/compras/exportar"); return; }
    const partTotal = Math.ceil(total / CHUNK);
    for (let offset = 0; offset < total; offset += CHUNK) {
      const slice = data!.events.slice(offset, offset + CHUNK);
      const opening = offset === 0 ? data!.opening : data!.events[offset - 1].balance;
      const partIndex = Math.floor(offset / CHUNK) + 1;
      const part = partTotal > 1 ? `Parte ${partIndex} de ${partTotal}` : undefined;
      await excelDocument(buildDoc(slice, opening, part, partIndex, partTotal), "/compras/exportar");
    }
  }
  return <Card className="grid gap-4">
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div><p className="text-xs font-semibold uppercase tracking-wide text-muted">{can_view_margins ? "Estado de cuenta" : "Ficha de proveedor"}</p><h2>{data.supplier.name}</h2>
        {can_view_margins ? <p className="text-sm text-muted">Por pagar {money(data.open_total)} · Anticipos a favor {money(data.unapplied)} · Saldo neto {money(data.open_total - data.unapplied)}</p>
          : <p className="text-sm text-muted">{[data.supplier.tax_id && `RIF: ${data.supplier.tax_id}`, data.supplier.phone && `Tel.: ${data.supplier.phone}`].filter(Boolean).join(" · ")}</p>}</div>
      <div className="flex flex-wrap gap-2">
        <Button variant="outline" onClick={() => onEdit(data.supplier)}>Editar proveedor</Button>
        {can_view_margins && <DocumentActions doc={() => buildDoc(data.events, data.opening)} filename={`estado-${data.supplier.name}`} excelPath="/compras/exportar" onExcel={exportChunks} disabled={loading || Boolean(error)} />}
        <Button variant="outline" onClick={onClose}>Cerrar</Button>
      </div>
    </div>
    {!can_view_margins && <p className="text-sm text-muted">El estado de cuenta y los saldos requieren permiso de costos y márgenes.</p>}
    {can_view_margins && <form className="flex flex-wrap items-end gap-3 rounded-xl bg-canvas p-3" onSubmit={(event) => event.preventDefault()}>
      <label className="field-label">Desde<input className="field" type="date" value={start} max={end || undefined} onChange={(event) => setStart(event.target.value)} /></label>
      <label className="field-label">Hasta<input className="field" type="date" value={end} min={start || undefined} onChange={(event) => setEnd(event.target.value)} /></label>
      {(start || end) && <Button variant="outline" onClick={() => { setStart(""); setEnd(""); }}>Limpiar rango</Button>}
      <span className="text-sm text-muted">Saldo inicial del rango: <strong>{money(data.opening)}</strong></span>
    </form>}
    {error && <p role="alert" className="notice-error">{error}</p>}
    {can_view_margins && (data.events.length ? <div className="overflow-x-auto"><table className="data-table">
      <thead><tr><th>Fecha</th><th>Documento</th><th>Detalle</th><th className="text-right">Compra</th><th className="text-right">Pago</th><th className="text-right">Saldo</th></tr></thead>
      <tbody>{data.events.map((event, index) => <tr key={`${event.document}-${index}`}>
        <td className="whitespace-nowrap">{localDate(event.date)}</td>
        <td>{event.purchase_id ? <Link className="font-semibold text-primary hover:underline" href={`${purchasesPath}/documentos?doc=${event.purchase_id}`}>{event.document}</Link> : event.document}</td>
        <td>{event.detail}</td><td className="text-right">{event.debit ? money(event.debit) : "—"}</td>
        <td className="text-right">{event.credit ? money(event.credit) : "—"}</td><td className="text-right font-semibold">{money(event.balance)}</td>
      </tr>)}</tbody>
    </table></div> : <p className="empty">No hay movimientos en este rango.</p>)}
  </Card>;
}
