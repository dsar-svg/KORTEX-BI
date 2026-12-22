"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { Metric } from "@/components/kpi-cards/metric";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { KortexSpinner } from "@/components/ui/kortex-spinner";
import { SolarIcon } from "@/components/ui/solar-icon";
import { api, commissionsPath } from "@/lib/api";
import { businessDate, cn, localDate, money, number } from "@/lib/utils";

type Rule = { id?: string; min_margin_pct: number; commission_pct: number };
type Plan = { id: string; salesperson: string; valid_from: string; rules: Rule[] };
type Entry = {
  date: string; kind: "sale" | "return" | "sale_cancellation" | "return_cancellation"; number: string; source_number: string | null; document_id: string;
  salesperson: string; product_id: string; sku: string; product: string; quantity: number; net: number; profit: number;
  margin_pct: number; commission_pct: number; commission: number; has_plan: boolean;
};
type SellerTotal = { salesperson: string; net: number; profit: number; commission: number; lines: number; documents: number; has_plan: boolean };
type Calculation = { start: string; end: string; salesperson: string | null; sellers: SellerTotal[]; entries: Entry[];
  totals: { net: number; profit: number; commission: number; sellers: number } };
type DraftRule = { min: string; commission: string };

const today = businessDate();
const firstOfMonth = `${today.slice(0, 7)}-01`;
const initialRules: DraftRule[] = [{ min: "0", commission: "2" }, { min: "20", commission: "5" }, { min: "30", commission: "8" }];
const pct = (value: number) => `${number(value, 3)} %`;

export function CommissionsPage({ view }: { view: "calculo" | "tabulador" }) {
  return view === "calculo" ? <CalculationView /> : <RuleBookView />;
}

