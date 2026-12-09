"use client";

import { useEffect, useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { KortexSpinner } from "@/components/ui/kortex-spinner";
import { Metric } from "@/components/kpi-cards/metric";
import { api } from "@/lib/api";
import { businessDate, cn, localDate, money, number } from "@/lib/utils";

type Open = { id: string; number: string; customer_id: string; customer: string; doc_date: string; due_date: string; total: number; paid: number; balance: number; days_overdue: number; bucket: string };
type Aging = Record<string, number | string> & { customer_id: string; customer: string; balance: number; invoices: number };
type Summary = { buckets: string[]; customers: Aging[]; totals: Record<string, number>; invoices: Open[] };
type Receipt = { id: string; number: string; customer: string; paid_date: string; currency: "USD" | "VES"; amount: number; exchange_rate: number; amount_usd: number; method: string; reference: string | null; is_cancelled: boolean; applied: string };
type Statement = { customer: { id: string; name: string; tax_id: string | null }; balance: number; credit: number;
  events: { date: string; document: string; kind: "invoice" | "payment"; detail: string; debit: number; credit: number; balance: number }[] };
type Customer = { id: string; name: string };

const methods = ["Efectivo USD", "Zelle", "Pago móvil", "Transferencia Bs", "Punto de venta", "Efectivo Bs", "Otro"];

export function Receivables({ customers, onOpen }: { customers: Customer[]; onOpen: (id: string) => void }) {
  const [data, setData] = useState<Summary>();
  const [receipts, setReceipts] = useState<Receipt[]>();
  const [focus, setFocus] = useState<{ customer: string; invoice?: Open }>();
  const [statementOf, setStatementOf] = useState<string>();
  const [version, setVersion] = useState(0);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState("");
  const reload = () => setVersion((value) => value + 1);
  useEffect(() => {
    const controller = new AbortController();
    Promise.all([api<Summary>("/cxc/resumen", { signal: controller.signal }), api<Receipt[]>("/cxc/cobros", { signal: controller.signal })])
      .then(([summary, items]) => { setData(summary); setReceipts(items); })
      .catch((reason: Error) => { if (!controller.signal.aborted) setError(reason.message); });
    return () => controller.abort();
  }, [version]);
  async function cancel(item: Receipt) {
    if (!confirm(`¿Anular el cobro ${item.number}? Las notas que pagaba vuelven a quedar pendientes.`)) return;
    try { await api(`/cxc/cobros/${item.id}/anular`, { method: "POST" }); reload(); } catch (reason) { setError((reason as Error).message); }
  }
  if (!data || !receipts) return error ? <p role="alert" className="notice-error">{error}</p> : <KortexSpinner label="Cargando cuentas por cobrar…" />;
  const overdue = data.totals.balance - (data.totals[data.buckets[0]] ?? 0);
  return <div className="grid gap-5">
    {error && <p role="alert" className="notice-error">{error}</p>}
    {saved && <p role="status" className="notice-ok">{saved}</p>}
    <div className="grid gap-4 sm:grid-cols-3">
      <Metric label="Por cobrar" value={money(data.totals.balance)} detail={`${data.invoices.length} notas de ${data.customers.length} clientes`} icon="wallet-money" />
      <Metric label="Vencido" value={money(overdue)} detail={data.totals.balance ? `${number(100 * overdue / data.totals.balance, 1)}% del total` : "Nada pendiente"} icon="alarm" tone={overdue > 0 ? "red" : "teal"} />
      <Metric label="Cobrado (últimos registros)" value={money(receipts.filter((item) => !item.is_cancelled).reduce((sum, item) => sum + item.amount_usd, 0))} detail={`${receipts.filter((item) => !item.is_cancelled).length} cobros`} icon="check-circle" />
    </div>
    <div className="grid gap-5 xl:grid-cols-[3fr_2fr]">
      <Card className="grid content-start gap-3"><h2>Antigüedad por cliente</h2>
        {data.customers.length ? <div className="overflow-x-auto"><table className="data-table">
          <thead><tr><th>Cliente</th>{data.buckets.map((name) => <th key={name} className="text-right">{name}</th>)}<th className="text-right">Total</th></tr></thead>
          <tbody>{data.customers.map((row) => <tr key={row.customer_id} className={cn(focus?.customer === row.customer_id && "bg-brand-soft")}>
            <td><button type="button" className="text-left font-semibold text-primary hover:underline" onClick={() => setStatementOf(row.customer_id)}>{row.customer}</button></td>
            {data.buckets.map((name, index) => <td key={name} className={cn("text-right", index > 0 && Number(row[name]) > 0 && "text-crimson")}>{Number(row[name]) ? money(row[name]) : "—"}</td>)}
            <td className="text-right font-semibold">{money(row.balance)}</td></tr>)}</tbody>
          <tfoot><tr className="font-semibold"><td>Total</td>{data.buckets.map((name) => <td key={name} className="text-right">{money(data.totals[name])}</td>)}<td className="text-right">{money(data.totals.balance)}</td></tr></tfoot>
        </table></div> : <p className="empty">Ningún cliente debe. Las notas de entrega a crédito aparecen aquí al confirmarlas.</p>}
      </Card>
      <PaymentForm key={`${focus?.customer}-${focus?.invoice?.id}`} customers={customers} focus={focus} onSaved={(text) => { setSaved(text); setFocus(undefined); reload(); }} />
    </div>
    {statementOf && <StatementCard customerId={statementOf} version={version} onClose={() => setStatementOf(undefined)} />}
    <Card className="grid gap-3"><h2>Notas pendientes de cobro</h2>
      {data.invoices.length ? <div className="overflow-x-auto"><table className="data-table">
        <thead><tr><th>Nota</th><th>Cliente</th><th>Fecha</th><th>Vence</th><th className="text-right">Días vencida</th><th className="text-right">Total</th><th className="text-right">Abonado</th><th className="text-right">Saldo</th><th><span className="sr-only">Cobrar</span></th></tr></thead>
        <tbody>{data.invoices.map((row) => <tr key={row.id} className={cn(focus?.invoice?.id === row.id && "bg-brand-soft")}>
          <td><button type="button" className="font-semibold text-primary hover:underline" onClick={() => onOpen(row.id)}>{row.number}</button></td>
          <td>{row.customer}</td><td className="whitespace-nowrap">{localDate(row.doc_date)}</td><td className="whitespace-nowrap">{localDate(row.due_date)}</td>
          <td className={cn("text-right", row.days_overdue > 0 && "font-semibold text-crimson")}>{row.days_overdue || "—"}</td>
          <td className="text-right">{money(row.total)}</td><td className="text-right">{row.paid ? money(row.paid) : "—"}</td><td className="text-right font-semibold">{money(row.balance)}</td>
          <td><Button variant="outline" onClick={() => setFocus({ customer: row.customer_id, invoice: row })}>Cobrar</Button></td></tr>)}</tbody>
      </table></div> : <p className="empty">No hay notas pendientes.</p>}
    </Card>
    <Card className="grid gap-3"><h2>Cobros registrados</h2>
      {receipts.length ? <div className="overflow-x-auto"><table className="data-table">
        <thead><tr><th>Recibo</th><th>Fecha</th><th>Cliente</th><th className="text-right">Monto</th><th className="text-right">USD</th><th>Método</th><th>Aplicado a</th><th><span className="sr-only">Anular</span></th></tr></thead>
        <tbody>{receipts.map((item) => <tr key={item.id} className={cn(item.is_cancelled && "text-muted line-through")}>
          <td className="font-semibold">{item.number}</td><td className="whitespace-nowrap">{localDate(item.paid_date)}</td><td>{item.customer}</td>
          <td className="text-right whitespace-nowrap">{item.currency === "USD" ? money(item.amount) : `Bs ${number(item.amount, 2)}`}</td>
          <td className="text-right">{money(item.amount_usd)}</td><td>{item.method}{item.reference ? ` · ${item.reference}` : ""}</td><td className="text-sm">{item.applied}</td>
          <td>{!item.is_cancelled && <Button variant="ghost" onClick={() => cancel(item)}>Anular</Button>}</td></tr>)}</tbody>
      </table></div> : <p className="empty">Todavía no hay cobros.</p>}
    </Card>
  </div>;
}

function PaymentForm({ customers, focus, onSaved }: { customers: Customer[]; focus?: { customer: string; invoice?: Open }; onSaved: (text: string) => void }) {
  const [customerId, setCustomerId] = useState(focus?.customer ?? customers[0]?.id ?? "");
  const [paidDate, setPaidDate] = useState(businessDate());
  const [currency, setCurrency] = useState<"USD" | "VES">("USD");
  const [amount, setAmount] = useState(focus?.invoice ? String(focus.invoice.balance) : "");
  const [rate, setRate] = useState("");
  const [notice, setNotice] = useState<{ error: boolean; text: string }>();
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    api<{ bcv: number | null }>(`/facturacion/tasa?day=${paidDate}`, { signal: controller.signal })
      .then((result) => { if (result.bcv) setRate(String(result.bcv)); }).catch(() => undefined);
    return () => controller.abort();
  }, [paidDate]);
  const usd = currency === "USD" ? Number(amount) || 0 : (Number(amount) || 0) / (Number(rate) || 1);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true); setNotice(undefined);
    try {
      const invoice = focus?.invoice && focus.invoice.customer_id === customerId ? focus.invoice : undefined;
      const result = await api<{ number: string }>("/cxc/cobros", { method: "POST", body: JSON.stringify({
        customer_id: customerId, paid_date: paidDate, currency, amount: Number(amount), exchange_rate: Number(rate), method: form.get("method"),
        reference: form.get("reference") || null, notes: form.get("notes") || null,
        allocations: invoice ? [{ document_id: invoice.id, amount_usd: Math.min(invoice.balance, Math.round(usd * 100) / 100) }] : null }) });
      onSaved(`Cobro ${result.number} registrado por ${money(usd)}.`);
    } catch (reason) { setNotice({ error: true, text: (reason as Error).message }); } finally { setBusy(false); }
  }
  return <Card className="grid content-start gap-3">
    <h2>{focus?.invoice ? `Cobrar ${focus.invoice.number}` : "Registrar cobro"}</h2>
    <form className="grid gap-3" onSubmit={submit}>
      <label className="field-label">Cliente<select className="field" value={customerId} onChange={(event) => setCustomerId(event.target.value)}>
        {customers.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="field-label">Fecha<input className="field" type="date" required value={paidDate} onChange={(event) => setPaidDate(event.target.value)} /></label>
        <label className="field-label">Método<select className="field" name="method">{methods.map((item) => <option key={item}>{item}</option>)}</select></label>
        <label className="field-label">Moneda<select className="field" value={currency} onChange={(event) => {
          const next = event.target.value as "USD" | "VES";
          if (amount && Number(rate)) setAmount(String(Math.round((next === "VES" ? Number(amount) * Number(rate) : Number(amount) / Number(rate)) * 100) / 100));
          setCurrency(next);
        }}>
          <option value="USD">Dólares</option><option value="VES">Bolívares</option></select></label>
        <label className="field-label">Monto en {currency === "USD" ? "USD" : "Bs"}<input className="field" type="number" min="0.01" step="0.01" required value={amount} onChange={(event) => setAmount(event.target.value)} /></label>
        <label className="field-label">Tasa Bs/USD<input className="field" type="number" min="0.000001" step="any" required value={rate} onChange={(event) => setRate(event.target.value)} /></label>
        <label className="field-label">Referencia<input className="field" name="reference" maxLength={80} placeholder="Nº de operación" /></label>
      </div>
      <p className="text-sm text-muted">Equivale a <strong>{money(usd)}</strong>. {focus?.invoice ? `Se abona a ${focus.invoice.number}.` : "Se abona primero a las notas que vencen antes; lo que sobre queda a favor del cliente."}</p>
      <label className="field-label">Notas (opcional)<input className="field" name="notes" maxLength={500} /></label>
      {notice && <p role={notice.error ? "alert" : "status"} className={notice.error ? "notice-error" : "notice-ok"}>{notice.text}</p>}
      <Button type="submit" className="justify-self-end" disabled={busy || !customers.length}>{busy ? "Guardando…" : "Registrar cobro"}</Button>
    </form>
  </Card>;
}

