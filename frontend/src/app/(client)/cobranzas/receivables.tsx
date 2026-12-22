"use client";

import { Fragment, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Metric } from "@/components/kpi-cards/metric";
import { BankField, useTillAccounts } from "@/components/bank-field";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { DocumentActions } from "@/components/ui/document-actions";
import { useSession } from "@/components/layout/session";
import { KortexSpinner } from "@/components/ui/kortex-spinner";
import { api, receivablesPath } from "@/lib/api";
import { businessDate, cn, localDate, money, number } from "@/lib/utils";
import { DepositDetail, DepositForm, DepositList } from "./deposits";

type View = "resumen" | "notas" | "cobros" | "estado";
type Open = { id: string; number: string; customer_id: string; customer: string; doc_date: string; due_date: string; total: number; paid: number; balance: number; days_overdue: number; bucket: string };
type Aging = Record<string, number | string> & { customer_id: string; customer: string; balance: number; invoices: number };
type Summary = { buckets: string[]; customers: Aging[]; totals: Record<string, number>; invoices: Open[]; month_collected: { amount_usd: number; count: number } };
type Receipt = { id: string; number: string; customer: string; paid_date: string; currency: "USD" | "VES"; amount: number; exchange_rate: number; amount_usd: number; method: string; reference: string | null; bank: string | null; is_cancelled: boolean; editable: boolean; applied: string;
  customer_id: string; unapplied: number };
type Detail = Omit<Receipt, "applied"> & { customer_id: string; notes: string | null; created_at: string; updated_at: string | null; edit_deadline: string;
  allocations: { document_id: string; number: string; amount_usd: number }[]; unapplied: number; attachment: string | null };
type Statement = { customer: { id: string; name: string; tax_id: string | null }; balance: number; credit: number;
  events: { date: string; document: string; kind: "invoice" | "payment"; detail: string; debit: number; credit: number; balance: number }[] };
type Customer = { id: string; name: string };
type Read = { amount?: number; currency?: "USD" | "VES"; paid_date?: string; reference?: string; method?: string; bank?: string; payer?: string };

export const methods = ["Efectivo USD", "Zelle", "Pago móvil", "Transferencia Bs", "Punto de venta", "Efectivo Bs", "Otro"];
// Métodos donde el dinero entra a una cuenta: hay que decir a qué banco.
export const bankMethods = new Set(["Pago móvil", "Transferencia Bs", "Punto de venta", "Zelle"]);
export const banksVe = ["Banesco", "Mercantil", "Banco de Venezuela", "BBVA Provincial", "BNC", "Bancamiga", "Banco del Tesoro", "Bicentenario",
  "Banco Exterior", "Venezolano de Crédito", "Banplus", "Bancaribe", "Sofitasa", "100% Banco", "Banco Plaza", "Banco Activo", "Banco Caroní",
  "Banco Fondo Común", "Mi Banco", "Bancrecer", "DelSur"];
export const banksUs = ["Bank of America", "Chase", "Wells Fargo", "Citibank", "Truist", "Capital One"];
const methodText = (item: { method: string; bank: string | null; reference: string | null }) =>
  [item.method, item.bank, item.reference && `Ref. ${item.reference}`].filter(Boolean).join(" · ");
const fileTypes = "image/jpeg,image/png,image/webp,application/pdf";
const round = (value: number) => Math.round(value * 100) / 100;
const dateTime = (value: string) => new Date(value).toLocaleString("es-VE", { dateStyle: "medium", timeStyle: "short" });

