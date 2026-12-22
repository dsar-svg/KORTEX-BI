"use client";

import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { KortexSpinner } from "@/components/ui/kortex-spinner";
import { api } from "@/lib/api";
import { businessDate, cn, localDate, money, number } from "@/lib/utils";

type AvailableLine = { id: string; description: string; quantity: number; unit_price: number; returned: number; available: number };
type ReturnRow = { id: string; number: string; status: "confirmed" | "cancelled"; doc_date: string; total: number;
  credit_amount: number; refund_method: "credit" | "cash"; refund_amount: number; refund_currency: string | null; notes: string | null };
type ReturnsData = { invoice_id: string; total: number; igtf_applies: boolean; lines: AvailableLine[]; returns: ReturnRow[] };
type ReturnDetail = ReturnRow & { unapplied_credit: number; requires_regularization?: boolean; lines: { id: string; description: string; quantity: number; unit_price: number }[];
  allocations: { document_id: string; number: number; amount_usd: number }[] };
type OpenNote = { id: string; number: string; balance: number };
type Account = { id: string; name: string; currency: "USD" | "VES"; is_active: boolean };

export function ReturnsPanel({ doc, canViewMargins = true, onChanged }: {
  doc: { id: string; number: string; customer: { id: string }; exchange_rate: number; igtf_applies: boolean };
  canViewMargins?: boolean;
  onChanged: () => void;
}) {
  const [data, setData] = useState<ReturnsData>();
  const [openNotes, setOpenNotes] = useState<OpenNote[]>([]);
  const [creating, setCreating] = useState(false);
  const [detail, setDetail] = useState<ReturnDetail>();
  const [notice, setNotice] = useState<{ error: boolean; message: string }>();

  const load = useCallback(async (signal?: AbortSignal) => {
    const result = await api<ReturnsData>(`/facturacion/devoluciones/${doc.id}`, { signal });
    setData(result);
    return result;
  }, [doc.id]);

  const loadNotes = useCallback(async (signal?: AbortSignal) => {
    const summary = await api<{ invoices: (OpenNote & { customer_id: string })[] }>("/cxc/resumen", { signal });
    const mine = summary.invoices.filter((row) => row.customer_id === doc.customer.id);
    setOpenNotes(mine);
    return mine;
  }, [doc.customer.id]);

  useEffect(() => {
    const controller = new AbortController();
    load(controller.signal).catch((error: Error) => { if (!controller.signal.aborted) setNotice({ error: true, message: error.message }); });
    loadNotes(controller.signal).catch(() => undefined);
    return () => controller.abort();
  }, [load, loadNotes]);

  const invoiceOpen = openNotes.find((row) => row.id === doc.id)?.balance ?? 0;

  async function openDetail(id: string) {
    setNotice(undefined);
    try {
      setDetail(await api<ReturnDetail>(`/facturacion/devoluciones/detalle/${id}`));
    } catch (error) {
      setNotice({ error: true, message: (error as Error).message });
    }
  }

  async function refresh() {
    try {
      await Promise.all([load(), loadNotes()]);
    } catch {
      setNotice({ error: false, message: "Operación guardada, pero no se pudieron recargar los saldos. Vuelve a abrir la nota para verlos." });
    }
    setDetail(undefined);
    setCreating(false);
    onChanged();
  }

  if (!data) return <Card className="print:hidden"><KortexSpinner label="Cargando devoluciones…" /></Card>;

  return <Card className="grid gap-3 print:hidden" aria-label={`Devoluciones de ${doc.number}`}>
    <div className="flex flex-wrap items-center justify-between gap-2">
      <div><h3 className="font-semibold">Devoluciones y notas de crédito</h3>
        <p className="text-xs text-muted">Devuelve productos parcialmente sin anular la nota completa. El inventario vuelve y el saldo del cliente se ajusta.</p></div>
      <Button variant="outline" onClick={() => { setCreating((value) => !value); setDetail(undefined); }}>{creating ? "Cerrar formulario" : "Nueva devolución"}</Button>
    </div>
    {notice && <p role={notice.error ? "alert" : "status"} className={notice.error ? "notice-error" : "notice-ok"}>{notice.message}</p>}
    {creating && <NewReturnForm data={data} invoiceOpen={invoiceOpen} exchangeRate={doc.exchange_rate} igtf={doc.igtf_applies}
      canViewMargins={canViewMargins}
      onSaved={async (message) => { setNotice({ error: false, message }); await refresh(); }}
      onError={(message) => setNotice({ error: true, message })} />}
    {detail && <ReturnDetailView detail={detail} openNotes={openNotes.filter((row) => row.id !== doc.id)}
      onChanged={async (message) => { setNotice({ error: false, message }); await refresh(); }}
      onError={(message) => setNotice({ error: true, message })} />}
    {!data.returns.length ? <p className="text-sm text-muted">Sin devoluciones registradas.</p>
      : <ul className="grid gap-2">{data.returns.map((item) => <li key={item.id}
        className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-xl border border-line p-3 text-sm">
        <strong className={cn(item.status === "cancelled" && "line-through text-muted")}>{item.number}</strong>
        <span className="text-muted">{localDate(item.doc_date)}</span>
        <span className="tabular-nums font-medium">{money(item.total)}</span>
        <span className="text-xs text-muted">{item.refund_method === "cash"
          ? `Reembolso ${money(item.refund_amount, item.refund_currency ?? "USD")}`
          : item.credit_amount > 0 ? `Saldo a favor ${money(item.credit_amount)}` : "Reduce la deuda"}</span>
        {item.status === "cancelled" && <span className="text-xs text-muted">Anulada</span>}
        <span className="ml-auto flex gap-2">
          {item.status === "confirmed" && <Button variant="outline" className="px-2 text-xs" onClick={() => openDetail(item.id)}>
            {detail?.id === item.id ? "Cerrar detalle" : "Detalle / aplicar crédito"}</Button>}
          {item.status === "confirmed" && <Button variant="ghost" className="px-2 text-xs text-crimson" onClick={async () => {
            if (!confirm(`¿Anular ${item.number}? La mercancía vuelve a salir del inventario.`)) return;
            setNotice(undefined);
            try { await api(`/facturacion/devoluciones/${item.id}/anular`, { method: "POST" }); await refresh(); setNotice({ error: false, message: `${item.number} anulada. La mercancía salió del inventario.` }); }
            catch (error) { setNotice({ error: true, message: (error as Error).message }); }
          }}>Anular</Button>}
        </span>
      </li>)}</ul>}
  </Card>;
}

