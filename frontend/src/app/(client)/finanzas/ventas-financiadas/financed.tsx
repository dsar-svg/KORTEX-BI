"use client";

import { useRouter } from "next/navigation";
import { financedSalesPath } from "@/lib/api";
import { useEffect, useState, type FormEvent } from "react";
import { Metric } from "@/components/kpi-cards/metric";
import { CashSimulator } from "@/components/landing/cash-demo";
import { useSession } from "@/components/layout/session";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { DataTable } from "@/components/ui/data-table";
import { KortexSpinner } from "@/components/ui/kortex-spinner";
import { api, type DataRow } from "@/lib/api";
import { businessDate, cn, localDate, money, number } from "@/lib/utils";
import { bankMethods, banksUs, banksVe, methods } from "../../cobranzas/receivables";
import { casheaLevels, emptyTerms, FinancingTermsFields, resolveTerms, termsPayload, type Level, type Terms } from "@/components/financing-terms";

type Num = number | null;
type Provider = { id: string; name: string; commission_pct: number; down_payment_pct: number; installments: number; interval_days: number; levels: Level[] };
type Summary = {
  id: string; reference: string | null; customer_name: string; sale_date: string; provider: string; base_rate: number;
  level: string | null; provider_ref: string | null;
  price: number; cost: number; commission: number; expected_margin: number; total_bs: number; pending_usd: number;
  paid_installments: number; installments: number; complete: boolean; exchange_loss_binance: number;
  overdue_installments: number; status: "paid" | "overdue" | "current";
  margin_bcv?: number; margin_bcv_pct?: Num; margin_binance?: number; margin_binance_pct?: Num;
  lost_bcv?: number; lost_bcv_pct?: Num; lost_binance?: number; lost_binance_pct?: Num;
  gap_loss_binance?: number; rate_change_bcv?: number; rate_change_binance?: number;
};
type Installment = {
  id: string; number: number; due_date: string; amount_usd: number; amount_bs: number; paid_date: string | null; paid_bs: Num; expected_usd: number;
  overdue: boolean;
  payment_method: string | null; bank: string | null; reference: string | null; currency: string | null;
  bcv_rate?: number; usd_bcv?: number; differential?: number; margin_bcv?: number; margin_bcv_pct?: Num;
  binance_rate?: number; usd_binance?: number; margin_binance?: number; margin_binance_pct?: Num;
};
type Detail = Summary & { installments: Installment[]; lines: { sku: string | null; product_name: string; quantity: number; unit_price: number; unit_cost: number }[] };
type Listing = {
  sales: Summary[]; totals: { price: number; expected_margin: number; exchange_loss_binance: number; pending_usd: number };
  by_product: DataRow[]; by_provider: DataRow[]; by_month: DataRow[]; rates: { bcv: Num; binance: Num };
};
export type Tab = "ventas" | "cuotas" | "productos" | "financiadoras" | "tasas" | "simulador";

const bs = (value: unknown) => value == null ? "—" : `Bs ${number(value, 2)}`;
const pct = (value: unknown) => value == null ? "—" : `${number(100 * Number(value), 2)}%`;
const usd = (value: unknown) => money(value);
const statusLabel = { paid: ["Saldada", "bg-brand-soft text-[#005049]"], overdue: ["Atrasada", "bg-red-50 text-crimson"], current: ["Al día", "bg-canvas text-ink"] } as const;