function StatementCard({ customerId, version, onClose }: { customerId: string; version: number; onClose: () => void }) {
  const [data, setData] = useState<Statement>();
  useEffect(() => {
    const controller = new AbortController();
    setData(undefined);
    api<Statement>(`/cxc/clientes/${customerId}`, { signal: controller.signal }).then(setData).catch(() => undefined);
    return () => controller.abort();
  }, [customerId, version]);
  if (!data) return <KortexSpinner label="Cargando estado de cuenta…" />;
  return <Card className="print-area grid gap-3">
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div><p className="text-xs font-semibold uppercase tracking-wide text-muted">Estado de cuenta al {localDate(businessDate())}</p>
        <h2>{data.customer.name}</h2>{data.customer.tax_id && <p className="text-sm text-muted">RIF {data.customer.tax_id}</p>}</div>
      <div className="flex gap-2 print:hidden"><Button variant="ghost" onClick={() => window.print()}>Imprimir</Button><Button variant="outline" onClick={onClose}>Cerrar</Button></div>
    </div>
    <div className="overflow-x-auto"><table className="data-table">
      <thead><tr><th>Fecha</th><th>Documento</th><th>Detalle</th><th className="text-right">Cargo</th><th className="text-right">Abono</th><th className="text-right">Saldo</th></tr></thead>
      <tbody>{data.events.map((event, index) => <tr key={index}>
        <td className="whitespace-nowrap">{localDate(event.date)}</td><td className="font-semibold">{event.document}</td><td className="text-sm">{event.detail}</td>
        <td className="text-right">{event.debit ? money(event.debit) : ""}</td><td className="text-right">{event.credit ? money(event.credit) : ""}</td>
        <td className="text-right font-semibold">{money(event.balance)}</td></tr>)}</tbody>
    </table></div>
    <p className="text-right text-base font-semibold">{data.balance >= 0 ? `Saldo pendiente: ${money(data.balance)}` : `Saldo a favor del cliente: ${money(data.credit)}`}</p>
  </Card>;
}