export function ReceivablesPage({ view }: { view: View }) {
  const router = useRouter();
  const session = useSession();
  const deposits = session.tenant?.permits_financing && view === "cobros" && session.role !== "sales_rep" &&
    (session.modules.includes("facturacion") || session.modules.includes("finanzas"));
  const [deposit, setDeposit] = useState<string | null>(null);
  const [depositVersion, setDepositVersion] = useState(0);
  const [customers, setCustomers] = useState<Customer[]>();
  const [data, setData] = useState<Summary>();
  const [receipts, setReceipts] = useState<Receipt[]>();
  const [form, setForm] = useState<{ customer?: string; invoice?: Open; edit?: Detail } | null>(null);
  const [detail, setDetailState] = useState<string | null>(null);
  // El recibo abierto vive en la URL (?recibo=): se puede compartir y «Atrás» lo cierra.
  const setDetail = (value: string | null) => {
    setDetailState(value);
    const url = value ? `${window.location.pathname}?recibo=${value}` : window.location.pathname;
    if (view === "cobros" && url !== window.location.pathname + window.location.search) window.history.pushState(null, "", url);
  };
  useEffect(() => {
    const sync = () => {
      setDeposit(null);
      setDetailState(new URLSearchParams(window.location.search).get("recibo"));
    };
    window.addEventListener("popstate", sync);
    return () => window.removeEventListener("popstate", sync);
  }, []);
  const [version, setVersion] = useState(0);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState("");
  const reload = () => setVersion((value) => value + 1);
  useEffect(() => {
    const controller = new AbortController();
    const signal = controller.signal;
    Promise.all([api<Customer[]>("/facturacion/clientes", { signal }), api<Summary>("/cxc/resumen", { signal }), api<Receipt[]>("/cxc/cobros", { signal })])
      .then(([people, summary, items]) => { setCustomers(people); setData(summary); setReceipts(items); })
      .catch((reason: Error) => { if (!signal.aborted) setError(reason.message); });
    return () => controller.abort();
  }, [version]);
  const fromLink = useRef(false);
  useEffect(() => {
    if (view !== "cobros" || !data || fromLink.current) return;
    fromLink.current = true;
    const params = new URLSearchParams(window.location.search);
    const invoice = data.invoices.find((row) => row.id === params.get("nota"));
    if (invoice) setForm({ customer: invoice.customer_id, invoice });
    else if (params.get("recibo")) setDetailState(params.get("recibo"));
  }, [view, data]);
  async function cancel(id: string, number: string) {
    if (!confirm(`¿Anular el cobro ${number}? Las notas que pagaba vuelven a quedar pendientes. Esto no se puede deshacer.`)) return;
    try { await api(`/cxc/cobros/${id}/anular`, { method: "POST" }); setSaved(`Cobro ${number} anulado.`); reload(); }
    catch (reason) { setError((reason as Error).message); }
  }
  const statementOf = (customer: string) => router.push(`${receivablesPath}/estado?cliente=${customer}`);
  if (!customers || !data || !receipts) return <main className="workspace">{error ? <p role="alert" className="notice-error">{error}</p> : <KortexSpinner label="Cargando cuentas por cobrar…" />}</main>;
  return <main className="workspace grid gap-5">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <h2>{{ resumen: "Resumen", notas: "Notas por cobrar", cobros: "Cobros", estado: "Estado de cuenta" }[view]}</h2>
      {view === "cobros" && !form && deposit !== "new" && <div className="flex flex-wrap gap-2">
        <Button onClick={() => { setForm({}); setSaved(""); setDetail(null); setDeposit(null); }}><span aria-hidden="true">＋</span> Registrar cobro</Button>
        {deposits && <Button variant="outline" onClick={() => { setDeposit("new"); setDetail(null); setSaved(""); }}>
          <span aria-hidden="true">＋</span> Depósito de financiadora</Button>}
      </div>}
    </div>
    {error && <p role="alert" className="notice-error">{error}</p>}
    {saved && <p role="status" className="notice-ok">{saved}</p>}
    {view === "cobros" && form && <PaymentForm key={`${form.customer}-${form.invoice?.id}-${form.edit?.id}`} customers={customers} open={data.invoices} {...form}
      onClose={() => setForm(null)} onSaved={(message, id) => { setSaved(message); setForm(null); if (view === "cobros") setDetail(id); reload(); }} />}
    {view === "resumen" && <Overview data={data} receipts={receipts} onCustomer={statementOf} />}
    {view === "notas" && <OpenInvoices data={data} receipts={receipts} onCustomer={statementOf} onError={setError}
      onApplied={(message) => { setSaved(message); setError(""); reload(); }}
      onNew={(invoice) => router.push(`${receivablesPath}/cobros?nota=${invoice.id}`)} />}
    {view === "cobros" && <>
      {deposits && deposit === "new" && <DepositForm onClose={() => setDeposit(null)} onSaved={id => {
        setDeposit(id); setDepositVersion(v => v + 1); setSaved("Depósito registrado."); window.scrollTo({ top: 0 });
      }} />}
      {deposits && deposit && deposit !== "new" && <DepositDetail key={deposit} id={deposit} onClose={() => setDeposit(null)}
        onCancelled={() => { setDeposit(null); setDepositVersion(v => v + 1); setSaved("Depósito anulado. Sus cuotas vuelven a estar por cobrar."); }} />}
      {detail && !form && <PaymentDetail id={detail} version={version} onClose={() => setDetail(null)} onCancel={cancel}
        onEdit={(edit) => { setForm({ customer: edit.customer_id, edit }); setSaved(""); }} />}
      <Receipts receipts={receipts} selected={detail} onOpen={(id) => { setDeposit(null); setDetail(id); setForm(null); setSaved(""); window.scrollTo({ top: 0, behavior: "smooth" }); }} />
      {deposits && <DepositList key={depositVersion} onOpen={id => {
        setDeposit(id); setDetail(null); setForm(null); setSaved(""); window.scrollTo({ top: 0, behavior: "smooth" });
      }} />}
    </>}
    {view === "estado" && <StatementView customers={customers} version={version} />}
  </main>;
}