function CalculationView() {
  const [start, setStart] = useState(firstOfMonth);
  const [end, setEnd] = useState(today);
  const [salesperson, setSalesperson] = useState("");
  const [salespeople, setSalespeople] = useState<string[]>([]);
  const [storedData, setStoredData] = useState<Calculation>();
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const requestSequence = useRef(0);
  const activeRequest = useRef<AbortController | null>(null);

  const load = useCallback(async () => {
    const sequence = ++requestSequence.current;
    activeRequest.current?.abort();
    const controller = new AbortController();
    activeRequest.current = controller;
    setLoading(true); setError(""); setStoredData(undefined);
    const params = new URLSearchParams({ start, end });
    if (salesperson) params.set("salesperson", salesperson);
    try {
      const result = await api<Calculation>(`/comisiones/calculo?${params}`, { signal: controller.signal });
      if (sequence === requestSequence.current) setStoredData(result);
    } catch (reason) {
      if (!controller.signal.aborted && sequence === requestSequence.current) setError((reason as Error).message);
    } finally {
      if (!controller.signal.aborted && sequence === requestSequence.current) setLoading(false);
    }
  }, [start, end, salesperson]);

  useEffect(() => {
    const timer = window.setTimeout(load, 150);
    return () => { activeRequest.current?.abort(); window.clearTimeout(timer); };
  }, [load]);
  useEffect(() => {
    const controller = new AbortController();
    api<string[]>("/facturacion/vendedores", { signal: controller.signal }).then(setSalespeople).catch(() => undefined);
    return () => controller.abort();
  }, []);
  const data = storedData?.start === start && storedData.end === end && (storedData.salesperson ?? "") === salesperson ? storedData : undefined;

  return <main className="workspace grid gap-5">
    <section className="grid gap-3 rounded-2xl border border-primary/15 bg-brand-soft/45 p-4 sm:grid-cols-[1fr_auto] sm:items-end">
      <form className="flex flex-wrap items-end gap-3" onSubmit={(event) => { event.preventDefault(); load(); }}>
        <label className="field-label">Desde<input className="field bg-white" type="date" required max={end} value={start} onChange={(event) => setStart(event.target.value)} /></label>
        <label className="field-label">Hasta<input className="field bg-white" type="date" required min={start} max={today} value={end} onChange={(event) => setEnd(event.target.value)} /></label>
        <label className="field-label">Vendedor<select className="field min-w-44 bg-white" value={salesperson} onChange={(event) => setSalesperson(event.target.value)}>
          <option value="">Todos los vendedores</option>{salespeople.map((name) => <option key={name}>{name}</option>)}</select></label>
        <Button type="submit" disabled={loading}>Calcular</Button>
      </form>
      <Link href={`${commissionsPath}/tabulador`} className="text-sm font-semibold text-primary hover:underline">Gestionar tabulador →</Link>
    </section>
    {error && <div role="alert" className="notice-error flex flex-wrap items-center justify-between gap-3">{error}<Button variant="outline" onClick={() => load()}>Reintentar</Button></div>}
    {!data && !error ? <KortexSpinner label="Calculando márgenes y comisiones…" /> : data && <>
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Metric label="Comisión del período" value={money(data.totals.commission)} detail="Neta de devoluciones y anulaciones" icon="wallet-money" tone="teal" />
        <Metric label="Venta neta" value={money(data.totals.net)} detail="Sin IVA ni IGTF" icon="graph-up" />
        <Metric label="Utilidad de productos" value={money(data.totals.profit)} detail="Venta neta menos costo real" icon="chart-square" />
        <Metric label="Vendedores" value={String(data.totals.sellers)} detail="Con movimientos en el período" icon="users-group-rounded" tone="amber" />
      </div>
      <Card className="grid gap-3">
        <div><h2>Resumen por vendedor</h2><p className="text-sm text-muted">La venta y la utilidad incluyen devoluciones, anulaciones y sus reversos.</p></div>
        {data.sellers.length ? <div className="overflow-x-auto"><table className="data-table">
          <thead><tr><th>Vendedor</th><th className="text-right">Notas vendidas</th><th className="text-right">Venta neta</th><th className="text-right">Utilidad</th><th className="text-right">Comisión</th></tr></thead>
          <tbody>{data.sellers.map((row) => <tr key={row.salesperson}>
            <td><strong>{row.salesperson}</strong>{!row.has_plan && <small className="block text-amber-700">Sin tabulador vigente</small>}</td>
            <td className="text-right">{row.documents}</td><td className="text-right">{money(row.net)}</td>
            <td className={cn("text-right", row.profit < 0 && "text-crimson")}>{money(row.profit)}</td>
            <td className="text-right font-bold text-primary">{money(row.commission)}</td></tr>)}</tbody>
        </table></div> : <div className="empty">No hay ventas con vendedor asignado en este período.<Link className="mt-2 block font-semibold text-primary hover:underline" href={`${commissionsPath}/tabulador`}>Configurar el primer tabulador</Link></div>}
      </Card>
      <Card className="grid gap-3">
        <div><h2>Detalle del cálculo</h2><p className="text-sm text-muted">Cada línea conserva su margen y tasa originales. Devoluciones y anulaciones aparecen como movimientos separados.</p></div>
        {data.entries.length ? <div className="overflow-x-auto"><table className="data-table">
          <thead><tr><th>Fecha / documento</th><th>Vendedor</th><th>Producto</th><th className="text-right">Margen</th><th className="text-right">Regla</th><th className="text-right">Venta neta</th><th className="text-right">Utilidad</th><th className="text-right">Comisión</th></tr></thead>
          <tbody>{data.entries.map((row, index) => <tr key={`${row.number}-${row.product_id}-${index}`} className={["return", "sale_cancellation"].includes(row.kind) ? "bg-crimson-soft/25" : undefined}>
            <td className="whitespace-nowrap"><span className="block text-xs text-muted">{localDate(row.date)}</span>
              {["sale", "sale_cancellation"].includes(row.kind) ? <Link className="font-semibold text-primary hover:underline" href={`/facturacion/entregas?doc=${row.document_id}`}>{row.number}</Link>
                : <strong>{row.number}</strong>}{row.source_number && <small className="block text-muted">de {row.source_number}</small>}
              {row.kind === "sale_cancellation" && <small className="block text-crimson">Anulación de venta</small>}
              {row.kind === "return_cancellation" && <small className="block text-teal">Anulación de devolución</small>}</td>
            <td>{row.salesperson}</td><td><strong>{row.sku}</strong> · {row.product}<small className="block text-muted">Cantidad: {number(row.quantity, 4)}</small></td>
            <td className={cn("text-right whitespace-nowrap", row.margin_pct < 0 && "text-crimson")}>{pct(row.margin_pct)}</td>
            <td className="text-right whitespace-nowrap">{row.has_plan ? pct(row.commission_pct) : <span className="text-xs text-muted">Sin regla</span>}</td>
            <td className={cn("text-right", row.net < 0 && "text-crimson")}>{money(row.net)}</td>
            <td className={cn("text-right", row.profit < 0 && "text-crimson")}>{money(row.profit)}</td>
            <td className={cn("text-right font-semibold", row.commission < 0 ? "text-crimson" : "text-primary")}>{money(row.commission)}</td>
          </tr>)}</tbody>
        </table></div> : <p className="empty">Asigna un vendedor en la nota de entrega o en Venta rápida para ver el detalle.</p>}
      </Card>
    </>}
  </main>;
}