export function FinancedSalesPage({ tab }: { tab: Tab }) {
  const session = useSession();
  const router = useRouter();
  const [listing, setListing] = useState<Listing>();
  const [providers, setProviders] = useState<Provider[]>();
  const [error, setError] = useState("");
  const [version, setVersion] = useState(0);
  const [selected, setSelected] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const allowed = session.role !== "sales_rep" && session.can_view_margins;
  useEffect(() => {
    if (!allowed) return;
    const controller = new AbortController();
    Promise.all([api<Listing>("/financiamiento/ventas", { signal: controller.signal }),
      api<Provider[]>("/financiamiento/proveedores", { signal: controller.signal })])
      .then(([data, list]) => { setListing(data); setProviders(list); setError(""); })
      .catch((reason: Error) => { if (!controller.signal.aborted) setError(reason.message); });
    return () => controller.abort();
  }, [allowed, version]);
  const reload = () => setVersion((value) => value + 1);

  if (!allowed) return <main className="workspace"><Card className="max-w-xl p-6"><h2>Ventas financiadas</h2>
    <p className="mt-2 text-sm text-muted">Este módulo muestra costos y márgenes. Pide a la dirección el permiso para ver márgenes.</p></Card></main>;
  return <main className="workspace grid gap-5">
    {error && <div role="alert" className="notice-error flex flex-wrap items-center justify-between gap-3">{error}<Button variant="outline" onClick={reload}>Reintentar</Button></div>}
    {tab === "simulador" ? <CashSimulator company={session.tenant?.company_name} />
      : tab === "tasas" ? <Rates />
      : !listing || !providers ? (!error && <KortexSpinner label="Cargando ventas financiadas…" />)
      : tab === "financiadoras" ? <Providers providers={providers} onSaved={reload} />
      : tab === "cuotas" ? <PendingInstallments rates={listing.rates} />
      : tab === "productos" ? <Card className="grid gap-3"><div><h2>Pérdida de margen por producto</h2>
          <p className="text-sm text-muted">Pérdida frente al dólar Binance repartida según el peso de cada producto en la venta. Últimos 90 días.</p></div>
          <DataTable rows={listing.by_product} columns={[{ key: "product", label: "Producto" }, { key: "sku", label: "SKU", display: "sku" },
            { key: "units", label: "Unidades", display: "number" }, { key: "sales", label: "Ventas", display: "money" },
            { key: "expected_margin", label: "Margen esperado", display: "money" }, { key: "exchange_loss", label: "Pérdida vs. Binance", display: "overdue" }]} /></Card>
      : <>
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <Metric label="Ventas financiadas" value={usd(listing.totals.price)} detail={`${listing.sales.length} ventas en los últimos 90 días`} icon="card" />
          <Metric label="Margen esperado" value={usd(listing.totals.expected_margin)} detail="Precio menos costo y comisión, al momento de la venta" icon="graph-up" tone="teal" />
          <Metric label="Pérdida vs. Binance" value={usd(listing.totals.exchange_loss_binance)} detail="Lo que valen menos los Bs cobrados al cambiarlos al dólar paralelo" icon="arrow-right-down" tone={listing.totals.exchange_loss_binance > 0 ? "red" : "dark"} />
          <Metric label="Por cobrar" value={usd(listing.totals.pending_usd)} detail={`Hoy ${listing.rates.bcv ? bs(listing.totals.pending_usd * listing.rates.bcv) : "—"} · BCV ${number(listing.rates.bcv, 2)} · Binance ${number(listing.rates.binance, 2)}`} icon="wallet" tone="amber" />
        </div>
        {creating ? <SaleForm providers={providers} onCancel={() => setCreating(false)} onSaved={(id) => { setCreating(false); setSelected(id); reload(); }}
          onNeedProvider={() => router.push(`${financedSalesPath}/financiadoras`)} />
          : <Button className="justify-self-start" onClick={() => { setCreating(true); setSelected(null); }}><span aria-hidden="true">＋</span> Registrar venta financiada</Button>}
        {selected && <SaleDetail id={selected} version={version} onChanged={reload} onClose={() => setSelected(null)} />}
        <Card className="grid gap-3">
          <h2>Ventas de los últimos 90 días</h2>
          {listing.sales.length ? <div className="overflow-x-auto"><table className="data-table">
            <thead><tr><th>Fecha</th><th>Cliente</th><th>Financiadora</th><th className="text-right">Precio</th><th className="text-right">Cuotas cobradas</th><th>Estado</th>
              <th className="text-right">Por cobrar</th><th className="text-right">Margen esperado</th><th className="text-right">Pérdida vs. Binance</th></tr></thead>
            <tbody>{listing.sales.map((sale) => <tr key={sale.id} className={cn(selected === sale.id && "bg-brand-soft")}>
              <td className="whitespace-nowrap">{localDate(sale.sale_date)}</td>
              <td><button type="button" className="font-semibold text-primary underline-offset-2 hover:underline" onClick={() => { setSelected(sale.id); setCreating(false); }}>
                {sale.customer_name}</button>{sale.reference && <small className="block text-muted">{sale.reference}</small>}</td>
              <td>{sale.provider}</td><td className="text-right">{usd(sale.price)}</td>
              <td className="text-right">{sale.paid_installments} de {sale.installments}</td>
              <td><span className={cn("whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-semibold", statusLabel[sale.status][1])}>
                {statusLabel[sale.status][0]}{sale.overdue_installments > 1 ? ` (${sale.overdue_installments})` : ""}</span></td>
              <td className="text-right">{usd(sale.pending_usd)}</td><td className="text-right">{usd(sale.expected_margin)}</td>
              <td className="text-right font-semibold text-crimson">{usd(sale.exchange_loss_binance)}</td>
            </tr>)}</tbody></table></div> : <p className="empty">Todavía no hay ventas financiadas. Registra la primera para ver cuánto margen se pierde por la tasa.</p>}
        </Card>
      </>}
  </main>;
}

type Pending = { id: string; sale_id: string; number: number; due_date: string; amount_usd: number; customer_name: string; reference: string | null;
  provider: string; days_overdue: number };