function NewReturnForm({ data, invoiceOpen, exchangeRate, igtf, canViewMargins, onSaved, onError }: {
  data: ReturnsData; invoiceOpen: number; exchangeRate: number; igtf: boolean; canViewMargins: boolean;
  onSaved: (message: string) => Promise<void>; onError: (message: string) => void;
}) {
  const [method, setMethod] = useState<"credit" | "cash">("credit");
  const [currency, setCurrency] = useState<"USD" | "VES">("USD");
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [rate, setRate] = useState(String(exchangeRate));
  const [attempt, setAttempt] = useState(() => crypto.randomUUID());
  const [busy, setBusy] = useState(false);
  const formRef = useRef<HTMLFormElement>(null);
  const [selectionVersion, setSelectionVersion] = useState(0);
  const [preview, setPreview] = useState<{ total: number; credit_amount: number } | null>(null);
  const [amount, setAmount] = useState("");
  const touchedAmount = useRef(false);  // lo que el cajero escribió a mano no se pisa con una respuesta tardía
  const previewRequest = useRef(0);
  const available = data.lines.filter((line) => line.available > 0);

  // El servidor calcula con su redondeo acumulado el total y el saldo a favor de lo marcado: la sugerencia
  // del reembolso siempre coincide con lo que create_return va a exigir, también en devoluciones parciales.
  useEffect(() => {
    setPreview(null);  // la selección cambió: no se muestran importes de otra selección mientras se consulta
    const form = formRef.current;
    if (!form) return;
    const formData = new FormData(form);
    const lines = data.lines
      .map((line) => ({ line, checked: formData.get(`use-${line.id}`) === "on", quantity: Number(formData.get(`qty-${line.id}`) || 0) }))
      .filter((item) => item.checked && item.quantity > 0)
      .map((item) => ({ source_line_id: item.line.id, quantity: String(item.quantity) }));
    if (!lines.length) { setAmount(""); return; }
    const controller = new AbortController();
    const timer = setTimeout(() => {
      const requestId = ++previewRequest.current;
      api<{ total: number; credit_amount: number }>("/facturacion/devoluciones/previsualizar", { method: "POST", signal: controller.signal,
        body: JSON.stringify({ invoice_id: data.invoice_id, lines }) })
        .then((result) => {
          if (requestId !== previewRequest.current) return;  // respuesta de una selección o moneda anterior
          setPreview(result);
          // Solo en USD hay equivalencia exacta; en VES el cajero escribe el monto y nunca se borra.
          if (currency === "USD" && !touchedAmount.current) setAmount(result.credit_amount > 0 ? result.credit_amount.toFixed(2) : "");
        })
        .catch(() => { if (!controller.signal.aborted && requestId === previewRequest.current) { setPreview(null); if (!touchedAmount.current) setAmount(""); } });
    }, 250);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [selectionVersion, data, currency]);

  useEffect(() => {
    if (method !== "cash") return;
    let active = true;
    api<{ accounts: Account[] }>("/tesoreria/cuentas").then((result) => { if (active) setAccounts(result.accounts.filter((item) => item.currency === currency && item.is_active)); }).catch(() => undefined);
    return () => { active = false; };
  }, [method, currency]);

  async function suggestRate() {
    if (currency !== "VES") return;
    try {
      const result = await api<{ bcv?: number | null }>("/facturacion/tasa");
      if (result.bcv) setRate(String(result.bcv));
    } catch { /* se escribe a mano */ }
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const lines = available
      .map((line) => ({ line, checked: form.get(`use-${line.id}`) === "on", quantity: Number(form.get(`qty-${line.id}`) || 0) }))
      .filter((item) => item.checked && item.quantity > 0)
      .map((item) => ({ source_line_id: item.line.id, quantity: String(item.quantity) }));
    if (!lines.length) { onError("Marca al menos un producto a devolver."); return; }
    setBusy(true);
    try {
      const result = await api<{ number: string }>("/facturacion/devoluciones", { method: "POST", body: JSON.stringify({
        invoice_id: data.invoice_id, doc_date: String(form.get("doc_date")), lines, refund_method: method,
        account_id: String(form.get("account_id") || "") || null, refund_currency: method === "cash" ? currency : null,
        refund_amount: method === "cash" ? amount : null,
        refund_rate: method === "cash" ? rate : null, notes: String(form.get("notes") || "") || null, attempt_id: attempt }) });
      setAttempt(crypto.randomUUID());  // el POST ya quedó confirmado: el formulario se cierra aunque falle la recarga
      await onSaved(`${result.number} registrada. El inventario y el saldo del cliente quedaron actualizados.`);
    } catch (error) {
      onError((error as Error).message);
    } finally {
      setBusy(false);
    }
  }

  if (!available.length) return <p className="text-sm text-muted">Toda la nota ya fue devuelta.</p>;
  return <form ref={formRef} className="grid gap-3 rounded-xl bg-canvas p-3" onSubmit={submit}
    onChange={(event) => { const name = (event.target as HTMLElement).getAttribute("name") ?? ""; if (name.startsWith("use-") || name.startsWith("qty-")) { touchedAmount.current = false; setAmount(""); setSelectionVersion((value) => value + 1); } }}>
    <div className="grid gap-2">{available.map((line) => <div key={line.id} className="grid grid-cols-[auto_1fr_auto] items-center gap-3 text-sm">
      <input type="checkbox" name={`use-${line.id}`} id={`use-${line.id}`} className="size-4" />
      <label htmlFor={`use-${line.id}`}>{line.description} <small className="block text-muted">devueltos {number(line.returned, 2)} de {number(line.quantity, 2)} · disponible {number(line.available, 2)}</small></label>
      <input type="number" name={`qty-${line.id}`} min="0.0001" max={line.available} step="0.0001" defaultValue={line.available} className="field w-28" aria-label={`Cantidad a devolver de ${line.description}`} />
    </div>)}</div>
    <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
      <label className="field-label">Fecha<input name="doc_date" type="date" defaultValue={businessDate()} max={businessDate()} required className="field" /></label>
      <label className="field-label">Destino del saldo<select name="method" className="field" value={method} onChange={(event) => setMethod(event.target.value as "credit" | "cash")}>
        <option value="credit">Saldo a favor (si hay sobrepago)</option>
        {canViewMargins && <option value="cash">Reembolsar dinero en caja</option>}</select></label>
      <label className="field-label xl:col-span-2">Motivo / notas<input name="notes" maxLength={1000} className="field" placeholder="Producto defectuoso, pedido de más…" /></label>
    </div>
    {method === "cash" && <div className="grid gap-3 sm:grid-cols-4">
      <label className="field-label">Moneda<select value={currency} className="field" onChange={(event) => { setCurrency(event.target.value as "USD" | "VES"); setAmount(""); touchedAmount.current = false; }}>
        <option value="USD">USD</option><option value="VES">VES</option></select></label>
      <label className="field-label">Monto del reembolso<input name="refund_amount" type="number" min="0.01" step="0.01" value={amount} onChange={(event) => { touchedAmount.current = true; setAmount(event.target.value); }} required className="field" /></label>
      <label className="field-label">Tasa (Bs/USD)<input type="number" min="0.000001" step="0.000001" value={rate} onChange={(event) => setRate(event.target.value)} onFocus={suggestRate} required className="field" /></label>
      <label className="field-label">Cuenta<select name="account_id" className="field"><option value="">Automática (si hay una sola)</option>
        {accounts.map((account) => <option key={account.id} value={account.id}>{account.name}</option>)}</select></label>
    </div>}
    {preview && <p className="text-xs text-muted" aria-live="polite">Esta devolución: {money(preview.total)}{preview.credit_amount > 0 ? ` · genera saldo a favor de ${money(preview.credit_amount)}` : " · reduce la deuda de la nota"}.</p>}
    {method === "cash" && invoiceOpen > 0 && <p className="text-xs text-muted">La nota aún tiene saldo abierto: el reembolso en caja solo se permite cuando la devolución deja saldo a favor. Si el cliente aún debe, usa «Saldo a favor».</p>}
    <div className="flex justify-end"><Button type="submit" disabled={busy}>{busy ? "Registrando…" : `Registrar devolución${igtf ? " (IGTF prorrateado)" : ""}`}</Button></div>
  </form>;
}

function ReturnDetailView({ detail, openNotes, onChanged, onError }: {
  detail: ReturnDetail; openNotes: OpenNote[];
  onChanged: (message: string) => Promise<void>; onError: (message: string) => void;
}) {
  const [applyAttempt, setApplyAttempt] = useState(() => crypto.randomUUID());
  async function apply(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    try {
      await api(`/facturacion/devoluciones/${detail.id}/aplicar`, { method: "POST", body: JSON.stringify({
        document_id: form.get("document_id"), amount_usd: String(form.get("amount_usd") || ""), attempt_id: applyAttempt }) });
      setApplyAttempt(crypto.randomUUID());
      await onChanged(`Crédito de ${detail.number} aplicado.`);
    } catch (error) { onError((error as Error).message); }
  }
  async function unapply() {
    try {
      await api(`/facturacion/devoluciones/${detail.id}/desaplicar`, { method: "POST" });
      await onChanged(`Aplicación de ${detail.number} revertida.`);
    } catch (error) { onError((error as Error).message); }
  }
  return <div className="grid gap-3 rounded-xl border border-primary/20 bg-brand-soft p-3 text-sm">
    <p><strong>{detail.number}</strong> · saldo a favor generado {money(detail.credit_amount)} · sin aplicar <strong>{money(detail.unapplied_credit)}</strong></p>
    {detail.requires_regularization && <p role="alert" className="text-xs font-semibold text-crimson">Las devoluciones de esta nota superan su total (registro de una versión anterior). Anula la nota de crédito que generó el exceso para volver a usar su saldo a favor.</p>}
    <ul className="grid gap-0.5 text-xs">{detail.lines.map((line) => <li key={line.id}>{line.description} × {number(line.quantity, 2)} a {money(line.unit_price)}</li>)}</ul>
    {detail.allocations.length > 0 && <p className="text-xs text-muted">Aplicado a: {detail.allocations.map((item) => `${item.number} (${money(item.amount_usd)})`).join(", ")}</p>}
    {detail.unapplied_credit > 0 && <form className="flex flex-wrap items-end gap-2" onSubmit={apply}>
      <label className="field-label">Aplicar a otra nota<select name="document_id" className="field" required>
        {openNotes.map((note) => <option key={note.id} value={note.id}>{note.number} · debe {money(note.balance)}</option>)}
        {!openNotes.length && <option value="">Sin otras notas abiertas</option>}</select></label>
      <label className="field-label">Monto USD<input name="amount_usd" type="number" min="0.01" step="0.01" max={detail.unapplied_credit} defaultValue={Math.min(detail.unapplied_credit, openNotes[0]?.balance ?? detail.unapplied_credit)} required className="field w-32" /></label>
      <Button type="submit" disabled={!openNotes.length}>Aplicar crédito</Button>
    </form>}
    {detail.allocations.length > 0 && <div><Button variant="ghost" className="px-2 text-xs" onClick={unapply}>Quitar aplicación</Button></div>}
  </div>;
}