function RuleBookView() {
  const [plans, setPlans] = useState<Plan[]>();
  const [salespeople, setSalespeople] = useState<string[]>([]);
  const [editing, setEditing] = useState<Plan | "new" | null>(null);
  const [error, setError] = useState("");
  const load = useCallback(async (signal?: AbortSignal) => {
    try {
      const [planList, sellerList] = await Promise.all([
        api<Plan[]>("/comisiones/planes", { signal }), api<string[]>("/facturacion/vendedores", { signal })]);
      setPlans(planList); setSalespeople(sellerList); setError("");
    } catch (reason) { if (!signal?.aborted) setError((reason as Error).message); }
  }, []);
  useEffect(() => { const controller = new AbortController(); load(controller.signal); return () => controller.abort(); }, [load]);
  const groups = useMemo(() => {
    const result = new Map<string, Plan[]>();
    for (const plan of plans ?? []) result.set(plan.salesperson, [...(result.get(plan.salesperson) ?? []), plan]);
    return [...result.entries()];
  }, [plans]);

  return <main className="workspace grid gap-5">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div><h2>Tabulador de comisiones</h2><p className="max-w-2xl text-sm text-muted">El margen de utilidad de cada producto selecciona el porcentaje. Ese porcentaje se aplica sobre su venta neta, sin IVA ni IGTF.</p></div>
      <Button onClick={() => setEditing("new")}><span aria-hidden="true">＋</span> Nuevo tabulador</Button>
    </div>
    <div className="flex flex-wrap gap-x-5 gap-y-1 rounded-xl border border-line bg-white px-4 py-3 text-sm">
      <span><strong>1.</strong> Utilidad = venta neta − costo</span><span><strong>2.</strong> Margen = utilidad ÷ venta neta</span><span><strong>3.</strong> Comisión = venta neta × % del tramo</span>
    </div>
    {error && <p role="alert" className="notice-error">{error}</p>}
    {editing && <PlanEditor key={editing === "new" ? "new" : editing.id} initial={editing === "new" ? undefined : editing} salespeople={salespeople}
      onClose={() => setEditing(null)} onSaved={() => { setEditing(null); load(); }} />}
    {!plans ? !error && <KortexSpinner label="Abriendo tabulador…" /> : groups.length ? <div className="grid gap-4">
      {groups.map(([seller, sellerPlans]) => <section key={seller} className="grid gap-3">
        <div className="flex items-center gap-3"><h3 className="text-lg">{seller}</h3><span className="rounded-full bg-brand-soft px-2.5 py-1 text-xs font-semibold text-primary">{sellerPlans.length} {sellerPlans.length === 1 ? "vigencia" : "vigencias"}</span></div>
        <div className="grid gap-4 lg:grid-cols-2">{sellerPlans.map((plan) => <Card key={plan.id} className="grid content-start gap-4 p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div><p className="text-xs font-semibold uppercase tracking-wide text-muted">Aplica a ventas desde</p><h3>{localDate(plan.valid_from)}</h3></div>
            <Button variant="outline" onClick={() => setEditing(plan)}>Editar</Button>
          </div>
          <div className="overflow-hidden rounded-xl border border-line"><table className="data-table">
            <thead><tr><th>Margen de utilidad</th><th className="text-right">Comisión sobre venta neta</th></tr></thead>
            <tbody>{plan.rules.map((rule, index) => <tr key={rule.id ?? rule.min_margin_pct}>
              <td><span className="inline-flex items-center gap-2"><span className="h-2.5 w-1 rounded-full bg-primary" />Desde {pct(rule.min_margin_pct)}
                {index + 1 < plan.rules.length && <span className="text-xs text-muted">hasta antes de {pct(plan.rules[index + 1].min_margin_pct)}</span>}</span></td>
              <td className="text-right text-lg font-bold text-primary">{pct(rule.commission_pct)}</td></tr>)}</tbody>
          </table></div>
          <p className="text-xs text-muted">Si el margen queda por debajo del primer tramo, esa línea no genera comisión.</p>
        </Card>)}</div>
      </section>)}
      <p className="text-sm text-muted">Las vigencias con ventas calculadas no se pueden reescribir. Para cambiar una escala sin alterar el pasado, crea un tabulador nuevo con otra fecha de vigencia.</p>
    </div> : !editing && <Card className="empty">Todavía no hay tabuladores. Crea uno para empezar a calcular comisiones.</Card>}
  </main>;
}