function PendingInstallments({ rates }: { rates: Listing["rates"] }) {
  const [rows, setRows] = useState<Pending[]>();
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [provider, setProvider] = useState("");
  const [method, setMethod] = useState("Pago móvil");
  const [notice, setNotice] = useState<{ error: boolean; text: string }>();
  const [busy, setBusy] = useState(false);
  const [version, setVersion] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    api<Pending[]>("/financiamiento/cuotas", { signal: controller.signal }).then(setRows)
      .catch((reason: Error) => { if (!controller.signal.aborted) setNotice({ error: true, text: reason.message }); });
    return () => controller.abort();
  }, [version]);
  if (!rows) return notice ? <p role="alert" className="notice-error">{notice.text}</p> : <KortexSpinner label="Cargando cuotas…" />;
  const providers = [...new Set(rows.map((row) => row.provider))];
  const visible = rows.filter((row) => !provider || row.provider === provider);
  const chosen = visible.filter((row) => picked.has(row.id));
  const total = chosen.reduce((sum, row) => sum + Number(row.amount_usd), 0);
  const overdue = visible.filter((row) => row.days_overdue > 0);
  const toggle = (id: string) => setPicked((current) => { const next = new Set(current); if (next.has(id)) next.delete(id); else next.add(id); return next; });
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const text = (name: string) => String(form.get(name) ?? "").trim() || null;
    setBusy(true); setNotice(undefined);
    try {
      const result = await api<{ paid: number; already_paid: number; total_bs: number; total_usd: number }>("/financiamiento/cuotas/cobrar", { method: "POST", body: JSON.stringify({
        ids: chosen.map((row) => row.id), paid_date: form.get("paid_date"), payment_method: method,
        bank: bankMethods.has(method) ? text("bank") : null, reference: text("reference") }) });
      setNotice({ error: false, text: `${result.paid} ${result.paid === 1 ? "cuota cobrada" : "cuotas cobradas"}: ${usd(result.total_usd)} (${bs(result.total_bs)}).`
        + (result.already_paid ? ` ${result.already_paid} ya estaban cobradas por otra persona.` : "") });
      setPicked(new Set()); setVersion((value) => value + 1);
    } catch (reason) { setNotice({ error: true, text: (reason as Error).message }); } finally { setBusy(false); }
  }
  return <Card className="grid gap-4">
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div><h2>Cuotas por cobrar</h2>
        <p className="text-sm text-muted">{visible.length} pendientes por {usd(visible.reduce((sum, row) => sum + Number(row.amount_usd), 0))}
          {overdue.length > 0 && <> · <span className="font-semibold text-crimson">{overdue.length} vencidas por {usd(overdue.reduce((sum, row) => sum + Number(row.amount_usd), 0))}</span></>}</p></div>
      {providers.length > 1 && <select className="field w-auto" aria-label="Financiadora" value={provider} onChange={(event) => { setProvider(event.target.value); setPicked(new Set()); }}>
        <option value="">Todas las financiadoras</option>{providers.map((name) => <option key={name}>{name}</option>)}</select>}
    </div>
    {chosen.length > 0 && <form className="grid gap-3 rounded-xl border border-line p-3" onSubmit={submit}>
      <p className="font-semibold">Cobrar {chosen.length} {chosen.length === 1 ? "cuota" : "cuotas"} por {usd(total)}{rates.bcv ? ` (hoy ${bs(total * rates.bcv)})` : ""}</p>
      <div className="flex flex-wrap items-end gap-2">
        <label className="field-label text-xs">Fecha de cobro<input className="field" type="date" name="paid_date" required max={businessDate()} defaultValue={businessDate()} /></label>
        <label className="field-label text-xs">Forma de pago<select className="field" value={method} onChange={(event) => setMethod(event.target.value)}>
          {methods.map((value) => <option key={value}>{value}</option>)}</select></label>
        {bankMethods.has(method) && <label className="field-label text-xs">Banco<input className="field w-40" name="bank" list="kortex-batch-banks" required />
          <datalist id="kortex-batch-banks">{(method === "Zelle" ? banksUs : banksVe).map((value) => <option key={value} value={value} />)}</datalist></label>}
        <label className="field-label text-xs">Referencia<input className="field w-32" name="reference" maxLength={80} /></label>
        <Button type="submit" disabled={busy}>{busy ? "Guardando…" : "Marcar cobradas"}</Button>
      </div>
      <p className="text-xs text-muted">Cada cuota se cobra por su monto en USD a la tasa BCV de la fecha elegida.</p>
    </form>}
    {visible.length ? <div className="overflow-x-auto"><table className="data-table">
      <thead><tr><th><input type="checkbox" className="size-5" aria-label="Elegir todas" checked={chosen.length === visible.length}
        onChange={(event) => setPicked(new Set(event.target.checked ? visible.map((row) => row.id) : []))} /></th>
        <th>Vence</th><th>Cliente</th><th>Cuota</th><th>Financiadora</th><th className="text-right">USD</th><th className="text-right">Bs hoy</th></tr></thead>
      <tbody>{visible.map((row) => <tr key={row.id} className={cn(picked.has(row.id) && "bg-brand-soft")}>
        <td><input type="checkbox" className="size-5" aria-label={`Elegir cuota de ${row.customer_name}`} checked={picked.has(row.id)} onChange={() => toggle(row.id)} /></td>
        <td className={cn("whitespace-nowrap", row.days_overdue > 0 && "font-semibold text-crimson")}>{localDate(row.due_date)}
          {row.days_overdue > 0 && <small className="block">{row.days_overdue} {row.days_overdue === 1 ? "día" : "días"} de atraso</small>}</td>
        <td>{row.customer_name}{row.reference && <small className="block text-muted">{row.reference}</small>}</td>
        <td>{row.number === 0 ? "Inicial" : row.number}</td><td>{row.provider}</td>
        <td className="text-right">{usd(row.amount_usd)}</td><td className="text-right whitespace-nowrap">{rates.bcv ? bs(row.amount_usd * rates.bcv) : "—"}</td>
      </tr>)}</tbody></table></div> : <p className="empty">No hay cuotas pendientes.</p>}
    {notice && <p role={notice.error ? "alert" : "status"} className={notice.error ? "notice-error" : "notice-ok"}>{notice.text}</p>}
  </Card>;
}

