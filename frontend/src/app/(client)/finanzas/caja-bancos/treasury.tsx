"use client";

import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { KortexSpinner } from "@/components/ui/kortex-spinner";
import { SolarIcon } from "@/components/ui/solar-icon";
import { api } from "@/lib/api";
import { businessDate, cn, localDate, money as formatMoney, number } from "@/lib/utils";

function money(value: unknown, currency: string) {
  return formatMoney(value, currency).replace("VES", "Bs");
}

type Currency = "USD" | "VES";
type Account = { id: string; name: string; currency: Currency; kind: "cash" | "bank"; is_active: boolean; opening_balance: number; balance: number };
type Movement = { date: string; kind: "income" | "outcome"; label: string; detail: string; amount: number; balance: number };
type Closing = { id: string; date?: string; counted_amount: number; expected_amount?: number; expected_end?: number; difference: number; note: string | null; created_at: string; already_closed?: boolean };
type Expense = { id: string; number: string; account_id: string; account: string; spent_date: string; currency: Currency; amount: number;
  exchange_rate: number; amount_usd: number; category: string | null; description: string; is_cancelled: boolean; editable: boolean };

const kindLabels = { cash: "Caja de efectivo", bank: "Cuenta bancaria" } as const;
const today = businessDate();

function pickRate(rows: { date: string; bcv?: number | null }[], day: string): string {
    const valid = rows.filter((row) => row.bcv);
    const exact = valid.find((row) => row.date === day);
    if (exact) return String(exact.bcv);
    const past = valid.filter((row) => row.date <= day).sort((a, b) => b.date.localeCompare(a.date));
    return past.length ? String(past[0].bcv) : "";
}

export function TreasuryPage() {
  const [accounts, setAccounts] = useState<Account[]>();
  const [totals, setTotals] = useState<Record<string, number>>({});
  const [selected, setSelected] = useState<string>();
  const [closingTarget, setClosingTarget] = useState<string>();
  const [tick, setTick] = useState(0);  // las mutaciones de gastos recargan también el detalle abierto
  const [notice, setNotice] = useState<{ error: boolean; message: string }>();

  const load = useCallback(async (signal?: AbortSignal) => {
    const result = await api<{ accounts: Account[]; totals: Record<string, number> }>("/tesoreria/cuentas", { signal });
    setAccounts(result.accounts);
    setTotals(result.totals);
    return result.accounts;
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    load(controller.signal).catch((error: Error) => { if (!controller.signal.aborted) setNotice({ error: true, message: error.message }); });
    return () => controller.abort();
  }, [load]);

  const tills = accounts?.filter(account => account.kind === "cash" && account.is_active);
  const active = accounts?.find((account) => account.id === selected);

  return <main className="workspace grid gap-5">
    {notice && <p role="alert" className="notice-error">{notice.message}</p>}
    {accounts && <div className="flex flex-wrap items-center gap-3 text-sm text-muted" role="status">
      <SolarIcon name="wallet" size={18} className="text-primary" />
      <span>Disponible:</span>
      {Object.entries(totals).map(([currency, amount]) => <strong key={currency} className="text-ink">{money(amount, currency)}</strong>)}
      {!accounts.length && <span>Aún no hay cuentas. Crea la primera para empezar a registrar movimientos.</span>}
    </div>}
    {!!tills?.length && <section className="flex flex-wrap items-center gap-3" aria-label="Cierre del día">
      <h2 className="font-semibold">Cierre del día</h2>
      {tills.map(till => <Button key={till.id} variant="outline" onClick={() => {
        setSelected(till.id);
        setClosingTarget(till.id);
      }}>Cerrar {till.name}</Button>)}
    </section>}
    {!accounts && !notice && <KortexSpinner label="Abriendo caja y bancos…" />}
    {accounts && <section aria-label="Cuentas" className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
      {accounts.map((account) => <button key={account.id} type="button" onClick={() => { setClosingTarget(undefined); setSelected(account.id === selected ? undefined : account.id); }}
        aria-pressed={account.id === selected}
        className={cn("rounded-2xl border bg-white p-4 text-left shadow-sm transition hover:border-primary/40", account.id === selected ? "border-primary/50 ring-2 ring-primary/15" : "border-line")}>
        <div className="flex items-start justify-between gap-2">
          <div><h2 className="font-semibold">{account.name}</h2><p className="text-xs text-muted">{kindLabels[account.kind]}{!account.is_active && " · inactiva"}</p></div>
          <span className="rounded-full bg-brand-soft px-2 py-0.5 text-xs font-semibold text-primary">{account.currency === "VES" ? "Bs" : "USD"}</span>
        </div>
        <p className="mt-3 text-2xl font-bold tabular-nums">{money(account.balance, account.currency)}</p>
      </button>)}
      <NewAccountCard onCreated={(account) => { setSelected(account.id); load().catch(() => undefined); }} />
    </section>}
    {active && <AccountDetail key={active.id} account={active} tick={tick} focusClosing={closingTarget === active.id} onFocused={() => setClosingTarget(undefined)} onChanged={() => load().catch(() => undefined)} />}
    {accounts && <ExpensesPanel accounts={accounts.filter((account) => account.is_active)}
      onChanged={() => { load().catch(() => undefined); setTick((value) => value + 1); }} />}
  </main>;
}