function Overview({ data, receipts, onCustomer }: { data: Summary; receipts: Receipt[]; onCustomer: (id: string) => void }) {
  const overdue = data.totals.balance - (data.totals[data.buckets[0]] ?? 0);
  return <>
    <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
      <Metric label="Por cobrar" value={money(data.totals.balance)} detail={`${data.invoices.length} ${data.invoices.length === 1 ? "nota" : "notas"} de ${data.customers.length} ${data.customers.length === 1 ? "cliente" : "clientes"}`} icon="wallet-money" />
      <Metric label="Vencido" value={money(overdue)} detail={data.totals.balance ? `${number(100 * overdue / data.totals.balance, 1)}% del total` : "Nada pendiente"} icon="alarm" tone={overdue > 0 ? "red" : "teal"} />
      <Metric label="Por vencer" value={money(data.totals[data.buckets[0]] ?? 0)} detail="Aún dentro del plazo" icon="clock-circle" tone="teal" />
      <Metric label="Cobrado este mes" value={money(data.month_collected.amount_usd)} detail={`${data.month_collected.count} ${data.month_collected.count === 1 ? "cobro" : "cobros"}`} icon="check-circle" tone="amber" />
    </div>
    <Card className="grid gap-3"><h2>Antigüedad por cliente</h2>
      <p className="text-sm text-muted">Pulsa un cliente para ver su estado de cuenta.</p>
      {data.customers.length ? <div className="overflow-x-auto"><table className="data-table">
        <thead><tr><th>Cliente</th><th className="text-right">Notas</th>{data.buckets.map((name) => <th key={name} className="text-right">{name}</th>)}<th className="text-right">Total</th></tr></thead>
        <tbody>{data.customers.map((row) => <tr key={row.customer_id}>
          <td><button type="button" className="text-left font-semibold text-primary hover:underline" onClick={() => onCustomer(row.customer_id)}>{row.customer}</button></td>
          <td className="text-right">{row.invoices}</td>
          {data.buckets.map((name, index) => <td key={name} className={cn("text-right", index > 0 && Number(row[name]) > 0 && "text-crimson")}>{Number(row[name]) ? money(row[name]) : "—"}</td>)}
          <td className="text-right font-semibold">{money(row.balance)}</td></tr>)}</tbody>
        <tfoot><tr className="font-semibold"><td>Total</td><td className="text-right">{data.invoices.length}</td>{data.buckets.map((name) => <td key={name} className="text-right">{money(data.totals[name])}</td>)}<td className="text-right">{money(data.totals.balance)}</td></tr></tfoot>
      </table></div> : <p className="empty">Ningún cliente debe. Las notas de entrega a crédito aparecen aquí al confirmarlas.</p>}
    </Card>
  </>;
}

function OpenInvoices({ data, receipts, onCustomer, onNew, onApplied, onError }: {
  data: Summary; receipts: Receipt[]; onCustomer: (id: string) => void; onNew: (invoice: Open) => void; onApplied: (message: string) => void; onError: (message: string) => void;
}) {
  const [query, setQuery] = useState("");
  const [applying, setApplying] = useState<string | null>(null);
  const [overdueOnly, setOverdueOnly] = useState(false);
  const rows = data.invoices.filter((row) => (!overdueOnly || row.days_overdue > 0) && `${row.number} ${row.customer}`.toLowerCase().includes(query.trim().toLowerCase()));
  return <Card className="grid gap-3">
    <div className="flex flex-wrap items-center justify-between gap-3"><p className="text-sm text-muted">{rows.length} {rows.length === 1 ? "nota" : "notas"} · saldo {money(rows.reduce((sum, row) => sum + row.balance, 0))}</p>
      <div className="flex flex-wrap items-center gap-3">
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" className="size-5" checked={overdueOnly} onChange={(event) => setOverdueOnly(event.target.checked)} /> Solo vencidas</label>
        <input className="field max-w-64" aria-label="Buscar nota o cliente" placeholder="Buscar nota o cliente" value={query} onChange={(event) => setQuery(event.target.value)} />
      </div></div>
    {rows.length ? <div className="overflow-x-auto"><table className="data-table">
      <thead><tr><th>Nota</th><th>Cliente</th><th className="max-md:hidden">Fecha</th><th className="max-sm:hidden">Vence</th><th className="text-right max-sm:hidden">Días vencida</th><th className="text-right max-md:hidden">Total</th><th className="text-right max-md:hidden">Abonado</th><th className="text-right">Saldo</th><th><span className="sr-only">Aplicar cobro</span></th></tr></thead>
      <tbody>{rows.map((row) => <Fragment key={row.id}><tr className={cn(applying === row.id && "bg-brand-soft")}>
        <td className="whitespace-nowrap"><Link className="font-semibold text-primary hover:underline" href={`/facturacion/entregas?doc=${row.id}`}>{row.number}</Link></td>
        <td><button type="button" className="text-left hover:underline" onClick={() => onCustomer(row.customer_id)}>{row.customer}</button></td>
        <td className="whitespace-nowrap max-md:hidden">{localDate(row.doc_date)}</td><td className="whitespace-nowrap max-sm:hidden">{localDate(row.due_date)}</td>
        <td className={cn("text-right max-sm:hidden", row.days_overdue > 0 && "font-semibold text-crimson")}>{row.days_overdue || "—"}</td>
        <td className="text-right max-md:hidden">{money(row.total)}</td><td className="text-right max-md:hidden">{row.paid ? money(row.paid) : "—"}</td><td className="text-right font-semibold whitespace-nowrap">{money(row.balance)}</td>
        <td><Button variant={applying === row.id ? "default" : "outline"} aria-expanded={applying === row.id}
          onClick={() => setApplying(applying === row.id ? null : row.id)} aria-label={`Aplicar cobro a ${row.number}`} className="whitespace-nowrap max-sm:px-2.5">Aplicar<span className="max-sm:hidden"> cobro</span></Button></td></tr>
        {applying === row.id && <tr><td colSpan={9} className="bg-canvas"><ApplyPanel invoice={row} receipts={receipts} onNew={() => onNew(row)} onError={onError}
          onApplied={(message) => { setApplying(null); onApplied(message); }} /></td></tr>}</Fragment>)}</tbody>
    </table></div> : <p className="empty">{data.invoices.length ? "Ninguna nota coincide." : "No hay notas pendientes."}</p>}
  </Card>;
}

