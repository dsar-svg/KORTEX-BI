"use client";

import Link from "next/link";
import { useEffect, useState, type FormEvent } from "react";
import { useSession } from "@/components/layout/session";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { KortexSpinner } from "@/components/ui/kortex-spinner";
import { api } from "@/lib/api";
import { cn, localDate, money } from "@/lib/utils";
import { billingPaths, type Customer } from "./billing";

type Kind = "quote" | "order" | "dispatch" | "invoice";
type Card_ = Customer & {
  open_invoices: { id: string; number: string; doc_date: string; due_date: string; total: number; balance: number; days_overdue: number }[];
  documents: { id: string; kind: Kind; number: string; status: "draft" | "confirmed" | "cancelled"; doc_date: string; total: number; payment_method: string }[];
};
const kindLabel: Record<Kind, string> = { quote: "Cotización", order: "Pedido", dispatch: "Nota de salida", invoice: "Nota de entrega" };
const statusLabel = { draft: "Borrador", confirmed: "Confirmado", cancelled: "Anulado" };
const credit = (item: Customer) => item.credit_limit == null ? "Sin límite" : money(item.credit_limit);

export function Customers({ customers, onSaved }: { customers: Customer[]; onSaved: () => void }) {
  const dual = useSession().tenant?.has_dual_sales_channels;
  const [selected, setSelected] = useState<string | "new" | null>(null);
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState<"all" | "debt" | "overdue" | "inactive">("all");
  const words = query.trim().toLowerCase();
  const visible = customers.filter((item) => (!words || `${item.name} ${item.tax_id ?? ""} ${item.phone ?? ""}`.toLowerCase().includes(words))
    && (filter === "all" ? item.is_active !== false : filter === "debt" ? Number(item.balance) > 0
      : filter === "overdue" ? Number(item.overdue) > 0 : item.is_active === false));
  const owed = customers.reduce((sum, item) => sum + Number(item.balance ?? 0), 0);
  const late = customers.reduce((sum, item) => sum + Number(item.overdue ?? 0), 0);
  return <div className="grid gap-5 xl:grid-cols-[3fr_2fr]">
    <Card className="grid content-start gap-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div><h2>Clientes ({customers.length})</h2>
          <p className="text-sm text-muted">Por cobrar {money(owed)}{late > 0 && <> · <span className="font-semibold text-crimson">vencido {money(late)}</span></>}</p></div>
        <Button onClick={() => setSelected("new")}><span aria-hidden="true">＋</span> Nuevo cliente</Button>
      </div>
      <div className="flex flex-wrap gap-2">
        <input className="field max-w-72" aria-label="Buscar cliente" placeholder="Buscar por nombre, RIF o teléfono" value={query} onChange={(event) => setQuery(event.target.value)} />
        <select className="field w-auto" aria-label="Filtrar clientes" value={filter} onChange={(event) => setFilter(event.target.value as typeof filter)}>
          <option value="all">Activos</option><option value="debt">Con saldo</option><option value="overdue">Con deuda vencida</option><option value="inactive">Inactivos</option></select>
      </div>
      {visible.length ? <div className="overflow-x-auto"><table className="data-table">
        <thead><tr><th>Cliente</th><th>Teléfono</th>{dual && <th>Precios</th>}<th className="text-right">Crédito</th><th className="text-right">Saldo</th><th className="text-right">Vencido</th></tr></thead>
        <tbody>{visible.map((item) => <tr key={item.id} className={cn(selected === item.id && "bg-brand-soft")}>
          <td><button type="button" className="text-left font-semibold text-primary hover:underline" onClick={() => setSelected(item.id)}>{item.name}</button>
            {item.tax_id && <small className="block text-muted">{item.tax_id}</small>}</td>
          <td className="whitespace-nowrap">{item.phone ?? "—"}</td>{dual && <td>{item.price_list === "wholesale" ? "Al mayor" : "Al detal"}</td>}
          <td className="text-right whitespace-nowrap">{credit(item)}{item.credit_days ? <small className="block text-muted">{item.credit_days} días</small> : null}</td>
          <td className="text-right whitespace-nowrap">{Number(item.balance) > 0 ? money(item.balance) : "—"}</td>
          <td className={cn("text-right whitespace-nowrap", Number(item.overdue) > 0 && "font-semibold text-crimson")}>{Number(item.overdue) > 0 ? money(item.overdue) : "—"}</td>
        </tr>)}</tbody></table></div>
        : <p className="empty">{customers.length ? "Ningún cliente coincide." : "Registra tu primer cliente o impórtalos en Migración inicial."}</p>}
    </Card>
    {selected === "new" ? <CustomerForm onCancel={() => setSelected(null)} onSaved={(id) => { setSelected(id); onSaved(); }} />
      : selected ? <CustomerCard id={selected} version={customers} onClose={() => setSelected(null)} onSaved={onSaved} />
      : <Card className="grid content-start gap-2"><h2>Ficha del cliente</h2>
        <p className="text-sm text-muted">Elige un cliente para ver sus datos, su crédito, lo que debe y sus documentos.</p></Card>}
  </div>;
}