function NewAccountCard({ onCreated }: { onCreated: (account: Account) => void }) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<{ error: boolean; message: string }>();

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;  // se captura antes del await: React lo deja sin efecto después
    const data = new FormData(form);
    setBusy(true);
    setNotice(undefined);
    try {
      const account = await api<Account>("/tesoreria/cuentas", { method: "POST", body: JSON.stringify({
        name: String(data.get("name") || ""), kind: data.get("kind"), currency: data.get("currency"),
        opening_balance: String(data.get("opening_balance") || "0") }) });
      setOpen(false);
      onCreated(account);
    } catch (error) {
      setNotice({ error: true, message: (error as Error).message });
    } finally {
      setBusy(false);
    }
  }

  if (!open) return <button type="button" onClick={() => setOpen(true)}
    className="grid min-h-32 place-items-center rounded-2xl border border-dashed border-line text-sm font-semibold text-muted transition hover:border-primary/50 hover:text-primary">
    + Nueva cuenta</button>;

  return <Card className="grid gap-3 p-4">
    <h2 className="font-semibold">Nueva cuenta</h2>
    <form className="grid gap-3" onSubmit={save}>
      <label className="field-label">Nombre<input name="name" required maxLength={80} className="field" placeholder="Caja USD, Banesco…" /></label>
      <div className="grid grid-cols-2 gap-3">
        <label className="field-label">Tipo<select name="kind" className="field"><option value="cash">Caja de efectivo</option><option value="bank">Cuenta bancaria</option></select></label>
        <label className="field-label">Moneda<select name="currency" className="field"><option value="USD">USD</option><option value="VES">Bs</option></select></label>
      </div>
      <label className="field-label">Saldo inicial<input name="opening_balance" type="number" min="0" step="0.01" defaultValue="0" className="field" /></label>
      {notice && <p role="alert" className="notice-error">{notice.message}</p>}
      <div className="flex gap-2 justify-self-end"><Button type="button" variant="ghost" onClick={() => setOpen(false)}>Cancelar</Button>
        <Button type="submit" disabled={busy}>{busy ? "Guardando…" : "Crear cuenta"}</Button></div>
    </form>
  </Card>;
}