function ApplyPanel({ invoice, receipts, onNew, onApplied, onError }: {
  invoice: Open; receipts: Receipt[]; onNew: () => void; onApplied: (message: string) => void; onError: (message: string) => void;
}) {
  const available = receipts.filter((item) => item.customer_id === invoice.customer_id && item.unapplied > 0.004);
  const [source, setSource] = useState<"existing" | "new">(available.length ? "existing" : "new");
  const [amounts, setAmounts] = useState<Record<string, string>>(() =>
    Object.fromEntries(available.map((item) => [item.id, String(round(Math.min(item.unapplied, invoice.balance)))])));
  const [busy, setBusy] = useState(false);
  async function apply(item: Receipt) {
    const value = round(Number(amounts[item.id]));
    if (!(value > 0) || value > round(Math.min(item.unapplied, invoice.balance))) { onError(`El monto debe estar entre 0,01 y ${money(Math.min(item.unapplied, invoice.balance))}.`); return; }
    setBusy(true);
    try {
      await api(`/cxc/cobros/${item.id}/aplicar`, { method: "POST", body: JSON.stringify({ document_id: invoice.id, amount_usd: value }) });
      onApplied(`Se aplicaron ${money(value)} del cobro ${item.number} a ${invoice.number}.`);
    } catch (reason) { onError((reason as Error).message); } finally { setBusy(false); }
  }
  return <div className="grid gap-3 p-2">
    <fieldset className="flex flex-wrap items-center gap-4 text-sm"><legend className="mb-2 font-semibold">¿Cómo aplicas el cobro a {invoice.number} (saldo {money(invoice.balance)})?</legend>
      <label className="flex items-center gap-2"><input type="radio" name={`source-${invoice.id}`} className="size-4" checked={source === "existing"} disabled={!available.length} onChange={() => setSource("existing")} />
        Cobro ya registrado {available.length ? `(${available.length} con saldo)` : "(ninguno con saldo)"}</label>
      <label className="flex items-center gap-2"><input type="radio" name={`source-${invoice.id}`} className="size-4" checked={source === "new"} onChange={() => setSource("new")} /> Registrar cobro nuevo</label>
    </fieldset>
    {source === "new" ? <div className="flex flex-wrap items-center gap-3"><p className="text-sm text-muted">Se abre el formulario en Cobros con esta nota ya marcada.</p>
      <Button onClick={onNew}>Registrar cobro nuevo</Button></div>
      : available.length ? <div className="overflow-x-auto"><table className="data-table">
        <thead><tr><th>Recibo</th><th>Fecha</th><th>Método</th><th className="text-right">Sin aplicar</th><th className="text-right">Aplicar USD</th><th><span className="sr-only">Aplicar</span></th></tr></thead>
        <tbody>{available.map((item) => <tr key={item.id}>
          <td className="whitespace-nowrap font-semibold">{item.number}</td><td className="whitespace-nowrap">{localDate(item.paid_date)}</td><td>{methodText(item)}</td>
          <td className="text-right">{money(item.unapplied)}</td>
          <td className="text-right"><input className="field w-28 text-right" type="number" min="0.01" step="0.01" max={Math.min(item.unapplied, invoice.balance)}
            aria-label={`Monto de ${item.number} para ${invoice.number}`} value={amounts[item.id] ?? ""} onChange={(event) => setAmounts({ ...amounts, [item.id]: event.target.value })} /></td>
          <td><Button disabled={busy} onClick={() => apply(item)}>Aplicar</Button></td></tr>)}</tbody>
      </table></div>
      : <p className="text-sm text-muted">{invoice.customer} no tiene cobros con saldo sin aplicar. Registra un cobro nuevo.</p>}
  </div>;
}

function Receipts({ receipts, selected, onOpen }: { receipts: Receipt[]; selected: string | null; onOpen: (id: string) => void }) {
  const [query, setQuery] = useState("");
  const rows = receipts.filter((item) => `${item.number} ${item.customer} ${item.method} ${item.reference ?? ""} ${item.applied}`.toLowerCase().includes(query.trim().toLowerCase()));
  return <Card className="grid gap-3">
    <div className="flex flex-wrap items-center justify-between gap-3"><p className="text-sm text-muted">Pulsa un recibo para ver el detalle, el comprobante o editarlo.</p>
      <input className="field max-w-64" aria-label="Buscar cobro" placeholder="Buscar recibo, cliente o referencia" value={query} onChange={(event) => setQuery(event.target.value)} /></div>
    {rows.length ? <div className="overflow-x-auto"><table className="data-table">
      <thead><tr><th>Recibo</th><th>Fecha</th><th>Cliente</th><th className="text-right">Monto</th><th className="text-right">USD</th><th>Método</th><th>Aplicado a</th></tr></thead>
      <tbody>{rows.map((item) => <tr key={item.id} className={cn(item.is_cancelled && "text-muted", selected === item.id && "bg-brand-soft")}>
        <td className="whitespace-nowrap"><button type="button" className={cn("font-semibold text-primary hover:underline", item.is_cancelled && "line-through")} onClick={() => onOpen(item.id)}>{item.number}</button></td>
        <td className="whitespace-nowrap">{localDate(item.paid_date)}</td><td>{item.customer}</td>
        <td className="text-right whitespace-nowrap">{item.currency === "USD" ? money(item.amount) : `Bs ${number(item.amount, 2)}`}</td>
        <td className="text-right">{money(item.amount_usd)}</td><td>{methodText(item)}</td><td className="text-sm">{item.applied}</td></tr>)}</tbody>
    </table></div> : <p className="empty">{receipts.length ? "Ningún cobro coincide." : "Todavía no hay cobros."}</p>}
  </Card>;
}