function CustomerCard({ id, version, onClose, onSaved }: { id: string; version: unknown; onClose: () => void; onSaved: () => void }) {
  const dual = useSession().tenant?.has_dual_sales_channels;
  const [data, setData] = useState<Card_>();
  const [editing, setEditing] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    setEditing(false);
    api<Card_>(`/facturacion/clientes/${id}`, { signal: controller.signal }).then(setData)
      .catch((reason: Error) => { if (!controller.signal.aborted) setError(reason.message); });
    return () => controller.abort();
  }, [id, version]);
  if (!data) return error ? <p role="alert" className="notice-error">{error}</p> : <KortexSpinner label="Cargando ficha…" />;
  if (editing) return <CustomerForm customer={data} onCancel={() => setEditing(false)} onSaved={() => { setEditing(false); onSaved(); }} />;
  const facts: [string, string | null | undefined][] = [["RIF / cédula", data.tax_id], ["Teléfono", data.phone], ["Correo", data.email], ["Contacto", data.contact_name],
    ["Dirección", data.address], ...(dual ? [["Precios", data.price_list === "wholesale" ? "Al mayor" : "Al detal"] as [string, string]] : [])];
  const available = data.available_credit == null ? null : Number(data.available_credit);
  return <Card className="grid content-start gap-4">
    <div className="flex flex-wrap items-start justify-between gap-2">
      <div><h2>{data.name}</h2>{data.is_active === false && <span className="text-xs font-semibold text-crimson">Inactivo</span>}</div>
      <div className="flex gap-2"><Button variant="outline" onClick={() => setEditing(true)}>Editar</Button><Button variant="ghost" onClick={onClose}>Cerrar</Button></div>
    </div>
    <dl className="grid gap-x-4 gap-y-2 text-sm sm:grid-cols-2">{facts.map(([label, value]) => <div key={label}>
      <dt className="text-xs text-muted">{label}</dt><dd className="font-medium">{value || "—"}</dd></div>)}</dl>
    <dl className="grid gap-3 sm:grid-cols-3">
      {([["Saldo por cobrar", money(data.balance), false], ["Vencido", money(data.overdue), Number(data.overdue) > 0],
        ["Crédito disponible", available == null ? "Sin límite" : money(available), available != null && available <= 0]] as const)
        .map(([label, value, alert]) => <div key={label} className="rounded-xl bg-canvas p-3"><dt className="text-xs text-muted">{label}</dt>
          <dd className={cn("mt-1 font-semibold tabular-nums", alert && "text-crimson")}>{value}</dd></div>)}
    </dl>
    <p className="text-sm text-muted">Límite {data.credit_limit == null ? "sin definir" : money(data.credit_limit)} · {data.credit_days ? `${data.credit_days} días de crédito` : "sin días de crédito"}</p>
    {data.notes && <p className="rounded-xl border border-line p-3 text-sm">{data.notes}</p>}
    <div className="grid gap-2"><div className="flex items-center justify-between gap-2"><h3 className="font-semibold">Notas por cobrar</h3>
      <Link className="text-sm font-semibold text-primary hover:underline" href="/cobranzas/estado">Estado de cuenta</Link></div>
      {data.open_invoices.length ? <div className="overflow-x-auto"><table className="data-table">
        <thead><tr><th>Nota</th><th>Vence</th><th className="text-right">Saldo</th></tr></thead>
        <tbody>{data.open_invoices.map((row) => <tr key={row.id}>
          <td><Link className="font-semibold text-primary hover:underline whitespace-nowrap" href={`${billingPaths.invoice}?doc=${row.id}`}>{row.number}</Link></td>
          <td className={cn("whitespace-nowrap", row.days_overdue > 0 && "font-semibold text-crimson")}>{localDate(row.due_date)}{row.days_overdue > 0 && <small className="block">{row.days_overdue} días de atraso</small>}</td>
          <td className="text-right">{money(row.balance)}</td></tr>)}</tbody></table></div> : <p className="text-sm text-muted">No debe nada.</p>}
    </div>
    <div className="grid gap-2"><h3 className="font-semibold">Documentos</h3>
      {data.documents.length ? <div className="max-h-80 overflow-auto"><table className="data-table">
        <thead><tr><th>Documento</th><th>Fecha</th><th>Estado</th><th className="text-right">Total</th></tr></thead>
        <tbody>{data.documents.map((row) => <tr key={row.id}>
          <td><Link className="font-semibold text-primary hover:underline whitespace-nowrap" href={`${billingPaths[row.kind]}?doc=${row.id}`}>{row.number}</Link>
            <small className="block text-muted">{kindLabel[row.kind]}</small></td>
          <td className="whitespace-nowrap">{localDate(row.doc_date)}</td><td>{statusLabel[row.status]}</td><td className="text-right">{money(row.total)}</td></tr>)}</tbody></table></div>
        : <p className="text-sm text-muted">Todavía no tiene documentos.</p>}
    </div>
  </Card>;
}