function SaleDetail({ id, version, onChanged, onClose }: { id: string; version: number; onChanged: () => void; onClose: () => void }) {
  const [sale, setSale] = useState<Detail>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [paying, setPaying] = useState<string | null>(null);  // cuota que se está cobrando: el formulario va arriba de la tabla
  useEffect(() => {
    const controller = new AbortController();
    setPaying(null);
    api<Detail>(`/financiamiento/ventas/${id}`, { signal: controller.signal }).then(setSale)
      .catch((reason: Error) => { if (!controller.signal.aborted) setError(reason.message); });
    return () => controller.abort();
  }, [id, version]);
  async function act(run: () => Promise<unknown>) {
    setBusy(true); setError("");
    try { await run(); onChanged(); } catch (reason) { setError((reason as Error).message); } finally { setBusy(false); }
  }
  if (!sale) return error ? <p role="alert" className="notice-error">{error}</p> : <KortexSpinner label="Cargando venta…" />;
  const stats: [string, string, string?][] = [
    ["Margen esperado", `${usd(sale.expected_margin)} · ${pct(sale.price ? sale.expected_margin / sale.price : null)}`],
    ["Margen con tasa BCV", sale.margin_bcv == null ? "Sin cobros" : `${usd(sale.margin_bcv)} · ${pct(sale.margin_bcv_pct)}`, "Sobre lo cobrado"],
    ["Margen con tasa Binance", sale.margin_binance == null ? "—" : `${usd(sale.margin_binance)} · ${pct(sale.margin_binance_pct)}`, "Sobre lo cobrado"],
    ["Por cobrar", usd(sale.pending_usd), sale.overdue_installments ? `${sale.overdue_installments} ${sale.overdue_installments === 1 ? "cuota vencida" : "cuotas vencidas"}` : statusLabel[sale.status][0]],
    ["Margen perdido Binance", sale.lost_binance == null ? "Al cobrar todo" : `${usd(sale.lost_binance)} · ${pct(sale.lost_binance_pct)}`, "Del margen esperado"],
    ["Brecha BCV-Binance el día de la venta", usd(sale.gap_loss_binance)],
    ["Subida de la tasa desde la venta", `BCV ${pct(sale.rate_change_bcv)} · Binance ${pct(sale.rate_change_binance)}`],
  ];
  return <Card className="grid gap-4">
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div><h2>{sale.customer_name}{sale.reference ? ` · ${sale.reference}` : ""}</h2>
        <p className="text-sm text-muted">{sale.provider}{sale.level ? ` · ${sale.level}` : ""}{sale.provider_ref ? ` · orden ${sale.provider_ref}` : ""} · {localDate(sale.sale_date)} · {usd(sale.price)} ({bs(sale.total_bs)} a tasa BCV {number(sale.base_rate, 4)} del día de la venta)
          {sale.commission ? ` · Comisión ${usd(sale.commission)}` : ""}</p></div>
      <div className="flex gap-2">
        <Button variant="ghost" disabled={busy} onClick={() => { if (confirm("¿Eliminar esta venta y sus cuotas? No se puede deshacer.")) act(async () => { await api(`/financiamiento/ventas/${id}`, { method: "DELETE" }); onClose(); }); }}>Eliminar</Button>
        <Button variant="outline" onClick={onClose}>Cerrar</Button>
      </div>
    </div>
    <dl className="grid grid-cols-2 gap-3 xl:grid-cols-4">{stats.map(([label, value, hint]) => <div key={label} className="rounded-xl bg-canvas p-3">
      <dt className="text-xs text-muted">{label}</dt><dd className="mt-1 font-semibold tabular-nums">{value}</dd>{hint && <dd className="text-xs text-muted">{hint}</dd>}
    </div>)}</dl>
    {error && <p role="alert" className="notice-error">{error}</p>}
    {(() => {
      const item = sale.installments.find((row) => row.id === paying && !row.paid_date);
      return item && <div className="grid gap-2 rounded-xl border border-line p-3">
        <div className="flex items-center justify-between gap-2"><p className="font-semibold">Cobrar {item.number === 0 ? "la inicial" : `la cuota ${item.number}`}: {usd(item.amount_usd)}</p>
          <Button variant="ghost" onClick={() => setPaying(null)}>Cancelar</Button></div>
        <PayForm key={item.id} item={item} saleDate={sale.sale_date} busy={busy}
          onPay={(payment) => act(() => api(`/financiamiento/cuotas/${item.id}`, { method: "PATCH", body: JSON.stringify(payment) }))} />
      </div>;
    })()}
    <div className="overflow-x-auto"><table className="data-table">
      <thead><tr><th>Cuota</th><th>Vence</th><th className="text-right">USD</th><th>Cobro</th><th className="text-right">Tasa BCV</th><th className="text-right">USD (BCV)</th>
        <th className="text-right">Faltó</th><th className="text-right">Margen acum. BCV</th><th className="text-right">Tasa Binance</th><th className="text-right">USD (Binance)</th>
        <th className="text-right">Margen acum. Binance</th><th><span className="sr-only">Acción</span></th></tr></thead>
      <tbody>{sale.installments.map((item) => <tr key={item.id}>
        <td className="font-medium">{item.number === 0 ? "Inicial" : item.number}</td>
        <td className={cn("whitespace-nowrap", item.overdue && "font-semibold text-crimson")}>{localDate(item.due_date)}{item.overdue && <small className="block">Vencida</small>}</td>
        <td className="text-right whitespace-nowrap">{usd(item.amount_usd)}</td>
        {item.paid_date ? <>
          <td className="whitespace-nowrap">{localDate(item.paid_date)}<small className="block text-muted">{item.currency === "USD" ? "En divisas" : bs(item.paid_bs)}</small>
            {item.payment_method && <small className="block text-muted">{[item.payment_method, item.bank, item.reference && `Ref. ${item.reference}`].filter(Boolean).join(" · ")}</small>}</td>
          <td className="text-right">{number(item.bcv_rate, 4)}</td><td className="text-right">{usd(item.usd_bcv)}</td>
          <td className="text-right text-crimson">{usd(item.differential)}</td>
          <td className="text-right whitespace-nowrap">{usd(item.margin_bcv)} <small className="text-muted">{pct(item.margin_bcv_pct)}</small></td>
          <td className="text-right">{number(item.binance_rate, 2)}</td><td className="text-right">{usd(item.usd_binance)}</td>
          <td className="text-right whitespace-nowrap">{usd(item.margin_binance)} <small className="text-muted">{pct(item.margin_binance_pct)}</small></td>
          <td><Button variant="ghost" disabled={busy} onClick={() => act(() => api(`/financiamiento/cuotas/${item.id}`, { method: "PATCH", body: JSON.stringify({ paid_date: null }) }))}>Deshacer</Button></td>
        </> : <><td><Button variant={paying === item.id ? "default" : "outline"} disabled={busy} onClick={() => setPaying(item.id)}>Cobrar</Button></td>
          <td colSpan={8} className="text-sm text-muted">Pendiente</td></>}
      </tr>)}</tbody>
    </table></div>
    <p className="text-xs text-muted">Cada cuota se fija en USD y el cliente la paga en Bs a la tasa BCV del día de pago, así que con el BCV no se pierde. La pérdida real es al cambiar esos Bs al dólar Binance. Si un día no tiene tasa publicada (fin de semana o feriado), se usa la última vigente.</p>
  </Card>;
}