function PaymentDetail({ id, version, onClose, onCancel, onEdit }: {
  id: string; version: number; onClose: () => void; onCancel: (id: string, number: string) => void; onEdit: (detail: Detail) => void;
}) {
  const { tenant } = useSession();
  const [item, setItem] = useState<Detail>();
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    setItem(undefined);
    api<Detail>(`/cxc/cobros/${id}`, { signal: controller.signal }).then(setItem).catch((reason: Error) => { if (!controller.signal.aborted) setError(reason.message); });
    return () => controller.abort();
  }, [id, version]);
  if (!item) return error ? <p role="alert" className="notice-error">{error}</p> : <KortexSpinner label="Cargando cobro…" />;
  const auto = item.method === "Contado";
  return <Card className="grid gap-4">
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div><p className="text-xs font-semibold uppercase tracking-wide text-muted">Recibo de cobro{item.is_cancelled ? " · anulado" : ""}</p>
        <h2 className={cn(item.is_cancelled && "line-through")}>{item.number} · {money(item.amount_usd)}</h2>
        <p className="text-sm text-muted">{item.customer} · registrado {dateTime(item.created_at)}{item.updated_at ? ` · editado ${dateTime(item.updated_at)}` : ""}</p></div>
      <div className="flex flex-wrap gap-2">
        <DocumentActions filename={item.number} doc={() => ({
          title: "Recibo de cobro", number: item.number, company: tenant?.company_name ?? "", badge: item.is_cancelled ? "Anulado" : undefined,
          date: `Fecha del pago: ${localDate(item.paid_date)}`,
          blocks: [{ label: "Cliente", lines: [item.customer] },
            { label: "Pago", lines: [methodText(item), item.currency === "USD" ? `Recibido: ${money(item.amount)}` : `Recibido: Bs ${number(item.amount, 2)} a ${number(item.exchange_rate, 4)} Bs/USD`] }],
          columns: [{ label: "Nota", width: 2 }, { label: "Abonado USD", align: "right" }],
          rows: item.allocations.map((row) => [row.number, money(row.amount_usd)]),
          totals: [{ label: "Total del cobro", value: money(item.amount_usd), strong: true },
            ...(item.unapplied > 0.004 ? [{ label: "A favor del cliente", value: money(item.unapplied) }] : [])],
          notes: item.notes ?? undefined })} />
        {item.editable && <Button variant="outline" onClick={() => onEdit(item)}>Editar</Button>}
        {!item.is_cancelled && <Button variant="ghost" onClick={() => onCancel(item.id, item.number)}>Anular</Button>}
        <Button variant="outline" onClick={onClose}>Cerrar</Button>
      </div>
    </div>
    <dl className="grid gap-3 text-sm sm:grid-cols-2 xl:grid-cols-4">
      <div className="rounded-xl bg-canvas p-3"><dt className="text-xs text-muted">Fecha del pago</dt><dd className="font-semibold">{localDate(item.paid_date)}</dd></div>
      <div className="rounded-xl bg-canvas p-3"><dt className="text-xs text-muted">Monto recibido</dt><dd className="font-semibold">{item.currency === "USD" ? money(item.amount) : `Bs ${number(item.amount, 2)}`}</dd>
        {item.currency === "VES" && <dd className="text-muted">a {number(item.exchange_rate, 4)} Bs/USD</dd>}</div>
      <div className="rounded-xl bg-canvas p-3"><dt className="text-xs text-muted">Método</dt><dd className="font-semibold">{item.method}</dd>{item.bank && <dd>{item.bank}</dd>}{item.reference && <dd>Ref. {item.reference}</dd>}</div>
      <div className="rounded-xl bg-canvas p-3"><dt className="text-xs text-muted">Comprobante</dt>
        <dd>{item.attachment ? <a className="font-semibold text-primary hover:underline" href={`/api/cxc/cobros/${item.id}/comprobante`} target="_blank" rel="noopener">Ver {item.attachment}</a> : "Sin comprobante"}</dd></div>
    </dl>
    <div><h3 className="mb-2 font-semibold">Aplicado a</h3>
      {item.allocations.length ? <ul className="grid gap-1 text-sm">{item.allocations.map((row) => <li key={row.document_id} className="flex justify-between gap-4 border-b border-line py-1">
        <Link className="text-primary hover:underline" href={`/facturacion/entregas?doc=${row.document_id}`}>{row.number}</Link><span className="tabular-nums">{money(row.amount_usd)}</span></li>)}</ul>
        : <p className="text-sm text-muted">{item.is_cancelled ? "Nada: el cobro está anulado." : "Ninguna nota."}</p>}
      {item.unapplied > 0.004 && <p className="mt-2 text-sm">A favor del cliente: <strong>{money(item.unapplied)}</strong></p>}
    </div>
    {item.notes && <p className="text-sm"><strong>Notas:</strong> {item.notes}</p>}
    {!item.is_cancelled && !item.editable && <p className="text-xs text-muted">{auto ? "Este cobro se generó al confirmar una nota de contado: se anula junto con la nota."
      : `Se podía editar hasta el ${dateTime(item.edit_deadline)}; para corregirlo, anúlalo y registra uno nuevo.`}</p>}
    {item.editable && <p className="text-xs text-muted">Puedes editarlo hasta el {dateTime(item.edit_deadline)}</p>}
  </Card>;
}