function CustomerForm({ customer, onCancel, onSaved }: { customer?: Customer; onCancel: () => void; onSaved: (id: string) => void }) {
  const dual = useSession().tenant?.has_dual_sales_channels;
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const text = (name: string) => String(form.get(name) ?? "").trim() || null;
    setBusy(true); setError("");
    try {
      const result = await api<{ id: string }>(customer ? `/facturacion/clientes/${customer.id}` : "/facturacion/clientes", {
        method: customer ? "PUT" : "POST", body: JSON.stringify({
          name: text("name"), tax_id: text("tax_id"), phone: text("phone"), email: text("email"), address: text("address"),
          contact_name: text("contact_name"), price_list: form.get("price_list") ?? "retail", notes: text("notes"), is_active: form.has("is_active"),
          credit_limit: text("credit_limit") == null ? null : Number(form.get("credit_limit")), credit_days: Number(form.get("credit_days") || 0) }) });
      onSaved(result.id);
    } catch (reason) { setError((reason as Error).message); } finally { setBusy(false); }
  }
  return <Card className="grid content-start gap-3"><h2>{customer ? `Editar ${customer.name}` : "Nuevo cliente"}</h2>
    <form className="grid gap-3" onSubmit={submit}>
      <label className="field-label">Nombre o razón social<input className="field" name="name" required maxLength={200} defaultValue={customer?.name} /></label>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="field-label">RIF o cédula<input className="field" name="tax_id" maxLength={30} defaultValue={customer?.tax_id ?? ""} placeholder="J-12345678-9" /></label>
        <label className="field-label">Teléfono<input className="field" name="phone" maxLength={40} defaultValue={customer?.phone ?? ""} /></label>
        <label className="field-label">Correo<input className="field" type="email" name="email" maxLength={200} defaultValue={customer?.email ?? ""} /></label>
        <label className="field-label">Persona de contacto<input className="field" name="contact_name" maxLength={120} defaultValue={customer?.contact_name ?? ""} /></label>
      </div>
      <label className="field-label">Dirección<input className="field" name="address" maxLength={300} defaultValue={customer?.address ?? ""} /></label>
      <fieldset className="grid gap-3 rounded-xl border border-line p-3"><legend className="px-2 font-semibold">Condiciones</legend>
        <div className="grid gap-3 sm:grid-cols-3">
          {dual && <label className="field-label">Precios<select className="field" name="price_list" defaultValue={customer?.price_list ?? "retail"}>
            <option value="retail">Al detal</option><option value="wholesale">Al mayor</option></select></label>}
          <label className="field-label">Límite de crédito USD<input className="field" type="number" name="credit_limit" min="0" step="0.01" placeholder="Sin límite"
            defaultValue={customer?.credit_limit ?? ""} /></label>
          <label className="field-label">Días de crédito<input className="field" type="number" name="credit_days" min="0" max="365" step="1" defaultValue={customer?.credit_days ?? 0} /></label>
        </div>
        <p className="text-xs text-muted">Las notas a crédito vencen a los días indicados y no se confirman si el saldo pasa del límite. Límite vacío: sin tope.</p>
      </fieldset>
      <label className="field-label">Notas internas<textarea className="field" name="notes" rows={2} maxLength={1000} defaultValue={customer?.notes ?? ""} /></label>
      <label className="flex items-center gap-2 text-sm"><input type="checkbox" className="size-5" name="is_active" defaultChecked={customer?.is_active ?? true} /> Cliente activo</label>
      {error && <p role="alert" className="notice-error">{error}</p>}
      <div className="flex justify-end gap-2"><Button variant="outline" onClick={onCancel}>Cancelar</Button>
        <Button type="submit" disabled={busy}>{busy ? "Guardando…" : "Guardar cliente"}</Button></div>
    </form>
  </Card>;
}