const usdMethods = new Set(["Efectivo USD", "Zelle"]);  // mismos que mark_paid en el backend: entra la cuota en USD

type Payment = { paid_date: string; paid_bs: number | null; payment_method: string; bank: string | null; reference: string | null };

function PayForm({ item, saleDate, busy, onPay }: { item: Installment; saleDate: string; busy: boolean; onPay: (payment: Payment) => void }) {
  const today = businessDate();
  const [method, setMethod] = useState("Pago móvil");
  return <form className="flex flex-wrap items-end gap-2" onSubmit={(event) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const text = (name: string) => String(form.get(name) ?? "").trim() || null;
    onPay({ paid_date: String(form.get("paid_date")), paid_bs: text("paid_bs") ? Number(form.get("paid_bs")) : null,
      payment_method: method, bank: bankMethods.has(method) ? text("bank") : null, reference: text("reference") });
  }}>
    <label className="field-label text-xs">Fecha de cobro<input className="field" type="date" name="paid_date" required min={saleDate} max={today} defaultValue={today} /></label>
    <label className="field-label text-xs">Forma de pago<select className="field" value={method} onChange={(event) => setMethod(event.target.value)}>
      {methods.map((value) => <option key={value}>{value}</option>)}</select></label>
    {bankMethods.has(method) && <label className="field-label text-xs">Banco<input className="field w-40" name="bank" list="kortex-installment-banks" required />
      <datalist id="kortex-installment-banks">{(method === "Zelle" ? banksUs : banksVe).map((value) => <option key={value} value={value} />)}</datalist></label>}
    <label className="field-label text-xs">Referencia<input className="field w-32" name="reference" maxLength={80} /></label>
    {!usdMethods.has(method) && <label className="field-label text-xs">Bs recibidos<input className="field w-36" type="number" name="paid_bs" min="0.01" step="0.01" placeholder="USD × BCV del día" /></label>}
    <Button type="submit" variant="outline" disabled={busy}>Marcar cobrada</Button>
  </form>;
}