function PaymentForm({ customers, open, customer, invoice, edit, onSaved, onClose }: {
  customers: Customer[]; open: Open[]; customer?: string; invoice?: Open; edit?: Detail; onSaved: (message: string, id: string) => void; onClose: () => void;
}) {
  const [customerId, setCustomerId] = useState(edit?.customer_id ?? customer ?? "");
  const accounts = useTillAccounts();
  const [paidDate, setPaidDate] = useState(edit?.paid_date ?? businessDate());
  const [currency, setCurrency] = useState<"USD" | "VES">(edit?.currency ?? "USD");
  const [amount, setAmount] = useState(edit ? String(edit.amount) : invoice ? String(invoice.balance) : "");
  const [rate, setRate] = useState(edit ? String(edit.exchange_rate) : "");
  const [method, setMethod] = useState(edit?.method ?? methods[0]);
  const [reference, setReference] = useState(edit?.reference ?? "");
  const [bank, setBank] = useState(edit?.bank ?? "");
  const [notes, setNotes] = useState(edit?.notes ?? "");
  const [mode, setMode] = useState<"auto" | "manual">(invoice || edit?.allocations.length ? "manual" : "auto");
  const [picks, setPicks] = useState<Record<string, string>>(() => invoice ? { [invoice.id]: String(invoice.balance) }
    : Object.fromEntries((edit?.allocations ?? []).map((row) => [row.document_id, String(row.amount_usd)])));
  const [file, setFile] = useState<File | null>(null);
  const [reading, setReading] = useState<{ busy?: boolean; error?: boolean; text: string }>();
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (edit) return;
    const controller = new AbortController();
    api<{ bcv: number | null }>(`/facturacion/tasa?day=${paidDate}`, { signal: controller.signal })
      .then((result) => { if (result.bcv) setRate(String(result.bcv)); }).catch(() => undefined);
    return () => controller.abort();
  }, [paidDate, edit]);
  // Notas del cliente con saldo; al editar, lo que este cobro ya abonaba vuelve a estar disponible.
  const choices = useMemo(() => {
    const rows = open.filter((row) => row.customer_id === customerId).map((row) => ({ id: row.id, number: row.number, due_date: row.due_date, balance: row.balance }));
    if (edit && edit.customer_id === customerId) for (const row of edit.allocations) {
      const found = rows.find((item) => item.id === row.document_id);
      if (found) found.balance = round(found.balance + row.amount_usd);
      else rows.push({ id: row.document_id, number: row.number, due_date: "", balance: row.amount_usd });
    }
    return rows;
  }, [open, customerId, edit]);
  const usd = round(currency === "USD" ? Number(amount) || 0 : (Number(amount) || 0) / (Number(rate) || 1));
  const applied = round(choices.reduce((sum, row) => sum + (row.id in picks ? Number(picks[row.id]) || 0 : 0), 0));
  async function readVoucher(selected: File) {
    setFile(selected);
    setReading({ busy: true, text: "Leyendo el comprobante…" });
    try {
      const result = await api<Read>("/cxc/comprobantes/leer", { method: "POST", body: selected, headers: { "Content-Type": selected.type } });
      if (result.currency) setCurrency(result.currency);
      if (result.amount) setAmount(String(result.amount));
      if (result.paid_date) setPaidDate(result.paid_date);
      if (result.reference) setReference(result.reference);
      if (result.method) setMethod(result.method);
      if (result.bank) setBank(result.bank);
      if (result.payer && !notes) setNotes(`Pagó: ${result.payer}`);
      const found = ["amount", "paid_date", "reference", "method"].filter((key) => key in result).length;
      setReading({ text: found ? "Datos leídos del comprobante. Revísalos antes de guardar." : "No se encontraron datos claros en el comprobante. Llénalos a mano." });
    } catch (reason) { setReading({ error: true, text: `${(reason as Error).message} El comprobante igual se guardará con el cobro.` }); }
  }
  function toggle(row: { id: string; balance: number }, checked: boolean) {
    const next = { ...picks };
    if (checked) next[row.id] = String(Math.max(0, Math.min(row.balance, round(usd - applied))) || row.balance);
    else delete next[row.id];
    setPicks(next);
  }
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const allocations = mode === "auto" ? null : choices.filter((row) => row.id in picks && Number(picks[row.id]) > 0)
      .map((row) => ({ document_id: row.id, amount_usd: round(Number(picks[row.id])) }));
    if (allocations && applied > usd + 0.005) { setNotice("Lo aplicado a las notas supera el monto del cobro."); return; }
    setBusy(true); setNotice("");
    try {
      const result = await api<{ id: string; number: string }>(edit ? `/cxc/cobros/${edit.id}` : "/cxc/cobros", { method: edit ? "PUT" : "POST", body: JSON.stringify({
        customer_id: customerId, paid_date: paidDate, currency, amount: Number(amount), exchange_rate: Number(rate), method,
        reference: reference || null, bank: bankMethods.has(method) ? bank.trim() || null : null, notes: notes || null, allocations }) });
      let message = `Cobro ${result.number} ${edit ? "actualizado" : "registrado"} por ${money(usd)}.`;
      if (file) {
        try {
          await api(`/cxc/cobros/${result.id}/comprobante?filename=${encodeURIComponent(file.name.slice(0, 200))}`, { method: "PUT", body: file, headers: { "Content-Type": file.type } });
        } catch (reason) { message += ` No se pudo guardar el comprobante: ${(reason as Error).message}`; }
      }
      onSaved(message, result.id);
    } catch (reason) { setNotice((reason as Error).message); } finally { setBusy(false); }
  }
  return <Card className="grid content-start gap-4">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h2>{edit ? `Editar ${edit.number}` : invoice ? `Cobrar ${invoice.number}` : "Registrar cobro"}</h2>
      <label className={cn("inline-flex cursor-pointer items-center gap-2 rounded-xl border border-line px-4 py-2 text-sm font-semibold", reading?.busy && "opacity-60")}>
        {file ? `Comprobante: ${file.name}` : edit?.attachment ? "Reemplazar comprobante" : "Adjuntar comprobante"}
        <input type="file" accept={fileTypes} className="sr-only" disabled={reading?.busy}
          onChange={(event) => { const selected = event.target.files?.[0]; event.target.value = ""; if (selected) void readVoucher(selected); }} />
      </label>
    </div>
    {reading && <p role="status" className={cn("text-sm", reading.error ? "notice-error" : reading.busy ? "text-muted" : "notice-ok")}>{reading.text}</p>}
    <form className="grid gap-4" onSubmit={submit}>
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <label className="field-label">Cliente<select className="field" required value={customerId} onChange={(event) => { setCustomerId(event.target.value); setPicks({}); }}>
          {!customerId && <option value="" disabled>Elige un cliente</option>}
          {customers.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
        <label className="field-label">Fecha del pago<input className="field" type="date" required value={paidDate} onChange={(event) => setPaidDate(event.target.value)} /></label>
        <label className="field-label">Método<select className="field" value={method} onChange={(event) => { setMethod(event.target.value); setBank(""); }}>{methods.map((item) => <option key={item}>{item}</option>)}</select></label>
        <label className="field-label">Referencia<input className="field" value={reference} maxLength={80} placeholder="Nº de operación" onChange={(event) => setReference(event.target.value)} /></label>
        {bankMethods.has(method) && <label className="field-label">{method === "Zelle" ? "Cuenta Zelle que recibió" : "Banco donde entró el pago"}
          <BankField accounts={accounts} currency={currency} value={bank} suggestions={method === "Zelle" ? banksUs : banksVe} listId="kortex-banks" className="field" onChange={setBank} /></label>}
        <label className="field-label">Moneda<select className="field" value={currency} onChange={(event) => {
          const next = event.target.value as "USD" | "VES";
          if (amount && Number(rate)) setAmount(String(round(next === "VES" ? Number(amount) * Number(rate) : Number(amount) / Number(rate))));
          setCurrency(next); setBank("");
        }}><option value="USD">Dólares</option><option value="VES">Bolívares</option></select></label>
        <label className="field-label">Monto en {currency === "USD" ? "USD" : "Bs"}<input className="field" type="number" min="0.01" step="0.01" required value={amount} onChange={(event) => setAmount(event.target.value)} /></label>
        <label className="field-label">Tasa Bs/USD<input className="field" type="number" min="0.000001" step="any" required value={rate} onChange={(event) => setRate(event.target.value)} /></label>
        <div className="field-label">Equivale a<p className="field flex items-center bg-canvas font-semibold">{money(usd)}</p></div>
      </div>
      <fieldset className="grid gap-3 rounded-xl border border-line p-3">
        <legend className="px-2 font-semibold">¿A qué se abona?</legend>
        <div className="flex flex-wrap gap-4 text-sm">
          <label className="flex items-center gap-2"><input type="radio" name="mode" className="size-4" checked={mode === "auto"} onChange={() => setMode("auto")} /> A las notas que vencen antes</label>
          <label className="flex items-center gap-2"><input type="radio" name="mode" className="size-4" checked={mode === "manual"} onChange={() => setMode("manual")} /> Elegir notas</label>
        </div>
        {mode === "manual" && (choices.length ? <div className="overflow-x-auto"><table className="data-table">
          <thead><tr><th><span className="sr-only">Elegir</span></th><th>Nota</th><th>Vence</th><th className="text-right">Saldo</th><th className="text-right">Abonar USD</th></tr></thead>
          <tbody>{choices.map((row) => <tr key={row.id}>
            <td><input type="checkbox" className="size-5" aria-label={`Abonar a ${row.number}`} checked={row.id in picks} onChange={(event) => toggle(row, event.target.checked)} /></td>
            <td className="font-semibold">{row.number}</td><td>{row.due_date ? localDate(row.due_date) : "—"}</td><td className="text-right">{money(row.balance)}</td>
            <td className="text-right"><input className="field w-28 text-right" type="number" min="0.01" step="0.01" max={row.balance} aria-label={`Monto para ${row.number}`}
              disabled={!(row.id in picks)} value={picks[row.id] ?? ""} onChange={(event) => setPicks({ ...picks, [row.id]: event.target.value })} /></td></tr>)}</tbody>
        </table></div> : <p className="text-sm text-muted">Este cliente no tiene notas pendientes: el cobro quedará a favor del cliente.</p>)}
        <p className="text-sm text-muted">{mode === "auto" ? "Se paga primero la nota más vencida; lo que sobre queda a favor del cliente."
          : `Aplicado ${money(applied)} de ${money(usd)}.${usd - applied > 0.004 ? ` Quedan ${money(usd - applied)} a favor del cliente.` : ""}`}</p>
      </fieldset>
      <label className="field-label">Notas (opcional)<input className="field" value={notes} maxLength={500} onChange={(event) => setNotes(event.target.value)} /></label>
      {notice && <p role="alert" className="notice-error">{notice}</p>}
      <div className="flex justify-end gap-2"><Button variant="outline" onClick={onClose}>Cancelar</Button>
        <Button type="submit" disabled={busy || reading?.busy || !customers.length}>{busy ? "Guardando…" : edit ? "Guardar cambios" : "Registrar cobro"}</Button></div>
    </form>
  </Card>;
}