function AccountDetail({ account, tick, onChanged, focusClosing, onFocused }: {
  account: Account; tick: number; onChanged: () => void; focusClosing: boolean; onFocused: () => void;
}) {
  const closingPanel = useRef<HTMLDivElement>(null);
  const [movements, setMovements] = useState<Movement[]>();
  const [balance, setBalance] = useState(account.balance);
  const [day, setDay] = useState(today);
  const [book, setBook] = useState<{ date: string; movements: Movement[]; expected_end: number; closing: Closing | null }>();
  const [counted, setCounted] = useState("");
  const [closings, setClosings] = useState<Closing[]>();
  const [notice, setNotice] = useState<{ error: boolean; message: string }>();

  useEffect(() => {
    if (!focusClosing || !movements || !book || !closingPanel.current) return;
    closingPanel.current.focus({ preventScroll: true });
    closingPanel.current.scrollIntoView({ block: "start" });
    onFocused();
  }, [focusClosing, movements, book, onFocused]);

  const loadMovements = useCallback((signal?: AbortSignal) =>
    api<{ movements: Movement[]; balance: number }>(`/tesoreria/cuentas/${account.id}/movimientos`, { signal })
      .then((result) => { setMovements(result.movements); setBalance(result.balance); }), [account.id]);

  const loadBook = useCallback((signal?: AbortSignal) =>
    api<{ date: string; movements: Movement[]; expected_end: number; closing: Closing | null }>(
      `/tesoreria/cierre?account_id=${account.id}&day=${day}`, { signal }).then(setBook), [account.id, day]);

  const loadClosings = useCallback((signal?: AbortSignal) =>
    api<{ closings: Closing[] }>(`/tesoreria/cierres?account_id=${account.id}`, { signal })
      .then((result) => setClosings(result.closings)), [account.id]);

  useEffect(() => {
    const controller = new AbortController();
    loadMovements(controller.signal).catch(() => undefined);
    return () => controller.abort();
  }, [loadMovements, tick]);

  useEffect(() => {
    const controller = new AbortController();
    if (account.kind === "cash") {
      setBook(undefined);  // no queda data de otro día visible mientras carga la nueva
      loadBook(controller.signal).catch(() => undefined);
      loadClosings(controller.signal).catch(() => undefined);
    }
    return () => controller.abort();
  }, [account.kind, loadBook, loadClosings, tick]);

  async function closeTill(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setNotice(undefined);
    try {
      const result = await api<Closing>("/tesoreria/cierre", { method: "POST", body: JSON.stringify({
        account_id: account.id, closing_date: day, counted_amount: Number(counted) }) });
      setCounted("");
      setNotice({ error: false, message: result.already_closed
        ? `Este día ya estaba cerrado en ${money(result.counted_amount, account.currency)} (diferencia ${money(result.difference, account.currency)}).`
        : `Cierre guardado: contado ${money(result.counted_amount, account.currency)} vs esperado ${money(result.expected_end, account.currency)} (diferencia ${money(result.difference, account.currency)}).` });
      await Promise.all([loadBook(), loadClosings(), loadMovements()]);
      onChanged();
    } catch (error) {
      setNotice({ error: true, message: (error as Error).message });
    }
  }

  return <section aria-label={`Detalle de ${account.name}`} className="grid gap-4">
    <Card className="grid gap-3 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div><h2 className="font-semibold">Movimientos de {account.name}</h2>
          <p className="text-xs text-muted">Saldo actual: <strong className="text-ink">{money(balance, account.currency)}</strong></p></div>
        <Button variant="ghost" className="px-2" aria-label="Actualizar" onClick={() => { loadMovements().catch(() => undefined); onChanged(); }}><SolarIcon name="refresh" /></Button>
      </div>
      {!movements ? <KortexSpinner label="Cargando movimientos…" /> : !movements.length
        ? <p className="text-sm text-muted">Sin movimientos todavía. Los cobros y pagos con esta cuenta aparecen solos.</p>
        : <div className="overflow-x-auto"><table className="data-table">
          <thead><tr><th>Fecha</th><th>Movimiento</th><th>Entra</th><th>Sale</th><th className="text-right">Saldo</th></tr></thead>
          <tbody>{movements.slice().reverse().map((event, index) => <tr key={`${event.date}-${event.label}-${index}`}>
            <td className="whitespace-nowrap">{localDate(event.date)}</td>
            <td><strong className="block text-xs">{event.label}</strong><small className="text-muted">{event.detail}</small></td>
            <td className="tabular-nums text-teal">{event.kind === "income" ? money(event.amount, account.currency) : ""}</td>
            <td className="tabular-nums text-crimson">{event.kind === "outcome" ? money(event.amount, account.currency) : ""}</td>
            <td className="text-right tabular-nums font-medium">{money(event.balance, account.currency)}</td>
          </tr>)}</tbody>
        </table></div>}
    </Card>

    {account.kind === "cash" && <div id="cierre-diario" ref={closingPanel} data-scroll-target tabIndex={-1} className="grid gap-4 xl:grid-cols-2">
      <Card className="grid gap-3 p-4">
        <div><h2 className="font-semibold">Cierre de caja</h2>
          <p className="text-xs text-muted">Cuadra el efectivo al final del día: lo esperado sale de los movimientos registrados.</p></div>
        <div className="flex flex-wrap items-end gap-3">
          <label className="field-label">Fecha<input type="date" value={day} max={today} onChange={(event) => setDay(event.target.value)} className="field" /></label>
          <Button variant="ghost" onClick={() => loadBook().catch(() => undefined)}>Recalcular</Button>
        </div>
        {!book ? <KortexSpinner label="Calculando…" /> : <>
          <p className="text-sm">Saldo esperado al cierre: <strong className="tabular-nums">{money(book.expected_end, account.currency)}</strong></p>
          {book.closing && <p className="text-sm" role="status">Este día ya está cerrado: esperado {money(book.closing.expected_amount ?? book.expected_end, account.currency)}
            · contado {money(book.closing.counted_amount, account.currency)}
            · diferencia {money(book.closing.difference, account.currency)}</p>}
          <form className="flex flex-wrap items-end gap-3" onSubmit={closeTill}>
            <label className="field-label">Efectivo contado<input type="number" min="0" step="0.01" value={counted} onChange={(event) => setCounted(event.target.value)}
              placeholder={number(book.expected_end, 2)} required className="field" /></label>
            <Button type="submit" disabled={!book || book.date !== day || book.closing !== null}>{book.closing ? "Día cerrado" : "Cerrar caja"}</Button>
          </form>
        </>}
      </Card>
      <Card className="grid gap-3 p-4">
        <h2 className="font-semibold">Cierres anteriores</h2>
        {!closings ? <KortexSpinner label="Cargando cierres…" /> : !closings.length
          ? <p className="text-sm text-muted">Todavía no hay cierres en esta caja.</p>
          : <ul className="grid gap-1 text-sm">{closings.map((closing) => <li key={closing.id} className="flex flex-wrap justify-between gap-2 border-b border-line/60 py-1.5">
            <span>{closing.date ? localDate(closing.date) : "—"}</span>
            <span className="tabular-nums">contado {money(closing.counted_amount, account.currency)}</span>
            <span className={cn("tabular-nums", Math.abs(closing.difference) < 0.005 ? "text-teal" : "text-crimson")}>diferencia {money(closing.difference, account.currency)}</span>
          </li>)}</ul>}
      </Card>
    </div>}
    {notice && <p role={notice.error ? "alert" : "status"} className={notice.error ? "notice-error" : "notice-ok"}>{notice.message}</p>}
  </section>;
}