type Line = { sku: string; product_name: string; quantity: string; unit_price: string; unit_cost: string };
const emptyLine: Line = { sku: "", product_name: "", quantity: "1", unit_price: "", unit_cost: "" };

function SaleForm({ providers, onCancel, onSaved, onNeedProvider }: {
  providers: Provider[]; onCancel: () => void; onSaved: (id: string) => void; onNeedProvider: () => void;
}) {
  const [providerId, setProviderId] = useState(providers[0]?.id ?? "");
  const [lines, setLines] = useState<Line[]>([{ ...emptyLine }]);
  const [terms, setTerms] = useState<Terms>(emptyTerms);
  const [intervalDays, setIntervalDays] = useState("");  // vacío: el de la financiadora
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const provider = providers.find((item) => item.id === providerId);
  if (!providers.length) return <Card className="grid gap-3"><h2>Primero registra una financiadora</h2>
    <p className="text-sm text-muted">Indica su comisión, la inicial y el calendario de cuotas (por ejemplo, Cashea cada 14 días).</p>
    <div className="flex gap-2"><Button onClick={onNeedProvider}>Ir a Financiadoras</Button><Button variant="outline" onClick={onCancel}>Cancelar</Button></div></Card>;
  const total = lines.reduce((sum, line) => sum + Number(line.quantity || 0) * Number(line.unit_price || 0), 0);
  const cost = lines.reduce((sum, line) => sum + Number(line.quantity || 0) * Number(line.unit_cost || 0), 0);
  const update = (index: number, key: keyof Line, value: string) => setLines(lines.map((line, position) => position === index ? { ...line, [key]: value } : line));
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    if (!provider) return;
    const problem = resolveTerms(provider, total, terms).problem;
    if (problem) { setError(problem); return; }
    const chosen = termsPayload(provider, total, terms);
    setBusy(true); setError("");
    try {
      const { id } = await api<{ id: string }>("/financiamiento/ventas", { method: "POST", body: JSON.stringify({
        provider_id: providerId, customer_name: form.get("customer_name"), reference: form.get("reference") || null, sale_date: form.get("sale_date"),
        down_payment: chosen.down_payment, installments: chosen.installments, level: chosen.level, provider_ref: chosen.provider_ref,
        interval_days: Number(intervalDays || provider.interval_days),
        lines: lines.map((line) => ({ sku: line.sku || null, product_name: line.product_name, quantity: Number(line.quantity),
          unit_price: Number(line.unit_price), unit_cost: Number(line.unit_cost) })),
      }) });
      onSaved(id);
    } catch (reason) { setError((reason as Error).message); } finally { setBusy(false); }
  }
  return <Card className="grid gap-4"><h2>Registrar venta financiada</h2>
    <form className="grid gap-4" onSubmit={submit}>
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <label className="field-label">Financiadora<select className="field" value={providerId} onChange={(event) => { setProviderId(event.target.value); setTerms(emptyTerms); setIntervalDays(""); }}>
          {providers.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
        <label className="field-label">Cliente<input className="field" name="customer_name" required maxLength={200} /></label>
        <label className="field-label">Factura o nota (opcional)<input className="field" name="reference" maxLength={80} /></label>
        <label className="field-label">Fecha de la venta<input className="field" type="date" name="sale_date" required max={businessDate()} defaultValue={businessDate()} /></label>
        <label className="field-label">Días entre cuotas<input className="field" type="number" min="1" max="90" step="1" required value={intervalDays || (provider?.interval_days ?? "")} onChange={(event) => setIntervalDays(event.target.value)} /></label>
      </div>
      <fieldset className="grid gap-3 rounded-xl border border-line p-3">
        <legend className="px-2 font-semibold">Productos (precios y costos en USD)</legend>
        {lines.map((line, index) => <div key={index} className="grid items-end gap-2 sm:grid-cols-[1fr_2fr_repeat(3,7rem)_auto]">
          <label className="field-label text-xs">SKU<input className="field" value={line.sku} maxLength={80} onChange={(event) => update(index, "sku", event.target.value)} /></label>
          <label className="field-label text-xs">Producto<input className="field" required value={line.product_name} maxLength={200} onChange={(event) => update(index, "product_name", event.target.value)} /></label>
          <label className="field-label text-xs">Cantidad<input className="field" type="number" required min="0.0001" step="any" value={line.quantity} onChange={(event) => update(index, "quantity", event.target.value)} /></label>
          <label className="field-label text-xs">Precio unit.<input className="field" type="number" required min="0" step="0.01" value={line.unit_price} onChange={(event) => update(index, "unit_price", event.target.value)} /></label>
          <label className="field-label text-xs">Costo unit.<input className="field" type="number" required min="0" step="0.01" value={line.unit_cost} onChange={(event) => update(index, "unit_cost", event.target.value)} /></label>
          <Button variant="ghost" disabled={lines.length === 1} aria-label={`Quitar producto ${index + 1}`} onClick={() => setLines(lines.filter((_, position) => position !== index))}>Quitar</Button>
        </div>)}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <Button variant="outline" onClick={() => setLines([...lines, { ...emptyLine }])}>Agregar producto</Button>
          <p className="text-sm">Total {usd(total)} · Costo {usd(cost)} · Margen {usd(total - cost)}{provider?.commission_pct ? ` antes de comisión (${number(provider.commission_pct, 2)}%)` : ""}</p>
        </div>
      </fieldset>
      {provider && <FinancingTermsFields idPrefix="manual" provider={{ ...provider, interval_days: Number(intervalDays || provider.interval_days) }} total={total} rate={null} terms={terms} onChange={setTerms} />}
      {error && <p role="alert" className="notice-error">{error}</p>}
      <div className="flex justify-end gap-2"><Button variant="outline" onClick={onCancel}>Cancelar</Button>
        <Button type="submit" disabled={busy}>{busy ? "Guardando…" : "Guardar venta"}</Button></div>
    </form>
  </Card>;
}