function StatementView({ customers, version }: { customers: Customer[]; version: number }) {
  const { tenant } = useSession();
  const [customerId, setCustomerId] = useState(customers[0]?.id ?? "");
  const [data, setData] = useState<Statement>();
  useEffect(() => {
    const id = new URLSearchParams(window.location.search).get("cliente");
    if (id) setCustomerId(id);
  }, []);
  useEffect(() => {
    if (!customerId) return;
    const controller = new AbortController();
    setData(undefined);
    api<Statement>(`/cxc/clientes/${customerId}`, { signal: controller.signal }).then(setData).catch(() => undefined);
    return () => controller.abort();
  }, [customerId, version]);
  if (!customers.length) return <p className="empty">Primero registra un cliente en Clientes.</p>;
  return <>
    <label className="field-label max-w-md print:hidden">Cliente<select className="field" value={customerId} onChange={(event) => setCustomerId(event.target.value)}>
      {customers.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
    {!data ? <KortexSpinner label="Cargando estado de cuenta…" /> : <Card className="print-area grid gap-3">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div><p className="text-xs font-semibold uppercase tracking-wide text-muted">Estado de cuenta al {localDate(businessDate())}</p>
          <h2>{data.customer.name}</h2>{data.customer.tax_id && <p className="text-sm text-muted">RIF {data.customer.tax_id}</p>}</div>
        <DocumentActions filename={`Estado_de_cuenta_${data.customer.name}`} doc={() => ({
          title: "Estado de cuenta", company: tenant?.company_name ?? "", date: `Al ${localDate(businessDate())}`,
          blocks: [{ label: "Cliente", lines: [data.customer.name, ...(data.customer.tax_id ? [`RIF/CI: ${data.customer.tax_id}`] : [])] }],
          columns: [{ label: "Fecha" }, { label: "Documento" }, { label: "Detalle", width: 2.6 }, { label: "Cargo", align: "right" },
            { label: "Abono", align: "right" }, { label: "Saldo", align: "right" }],
          rows: data.events.map((event) => [localDate(event.date), event.document, event.detail, event.debit ? money(event.debit) : "",
            event.credit ? money(event.credit) : "", event.balance < 0 ? `${money(-event.balance)} a favor` : money(event.balance)]),
          totals: [data.balance >= 0 ? { label: "Saldo pendiente", value: money(data.balance), strong: true }
            : { label: "Saldo a favor del cliente", value: money(data.credit), strong: true }] })} />
      </div>
      {data.events.length ? <div className="overflow-x-auto"><table className="data-table">
        <thead><tr><th>Fecha</th><th>Documento</th><th>Detalle</th><th className="text-right">Cargo</th><th className="text-right">Abono</th><th className="text-right">Saldo</th></tr></thead>
        <tbody>{data.events.map((event, index) => <tr key={index}>
          <td className="whitespace-nowrap">{localDate(event.date)}</td><td className="whitespace-nowrap font-semibold">{event.document}</td><td className="text-sm">{event.detail}</td>
          <td className="text-right">{event.debit ? money(event.debit) : ""}</td><td className="text-right">{event.credit ? money(event.credit) : ""}</td>
          <td className="text-right font-semibold">{event.balance < 0 ? `${money(-event.balance)} a favor` : money(event.balance)}</td></tr>)}</tbody>
      </table></div> : <p className="empty">Este cliente no tiene movimientos.</p>}
      <p className="text-right text-base font-semibold">{data.balance >= 0 ? `Saldo pendiente: ${money(data.balance)}` : `Saldo a favor del cliente: ${money(data.credit)}`}</p>
    </Card>}
  </>;
}