function PlanEditor({ initial, salespeople, onClose, onSaved }: { initial?: Plan; salespeople: string[]; onClose: () => void; onSaved: () => void }) {
  const [rules, setRules] = useState<DraftRule[]>(initial?.rules.map((rule) => ({ min: String(rule.min_margin_pct), commission: String(rule.commission_pct) })) ?? initialRules);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  function update(index: number, field: keyof DraftRule, value: string) {
    setRules(rules.map((rule, at) => at === index ? { ...rule, [field]: value } : rule));
  }
  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true); setError("");
    try {
      const payload = { salesperson: String(form.get("salesperson") || "").trim(), valid_from: form.get("valid_from"),
        rules: rules.map((rule) => ({ min_margin_pct: Number(rule.min), commission_pct: Number(rule.commission) })) };
      await api(initial ? `/comisiones/planes/${initial.id}` : "/comisiones/planes", { method: initial ? "PUT" : "POST", body: JSON.stringify(payload) });
      onSaved();
    } catch (reason) { setError((reason as Error).message); } finally { setBusy(false); }
  }
  return <Card className="grid gap-4 border-primary/30 p-4 ring-2 ring-primary/10">
    <div><h3>{initial ? "Editar tabulador" : "Nuevo tabulador"}</h3><p className="text-sm text-muted">Ordena los tramos de menor a mayor margen. Se aplica el último tramo cuyo mínimo haya sido alcanzado.</p></div>
    <form className="grid gap-4" onSubmit={save}>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="field-label">Vendedor<input className="field" name="salesperson" required maxLength={120} list="kortex-commission-sellers" defaultValue={initial?.salesperson ?? ""} />
          <datalist id="kortex-commission-sellers">{salespeople.map((name) => <option key={name}>{name}</option>)}</datalist></label>
        <label className="field-label">Vigente para ventas desde<input className="field" name="valid_from" type="date" required defaultValue={initial?.valid_from ?? firstOfMonth} /></label>
      </div>
      <div className="grid gap-2">
        <div className="hidden grid-cols-[1fr_1fr_auto] gap-3 text-xs font-semibold text-muted sm:grid"><span>Margen mínimo de utilidad</span><span>% de comisión sobre venta neta</span><span /></div>
        {rules.map((rule, index) => <div key={index} className="grid gap-2 rounded-xl bg-canvas p-3 sm:grid-cols-[1fr_1fr_auto] sm:items-end">
          <label className="field-label">Desde margen (%)<input className="field bg-white" aria-label={`Margen mínimo del tramo ${index + 1}`} type="number" min="-999" max="100" step="0.001" required value={rule.min} onChange={(event) => update(index, "min", event.target.value)} /></label>
          <label className="field-label">Comisión (%)<input className="field bg-white" aria-label={`Comisión del tramo ${index + 1}`} type="number" min="0" max="100" step="0.001" required value={rule.commission} onChange={(event) => update(index, "commission", event.target.value)} />
            <small className="text-xs text-muted">En una venta neta de $100: {money(Number(rule.commission) || 0)}</small></label>
          <Button variant="ghost" className="text-crimson" disabled={rules.length === 1} aria-label={`Quitar tramo ${index + 1}`} onClick={() => setRules(rules.filter((_, at) => at !== index))}><SolarIcon name="close-circle" /></Button>
        </div>)}
        <Button variant="outline" className="justify-self-start" onClick={() => {
          const last = Number(rules.at(-1)?.min ?? 0);
          setRules([...rules, { min: String(last + 10), commission: rules.at(-1)?.commission ?? "0" }]);
        }}>＋ Agregar tramo</Button>
      </div>
      {error && <p role="alert" className="notice-error">{error}</p>}
      <div className="flex justify-end gap-2"><Button variant="ghost" onClick={onClose}>Cancelar</Button><Button type="submit" disabled={busy}>{busy ? "Guardando…" : "Guardar tabulador"}</Button></div>
    </form>
  </Card>;
}