type LevelRow = { name: string; pct: string; counts: string };
const levelRow = (level: Level): LevelRow => ({ name: level.name, pct: String(level.down_payment_pct), counts: level.installments.join(", ") });

function Providers({ providers, onSaved }: { providers: Provider[]; onSaved: () => void }) {
  const [editing, setEditing] = useState<Provider | null>(null);
  const [levels, setLevels] = useState<LevelRow[]>([]);
  const edit = (item: Provider | null) => { setEditing(item); setLevels((item?.levels ?? []).map(levelRow)); setNotice(undefined); };
  const [notice, setNotice] = useState<{ error: boolean; text: string }>();
  const [busy, setBusy] = useState(false);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const body = JSON.stringify({ name: form.get("name"), commission_pct: Number(form.get("commission_pct")),
      down_payment_pct: Number(form.get("down_payment_pct")), installments: Number(form.get("installments")), interval_days: Number(form.get("interval_days")),
      levels: levels.map((row) => ({ name: row.name.trim(), down_payment_pct: Number(row.pct),
        installments: row.counts.split(/[^0-9]+/).filter(Boolean).map(Number) })) });
    setBusy(true);
    try {
      await api(editing ? `/financiamiento/proveedores/${editing.id}` : "/financiamiento/proveedores", { method: editing ? "PUT" : "POST", body });
      edit(null); setNotice({ error: false, text: "Financiadora guardada." }); onSaved();
    } catch (reason) { setNotice({ error: true, text: (reason as Error).message }); } finally { setBusy(false); }
  }
  return <div className="grid gap-5 xl:grid-cols-[3fr_2fr]">
    <Card className="grid content-start gap-3"><h2>Financiadoras</h2>
      {providers.length ? <ul className="grid gap-2">{providers.map((item) => <li key={item.id}>
        <button type="button" onClick={() => edit(item)}
          className={cn("grid w-full gap-1 rounded-xl border border-line p-3 text-left hover:bg-canvas", editing?.id === item.id && "bg-brand-soft")}>
          <strong>{item.name}</strong>
          <small className="text-muted">Inicial {number(item.down_payment_pct, 2)}% · {item.installments} cuotas cada {item.interval_days} días · Comisión {number(item.commission_pct, 2)}%
            {item.levels.length ? ` · ${item.levels.length} niveles` : ""}</small>
        </button></li>)}</ul> : <p className="empty">Registra Cashea u otra app de financiamiento.</p>}
    </Card>
    <Card className="grid content-start gap-3"><h2>{editing ? `Editar ${editing.name}` : "Nueva financiadora"}</h2>
      <form key={editing?.id ?? "new"} className="grid gap-3" onSubmit={submit}>
        <label className="field-label">Nombre<input className="field" name="name" required minLength={2} maxLength={80} defaultValue={editing?.name} placeholder="Cashea" /></label>
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="field-label">Comisión (%)<input className="field" type="number" name="commission_pct" min="0" max="100" step="0.01" required defaultValue={editing?.commission_pct ?? 0} /></label>
          <label className="field-label">Inicial (%)<input className="field" type="number" name="down_payment_pct" min="0" max="100" step="0.01" required defaultValue={editing?.down_payment_pct ?? 40} /></label>
          <label className="field-label">Cuotas<input className="field" type="number" name="installments" min="1" max="24" required defaultValue={editing?.installments ?? 3} /></label>
          <label className="field-label">Días entre cuotas<input className="field" type="number" name="interval_days" min="1" max="90" required defaultValue={editing?.interval_days ?? 14} /></label>
        </div>
        <fieldset className="grid gap-2 rounded-xl border border-line p-3">
          <legend className="px-2 font-semibold">Niveles del cliente</legend>
          <p className="text-xs text-muted">Si la inicial y las cuotas dependen del nivel del cliente en la app (como en Cashea), regístralos aquí. Sin niveles se usan la inicial y las cuotas de arriba.</p>
          {levels.map((row, index) => <div key={index} className="grid items-end gap-2 sm:grid-cols-[2fr_6rem_8rem_auto]">
            <label className="field-label text-xs">Nivel<input className="field" required maxLength={60} value={row.name} onChange={(event) => setLevels(levels.map((item, at) => at === index ? { ...item, name: event.target.value } : item))} /></label>
            <label className="field-label text-xs">Inicial mín. (%)<input className="field" type="number" required min="0" max="100" step="0.01" value={row.pct} onChange={(event) => setLevels(levels.map((item, at) => at === index ? { ...item, pct: event.target.value } : item))} /></label>
            <label className="field-label text-xs">Cuotas posibles<input className="field" required pattern="[0-9]+([ ,;]+[0-9]+)*" title="Números separados por coma, por ejemplo 3, 6, 9, 12" placeholder="3, 6" value={row.counts}
              onChange={(event) => setLevels(levels.map((item, at) => at === index ? { ...item, counts: event.target.value } : item))} /></label>
            <Button variant="ghost" aria-label={`Quitar ${row.name || "nivel"}`} onClick={() => setLevels(levels.filter((_, at) => at !== index))}>Quitar</Button>
          </div>)}
          <div className="flex flex-wrap gap-2">
            <Button variant="outline" onClick={() => setLevels([...levels, { name: "", pct: "40", counts: "3" }])}>Agregar nivel</Button>
            <Button variant="outline" onClick={() => setLevels(casheaLevels.map(levelRow))}>Usar niveles de Cashea</Button></div>
          <p className="text-xs text-muted">Los niveles de Cashea vienen de su Club Cashea. Cashea los cambia con sus promociones: revísalos de vez en cuando.</p>
        </fieldset>
        {notice && <p role={notice.error ? "alert" : "status"} className={notice.error ? "notice-error" : "notice-ok"}>{notice.text}</p>}
        <div className="flex justify-end gap-2">{editing && <Button variant="outline" onClick={() => edit(null)}>Cancelar</Button>}
          <Button type="submit" disabled={busy}>{busy ? "Guardando…" : "Guardar"}</Button></div>
      </form>
    </Card>
  </div>;
}

function Rates() {
  const [rows, setRows] = useState<DataRow[]>();
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    api<DataRow[]>("/financiamiento/tasas?days=90", { signal: controller.signal }).then(setRows)
      .catch((reason: Error) => { if (!controller.signal.aborted) setError(reason.message); });
    return () => controller.abort();
  }, []);
  return <Card className="grid gap-3"><div><h2>Tasas de cambio</h2>
    <p className="text-sm text-muted">La tasa BCV se descarga de bcv.org.ve y la de Binance es la mediana de los anuncios de compra USDT/VES en Binance P2P. Se revisan cada hora.</p></div>
    {error ? <p role="alert" className="notice-error">{error}</p> : !rows ? <KortexSpinner label="Cargando tasas…" />
      : <DataTable rows={rows} initialRows={15} columns={[{ key: "date", label: "Fecha", display: "date" },
        { key: "bcv", label: "BCV (Bs/USD)", display: "number" }, { key: "binance", label: "Binance P2P (Bs/USDT)", display: "number" }]} />}
  </Card>;
}
