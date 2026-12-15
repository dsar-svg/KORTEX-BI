"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { useSession } from "@/components/layout/session";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { DocumentActions } from "@/components/ui/document-actions";
import { KortexSpinner } from "@/components/ui/kortex-spinner";
import { ApiError, api } from "@/lib/api";
import { businessDate, localDate, money, number } from "@/lib/utils";

type Option = { id: string; name: string };
type Quota = { customer_name: string; reference: string | null; number: number; amount_usd: number };
type Pending = Quota & { id: string; due_date: string };
type Amounts = {
  received_bs: number; gross_bs?: number; bcv_rate?: number; difference_bs?: number;
  difference_pct?: number; expected_commission_bs?: number; surplus_bs?: number;
};
type Deposit = Amounts & {
  id: string; number: number; provider: string; account: string; deposit_date: string; is_cancelled: boolean;
};
type Detail = Deposit & {
  reference: string | null; notes: string | null; created_by: string | null;
  cancelled_by: string | null; cancelled_at: string | null; cancellation_reason: string | null;
  installments: (Quota & { gross_bs?: number; withheld_bs?: number })[];
};

export const depositLabel = (value: number) => `LIQ-${String(value).padStart(5, "0")}`;
const bs = (value?: number) => value == null ? "—" : `Bs ${number(value, 2)}`;

function useFullView() {
  const user = useSession();
  return user.role !== "sales_rep" && user.can_view_margins && user.modules.includes("finanzas");
}