function ExpensesPanel({ accounts, onChanged }: { accounts: Account[]; onChanged: () => void }) {
  const [expenses, setExpenses] = useState<Expense[]>();
  const [notice, setNotice] = useState<{ error: boolean; message: string }>();
  const [busy, setBusy] = useState(false);
  const [rate, setRate] = useState("1");
  const [currency, setCurrency] = useState<Currency>("USD");
  const [spent, setSpent] = useState(today);
  const [rateRows, setRateRows] = useState<{ date: string; bcv?: number | null }[]>([]);
  const [attempt, setAttempt] = useState(() => crypto.randomUUID());  // se conserva tras un error: el reintento no duplica
  const rateSeq = useRef(0);  // invalida respuestas de tasas que llegan tarde

  const load = useCallback((signal?: AbortSignal) =>
    api<{ expenses: Expense[] }>("/tesoreria/gastos", { signal }).then((result) => setExpenses(result.expenses)), []);

  useEffect(() => {
    const controller = new AbortController();
    load(controller.signal).catch((error: Error) => { if (!controller.signal.aborted) setNotice({ error: true, message: error.message }); });
    return () => controller.abort();
  }, [load]);

  const loadRates = useCallback(async () => {
    try {
      const rows = await api<{ date: string; bcv?: number | null }[]>("/financiamiento/tasas?days=10");
      setRateRows(rows);
      return rows;
    } catch {
      return [];  // sin tasa publicada se escribe a mano
    }
  }, []);

  function changeCurrency(value: Currency) {
    setCurrency(value);
    const seq = ++rateSeq.current;
    if (value !== "VES") { setRate("1"); return; }
    const found = pickRate(rateRows, spent);
    if (found) { setRate(found); return; }
    setRate("");
    loadRates().then((rows) => {
      if (seq !== rateSeq.current) return;  // llegó tarde: la fecha o la moneda ya cambiaron
      const picked = pickRate(rows, spent);
      if (picked) setRate(picked);
    }).catch(() => undefined);
  }

  function changeSpent(value: string) {
    setSpent(value);
    rateSeq.current += 1;
    if (currency !== "VES") return;
    const found = pickRate(rateRows, value);
    setRate(found);  // vacío si la fecha no tiene tasa: se escribe a mano
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;  // se captura antes del await: React lo deja sin efecto después
    const data = new FormData(form);
    setBusy(true);
    setNotice(undefined);
    try {
      await api("/tesoreria/gastos", { method: "POST", body: JSON.stringify({
        account_id: data.get("account_id"), spent_date: data.get("spent_date"), currency: data.get("currency"),
        amount: String(data.get("amount") || ""), exchange_rate: rate,
        category: String(data.get("category") || "") || null, description: String(data.get("description") || ""),
        attempt_id: attempt }) });
      form.reset();
      setSpent(today);
      setRate(currency === "VES" ? "" : "1");
      setAttempt(crypto.randomUUID());  // éxito: el próximo envío es un gasto nuevo
      setNotice({ error: false, message: "Gasto registrado." });
      await load();
      onChanged();
    } catch (error) {
      setNotice({ error: true, message: (error as Error).message });  // el intento se conserva para reintentar sin duplicar
    } finally {
      setBusy(false);
    }
  }

  async function cancel(expense: Expense) {
    setNotice(undefined);
    try {
      await api(`/tesoreria/gastos/${expense.id}/anular`, { method: "POST" });
      setNotice({ error: false, message: `${expense.number} anulado.` });
      await load();
      onChanged();
    } catch (error) {
      setNotice({ error: true, message: (error as Error).message });
    }
  }

  return <Card className="grid gap-3 p-4" aria-label="Gastos">
    <div><h2 className="font-semibold">Gastos</h2>
      <p className="text-xs text-muted">Salidas de dinero que no son pagos a proveedores: salen de la cuenta que elijas.</p></div>
    <form className="grid gap-3 sm:grid-cols-2 xl:grid-cols-6" onSubmit={save}>
      <label className="field-label">Moneda<select name="currency" className="field" value={currency} onChange={(event) => changeCurrency(event.target.value as Currency)}>
        <option value="USD">USD</option><option value="VES">Bs</option></select></label>
      <label className="field-label">Cuenta<select name="account_id" required className="field">
        {accounts.filter((account) => account.currency === currency).map((account) => <option key={account.id} value={account.id}>{account.name}</option>)}
        {!accounts.some((account) => account.currency === currency) && <option value="">Sin cuentas en {currency === "VES" ? "Bs" : currency}</option>}</select></label>
      <label className="field-label">Fecha<input name="spent_date" type="date" value={spent} max={today} required className="field"
        onChange={(event) => changeSpent(event.target.value)} /></label>
      <label className="field-label">Monto<input name="amount" type="number" min="0.01" step="0.01" required className="field" /></label>
      <label className="field-label">Tasa (Bs/USD)<input name="exchange_rate" type="number" min="0.000001" step="0.000001" value={rate} onChange={(event) => setRate(event.target.value)} required className="field" /></label>
      <label className="field-label">Categoría<input name="category" maxLength={80} className="field" placeholder="Local, servicios…" /></label>
      <label className="field-label xl:col-span-4">Descripción<input name="description" required maxLength={300} className="field" /></label>
      <div className="flex items-end"><Button type="submit" className="w-full" disabled={busy || !accounts.length}>{busy ? "Guardando…" : "Registrar gasto"}</Button></div>
    </form>
    {notice && <p role={notice.error ? "alert" : "status"} className={notice.error ? "notice-error" : "notice-ok"}>{notice.message}</p>}
    {!expenses ? <KortexSpinner label="Cargando gastos…" /> : !expenses.length
      ? <p className="text-sm text-muted">Sin gastos en los últimos 90 días.</p>
      : <ul className="grid gap-1 text-sm">{expenses.map((expense) => <li key={expense.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-line/60 py-1.5">
        <span className="text-muted">{localDate(expense.spent_date)}</span>
        <strong className={cn(expense.is_cancelled && "line-through")}>{expense.number}</strong>
        <span className="min-w-40 flex-1 text-muted">{expense.account} · {expense.category ?? "Sin categoría"} · {expense.description}</span>
        <span className={cn("tabular-nums", expense.is_cancelled && "line-through")}>{money(expense.amount, expense.currency)}</span>
        {!expense.is_cancelled && expense.editable && <Button variant="ghost" className="px-2 text-crimson" onClick={() => { if (confirm(`¿Anular el gasto ${expense.number} por ${money(expense.amount, expense.currency)}?`)) cancel(expense); }}>Anular</Button>}
        {expense.is_cancelled && <span className="text-xs text-crimson">Anulado</span>}
      </li>)}</ul>}
  </Card>;
}