// Una respuesta anterior nunca habilita guardar otra combinación de cuotas, fecha o monto.
function useDepositData<T>(path: string, body?: string) {
  const [attempt, setAttempt] = useState(0);
  const key = JSON.stringify([path, body, attempt]);
  const [result, setResult] = useState<{ key: string; data?: T; error?: string; conflict?: boolean }>();
  useEffect(() => {
    if (!path) return;
    const controller = new AbortController();
    const { signal } = controller;
    const load = () => api<T>(path, { signal, method: body ? "POST" : "GET", body })
      .then(data => { if (!signal.aborted) setResult({ key, data }); })
      .catch((error: Error) => { if (!signal.aborted) setResult({ key, error: error.message, conflict: error instanceof ApiError && error.status === 409 }); });
    const timer = window.setTimeout(load, body ? 300 : 0);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [path, body, key]);
  const current = result?.key === key ? result : undefined;
  return { data: current?.data, conflict: current?.conflict ? key : "", retry: () => setAttempt(value => value + 1), status: !path || current?.data ? null : current?.error
    ? <div role="alert" className="notice-error">{current.error} <Button variant="outline" onClick={() => setAttempt(attempt + 1)}>Reintentar</Button></div>
    : <KortexSpinner label={body ? "Calculando el depósito…" : "Cargando…"} /> };
}

function totals(data: Amounts, usd: number, full: boolean) {
  const rows = [{ label: "Total en USD", value: money(usd) }, { label: "Recibido", value: bs(data.received_bs) }];
  if (!full) return rows;
  const { gross_bs: gross, difference_bs: difference, expected_commission_bs: expected } = data;
  if (data.bcv_rate != null) rows.push({ label: "Tasa BCV", value: number(data.bcv_rate, 4) });
  if (gross != null) rows.push({ label: "Bruto esperado", value: bs(gross) });
  if (difference != null) rows.push({ label: "Diferencia · retención estimada", value: bs(difference) +
    (gross ? ` (${number(100 * difference / gross, 2)} %)` : "") });
  if (expected != null) rows.push({ label: "Comisión configurada", value: bs(expected) +
    (gross ? ` (${number(100 * expected / gross, 2)} %)` : "") });
  if (data.surplus_bs && data.surplus_bs > 0) rows.push({ label: "Sobrante", value: bs(data.surplus_bs) });
  return rows;
}

function Breakdown({ rows }: { rows: ReturnType<typeof totals> }) {
  return <dl className="grid grid-cols-1 gap-3 rounded-xl bg-canvas p-3 text-sm sm:grid-cols-2 xl:grid-cols-3">
    {rows.map(row => <div key={row.label}><dt className="text-muted">{row.label}</dt>
      <dd className="font-semibold tabular-nums">{row.value}</dd></div>)}
  </dl>;
}

function warning({ difference_bs, gross_bs, expected_commission_bs }: Amounts) {
  if (difference_bs == null) return;
  if (difference_bs < 0) return "Llegó más de lo esperado. Revisa la tasa y el monto recibido. El sobrante no aumenta el margen.";
  if (gross_bs && expected_commission_bs != null &&
    Math.round(difference_bs * 100) - Math.round(expected_commission_bs * 100) > Math.round(gross_bs * 100) * 0.02)
    return "La retención estimada supera la comisión configurada en más de 2 puntos porcentuales. Revisa si hubo otros cargos.";
}

export function DepositForm({ providerId, preselected, onSaved, onClose }: {
  providerId?: string; preselected?: string[]; onSaved: (id: string) => void; onClose: () => void;
}) {
  const full = useFullView();
  const [provider, setProvider] = useState(providerId ?? "");
  const [picked, setPicked] = useState(new Set(preselected));
  const [date, setDate] = useState(businessDate);
  const [amount, setAmount] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const options = useDepositData<{ providers: Option[]; accounts: Option[] }>("/depositos/opciones");
  const pending = useDepositData<Pending[]>(provider ? `/depositos/cuotas?provider_id=${encodeURIComponent(provider)}` : "");
  const rows = pending.data ?? [];
  const chosen = rows.filter(row => picked.has(row.id));
  const total = chosen.reduce((sum, row) => sum + Number(row.amount_usd), 0);
  const payload = { provider_id: provider, deposit_date: date, amount_bs: Number(amount), installment_ids: chosen.map(row => row.id) };
  const ready = chosen.length > 0 && date && Number(amount) > 0;
  const preview = useDepositData<Amounts & { total_usd: number }>(ready ? "/depositos/vista-previa" : "", JSON.stringify(payload));
  const alert = full && preview.data && warning(preview.data);
  // Si otra persona tomó una cuota (409), la lista de cuotas pendientes se recarga.
  const reloadPending = pending.retry;
  // Una sola recarga por respuesta 409: un 422 (sin tasa, fecha inválida) no recarga y no entra en bucle.
  const reloadedFor = useRef("");
  useEffect(() => {
    if (!preview.conflict || reloadedFor.current === preview.conflict) return;
    reloadedFor.current = preview.conflict;
    reloadPending();
  }, [preview.conflict]);  // eslint-disable-line react-hooks/exhaustive-deps

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!preview.data || busy) return;
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError("");
    try {
      const result = await api<{ id: string }>("/depositos", { method: "POST", body: JSON.stringify({
        ...payload, account_id: form.get("account"), reference: String(form.get("reference")).trim() || null,
        notes: String(form.get("notes")).trim() || null,
      }) });
      onSaved(result.id);
    } catch (reason) {
      setError((reason as Error).message); setBusy(false);
      if (reason instanceof ApiError && reason.status === 409) pending.retry();
    }
  }

  return <Card className="grid min-w-0 grid-cols-1 gap-4">
    <div className="flex flex-wrap items-center justify-between gap-2"><h2>Depósito de financiadora</h2>
      <Button variant="outline" disabled={busy} onClick={onClose}>Cerrar</Button></div>
    {options.status}
    {options.data && <form onSubmit={submit}>
      <fieldset disabled={busy} className="grid min-w-0 grid-cols-1 gap-4">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
          <label className="field-label min-w-0">Financiadora
            <select required className="field min-w-0 max-w-full" value={provider} onChange={event => {
              setProvider(event.target.value); setPicked(new Set()); setError("");
            }}>
              <option value="">{options.data.providers.length ? "Elige la financiadora" : "No hay financiadoras"}</option>
              {options.data.providers.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
            </select></label>
          <label className="field-label">Fecha del depósito<input required className="field min-w-0" type="date" max={businessDate()}
            value={date} onChange={event => setDate(event.target.value)} /></label>
          <label className="field-label min-w-0 grid-cols-1">Cuenta en Bs<select className="field min-w-0" name="account" required defaultValue="">
            <option value="">{options.data.accounts.length ? "Elige la cuenta" : "No hay cuentas en Bs"}</option>
            {options.data.accounts.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
          </select></label>
          <label className="field-label">Monto recibido en Bs<input required className="field" type="number" inputMode="decimal"
            min="0.01" step="0.01" value={amount} onChange={event => setAmount(event.target.value)} /></label>
          <label className="field-label">Referencia<input className="field" name="reference" maxLength={80} /></label>
          <label className="field-label">Nota<input className="field" name="notes" maxLength={500} /></label>
        </div>
        {pending.status}
        {pending.data && picked.size > chosen.length && <p role="alert" className="notice-error">Hay cuotas que ya no están pendientes. Revisa la selección.</p>}
        {pending.data && !rows.length && <p className="empty">Esta financiadora no tiene cuotas pendientes.</p>}
        {rows.length > 0 && <>
          <label className="flex items-center gap-2 text-sm font-semibold"><input type="checkbox" className="size-5"
            checked={chosen.length === rows.length} onChange={event => setPicked(new Set(event.target.checked ? rows.map(row => row.id) : []))} />
            Elegir todas las cuotas ({rows.length})</label>
          <div className="max-h-72 divide-y divide-line overflow-y-auto rounded-xl border border-line">
            {rows.map(row => <label key={row.id} className="flex cursor-pointer items-center gap-3 p-3 text-sm has-checked:bg-brand-soft">
              <input type="checkbox" className="size-5 shrink-0" checked={picked.has(row.id)} onChange={event => {
                const next = new Set(picked);
                if (event.target.checked) next.add(row.id); else next.delete(row.id);
                setPicked(next);
              }} />
              <span className="min-w-0 flex-1 break-words">{row.customer_name}
                <small className="block text-muted">{row.reference && `${row.reference} · `}Cuota {row.number} · Vence {localDate(row.due_date)}</small></span>
              <span className="font-semibold">{money(row.amount_usd)}</span>
            </label>)}
          </div>
          <p className="font-semibold" aria-live="polite">{chosen.length} de {rows.length} cuotas · {money(total)}</p>
        </>}
        {preview.status}
        {preview.data && <Breakdown rows={totals(preview.data, preview.data.total_usd ?? total, full)} />}
        {alert && <p role="alert" className="notice-error">{alert}</p>}
        {error && <p role="alert" className="notice-error">{error}</p>}
        <Button className="justify-self-start" type="submit" disabled={!preview.data || busy}>{busy ? "Guardando…" : "Registrar depósito"}</Button>
      </fieldset>
    </form>}
  </Card>;
}

export function DepositList({ onOpen }: { onOpen: (id: string) => void }) {
  const full = useFullView();
  const list = useDepositData<(Deposit & { installments: number })[]>("/depositos");
  return <Card className="grid min-w-0 grid-cols-1 gap-3">
    <h2>Depósitos de financiadoras</h2>
    {list.status}
    {list.data && (list.data.length ? <div className="overflow-x-auto"><table className="data-table">
      <thead><tr><th>Número</th><th>Fecha</th><th>Financiadora</th><th>Cuenta</th><th>Cuotas</th>
        {full && <th className="text-right">Bruto</th>}<th className="text-right">Recibido</th>
        {full && <th className="text-right">Diferencia</th>}<th>Estado</th></tr></thead>
      <tbody>{list.data.map(row => <tr key={row.id}>
        <td><button type="button" className="font-semibold whitespace-nowrap text-primary hover:underline"
          onClick={() => onOpen(row.id)}>{depositLabel(row.number)}</button></td>
        <td className="whitespace-nowrap">{localDate(row.deposit_date)}</td><td>{row.provider}</td><td>{row.account}</td><td>{row.installments}</td>
        {full && <td className="text-right whitespace-nowrap">{bs(row.gross_bs)}</td>}
        <td className="text-right whitespace-nowrap">{bs(row.received_bs)}</td>
        {full && <td className="text-right whitespace-nowrap">{bs(row.difference_bs)}</td>}
        <td className={row.is_cancelled ? "text-crimson" : "text-primary"}>{row.is_cancelled ? "Anulado" : "Vigente"}</td>
      </tr>)}</tbody>
    </table></div> : <p className="empty">Todavía no hay depósitos de financiadoras.</p>)}
  </Card>;
}

export function DepositDetail({ id, onClose, onCancelled }: { id: string; onClose: () => void; onCancelled: () => void }) {
  const { tenant } = useSession();
  const full = useFullView();
  const { data, status } = useDepositData<Detail>(`/depositos/${id}`);
  const [cancelling, setCancelling] = useState(false);
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function cancel(event: FormEvent) {
    event.preventDefault();
    if (busy || !reason.trim()) return;
    setBusy(true);
    setError("");
    try {
      await api(`/depositos/${id}/anular`, { method: "POST", body: JSON.stringify({ reason: reason.trim() }) });
      onCancelled();
    } catch (failure) { setError((failure as Error).message); setBusy(false); }
  }

  const close = <Button variant="outline" disabled={busy} onClick={onClose}>Cerrar</Button>;
  if (!data) return <Card>{status}{close}</Card>;
  const label = depositLabel(data.number);
  const summary = totals(data, data.installments.reduce((sum, row) => sum + Number(row.amount_usd), 0), full);
  const columns = [{ label: "Cliente", width: 2 }, { label: "Referencia" }, { label: "Cuota" }, { label: "USD", align: "right" as const },
    ...(full ? ["Bruto", "Retención estimada", "Neto"].map(label => ({ label, align: "right" as const })) : [])];
  const rows = data.installments.map(row => [row.customer_name, row.reference || "—", String(row.number), money(row.amount_usd),
    ...(full ? [bs(row.gross_bs), bs(row.withheld_bs),
      bs(row.gross_bs != null && row.withheld_bs != null ? row.gross_bs - row.withheld_bs : undefined)] : [])]);
  const cancellation = data.is_cancelled ? ["Anulado", data.cancelled_at && new Date(data.cancelled_at).toLocaleString("es-VE"),
    data.cancelled_by, data.cancellation_reason].filter(Boolean).join(" · ") : "";
  const info = [data.account, data.reference && `Ref. ${data.reference}`, data.created_by && `Registrado por ${data.created_by}`].filter(Boolean).join(" · ");

  return <Card className="grid min-w-0 grid-cols-1 gap-4 break-words">
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div className="min-w-0"><h2>{label} · {data.provider}</h2>
        <p className="text-sm text-muted">{localDate(data.deposit_date)} · {info}</p></div>
      <div className="flex flex-wrap gap-2">
        <DocumentActions filename={label} doc={() => ({
          title: "Depósito de financiadora", company: tenant?.company_name ?? "", number: label,
          date: localDate(data.deposit_date), badge: data.is_cancelled ? "Anulado" : undefined,
          blocks: [{ label: "Financiadora", lines: [data.provider] }, { label: "Depósito", lines: [info] }],
          columns, rows, totals: summary, notes: [data.notes, cancellation].filter(Boolean).join("\n") || undefined,
        })} />
        {!data.is_cancelled && !cancelling && <Button variant="ghost" onClick={() => setCancelling(true)}>Anular depósito</Button>}
        {close}
      </div>
    </div>
    {data.notes && <p className="text-sm">{data.notes}</p>}
    {cancellation && <p className="notice-error">{cancellation}</p>}
    {cancelling && <form className="grid gap-3 rounded-xl border border-line p-3" onSubmit={cancel}>
      <p>Al anular {label}, sus cuotas volverán a estar por cobrar y se retirará el ingreso de Caja y bancos.</p>
      <label className="field-label">Motivo de anulación
        <input className="field" required maxLength={500} disabled={busy} value={reason} onChange={event => setReason(event.target.value)} /></label>
      {error && <p className="notice-error" role="alert">{error}</p>}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" disabled={busy || !reason.trim()}>{busy ? "Anulando…" : "Confirmar anulación"}</Button>
        <Button variant="outline" disabled={busy} onClick={() => { setCancelling(false); setError(""); }}>Volver</Button>
      </div>
    </form>}
    <Breakdown rows={summary} />
    <div className="overflow-x-auto"><table className="data-table">
      <thead><tr>{columns.map(column => <th key={column.label} className={column.align === "right" ? "text-right" : ""}>{column.label}</th>)}</tr></thead>
      <tbody>{rows.map((row, index) => <tr key={index}>{row.map((cell, i) =>
        <td key={columns[i].label} className={columns[i].align === "right" ? "text-right whitespace-nowrap" : ""}>{cell}</td>)}</tr>)}</tbody>
    </table></div>
  </Card>;
}
