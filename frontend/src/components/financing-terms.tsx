"use client";

import { Button } from "@/components/ui/button";
import { cn, money, number } from "@/lib/utils";

// Condiciones que aprobó la financiadora (Cashea, Krece…) para una venta: dependen del nivel del cliente en su app,
// así que el cajero las copia de la ventana de la financiadora. Las usan la caja, la facturación y Ventas financiadas.
export type Level = { name: string; down_payment_pct: number; installments: number[] };
export type FinancingProvider = { id: string; name: string; down_payment_pct: number; installments: number; interval_days: number; levels?: Level[] };
// down vacío: la inicial mínima del nivel. installments 0: la primera opción del nivel o la de la financiadora.
// below_ok guarda exactamente qué inicial bajo el mínimo se confirmó (financiadora, nivel, total e inicial en céntimos):
// si cambia cualquiera de esos datos, la confirmación deja de valer.
export type Terms = { level: string; down: string; installments: number; provider_ref: string; below_ok: string };

export const emptyTerms: Terms = { level: "", down: "", installments: 0, provider_ref: "", below_ok: "" };

// Plantilla del Club Cashea (cashea.app/club-cashea-mas). Cashea cambia sus condiciones: es un punto de partida editable.
export const casheaLevels: Level[] = [
  { name: "Nivel 1 · Semilla", down_payment_pct: 60, installments: [3] },
  { name: "Nivel 2 · Raíz", down_payment_pct: 50, installments: [3] },
  { name: "Nivel 3 · Hoja", down_payment_pct: 40, installments: [3, 6, 9, 12] },
  { name: "Nivel 4 · Tronco", down_payment_pct: 40, installments: [3, 6, 9, 12] },
  { name: "Nivel 5 · Árbol", down_payment_pct: 40, installments: [3, 6, 9, 12] },
  { name: "Nivel 6 · Araguaney", down_payment_pct: 40, installments: [3, 6, 9, 12] },
];

// Céntimos enteros con redondeo «mitad hacia arriba», igual que Decimal en el servidor (evita 0.7999999… ≠ 0.80).
const toCents = (value: number) => Math.round(Number((value * 100).toFixed(6)));

export function resolveTerms(provider: FinancingProvider, total: number, terms: Terms) {
  // Igual que el servidor: el nombre se compara sin mayúsculas ni espacios de más.
  const same = (name: string) => name.trim().toLowerCase() === terms.level.trim().toLowerCase();
  const level = terms.level ? provider.levels?.find((item) => same(item.name)) : undefined;
  const options = level?.installments ?? [];
  const minPct = Number(level?.down_payment_pct ?? provider.down_payment_pct);
  const totalC = toCents(total);
  const minDownC = Math.round(Number((totalC * minPct / 100).toFixed(6)));
  const typed = terms.down === "" ? null : Number(terms.down);
  const downC = typed == null ? minDownC : Number.isFinite(typed) ? toCents(typed) : NaN;
  const count = terms.installments || options[0] || provider.installments;
  const financedC = totalC - downC;
  // Mismo reparto que el servidor: cuotas iguales en céntimos, las primeras llevan el céntimo que sobra y no hay cuotas en cero.
  const each = financedC > 0 && count > 0 ? Math.floor(financedC / count) : 0;
  const extra = financedC > 0 && count > 0 ? financedC % count : 0;
  const plan = [...(extra ? [{ times: extra, amount: (each + 1) / 100 }] : []), ...(each ? [{ times: count - extra, amount: each / 100 }] : [])];
  const signature = `${provider.id}|${level?.name ?? ""}|${totalC}|${downC}`;
  const below = downC < minDownC;
  const problem = terms.level && !level ? `El nivel «${terms.level}» ya no existe en ${provider.name}. Elige otro nivel o «Sin nivel».`
    : !(downC >= 0) ? "La inicial no es un monto válido."
    : downC > totalC ? "La inicial no puede superar el total de la venta."
    : !Number.isInteger(count) || count < 1 || count > 24 ? "Las cuotas van de 1 a 24."
    : level && !options.includes(count) ? `${level.name} solo permite ${options.join(", ")} cuotas.`
    : below && terms.below_ok !== signature ? `La inicial está por debajo del mínimo de ${level ? level.name : provider.name} (${number(minPct, 0)} %). Confirma que la financiadora la aprobó.`
    : null;
  return { level, options, minPct, minDown: minDownC / 100, down: downC / 100, count, financed: financedC / 100, plan, below, signature, problem };
}

export function termsPayload(provider: FinancingProvider, total: number, terms: Terms) {
  const resolved = resolveTerms(provider, total, terms);
  return { level: resolved.level?.name ?? null, down_payment: resolved.down, installments: resolved.count,
    provider_ref: terms.provider_ref.trim() || null };
}

export function FinancingTermsFields({ provider, total, rate, terms, onChange, idPrefix }: {
  provider: FinancingProvider; total: number; rate: number | null; terms: Terms; onChange: (terms: Terms) => void; idPrefix: string;
}) {
  const resolved = resolveTerms(provider, total, terms);
  const set = (patch: Partial<Terms>) => onChange({ ...terms, ...patch });
  const levels = provider.levels ?? [];
  return <div className="grid gap-3 rounded-xl border border-line p-3 text-sm">
    <p className="font-semibold">Condiciones que aprobó {provider.name}</p>
    <p className="text-xs text-muted">Copia lo que muestra la ventana de {provider.name}: el nivel del cliente, la inicial y las cuotas.</p>
    {(levels.length > 0 || terms.level) && <fieldset className="grid gap-2"><legend className="field-label mb-1">Nivel del cliente</legend>
      <div className="flex flex-wrap items-start gap-2">
        {levels.map((item) => <Button key={item.name} variant={resolved.level?.name === item.name ? "default" : "outline"} aria-pressed={resolved.level?.name === item.name}
          onClick={() => set({ level: item.name, down: "", installments: 0, below_ok: "" })}>{item.name}</Button>)}
        <Button variant={!terms.level ? "default" : "outline"} aria-pressed={!terms.level}
          onClick={() => set({ level: "", down: "", installments: 0, below_ok: "" })}>Sin nivel</Button></div></fieldset>}
    <div className="grid gap-3 sm:grid-cols-2">
      <label className="field-label" htmlFor={`${idPrefix}-down`}>Inicial en USD
        <input id={`${idPrefix}-down`} className="field text-right" type="number" min="0" step="0.01" inputMode="decimal" value={terms.down}
          placeholder={number(resolved.minDown, 2)} onChange={(event) => set({ down: event.target.value, below_ok: "" })} />
        <small className="text-xs text-muted">Mínimo {number(resolved.minPct, 0)} %: {money(resolved.minDown)}. Si el cliente paga más, escribe lo que paga.</small></label>
      {resolved.options.length > 0 ? <fieldset className="grid gap-2"><legend className="field-label mb-1">Cuotas</legend>
        <div className="flex flex-wrap items-start gap-2">{resolved.options.map((count) => <Button key={count} variant={resolved.count === count ? "default" : "outline"}
          aria-pressed={resolved.count === count} onClick={() => set({ installments: count })}>{count}</Button>)}</div></fieldset>
        : <label className="field-label" htmlFor={`${idPrefix}-count`}>Cuotas
          <input id={`${idPrefix}-count`} className="field text-right" type="number" min="1" max="24" step="1" value={resolved.count}
            onChange={(event) => set({ installments: Math.trunc(Number(event.target.value)) })} /></label>}
    </div>
    <label className="field-label" htmlFor={`${idPrefix}-ref`}>Número de orden en {provider.name} (opcional)
      <input id={`${idPrefix}-ref`} className="field" maxLength={80} value={terms.provider_ref} onChange={(event) => set({ provider_ref: event.target.value })} /></label>
    {resolved.below && resolved.down >= 0 && resolved.financed >= 0 && <label className="flex items-start gap-2 rounded-lg bg-canvas p-2">
      <input type="checkbox" className="mt-1" checked={terms.below_ok === resolved.signature} onChange={(event) => set({ below_ok: event.target.checked ? resolved.signature : "" })} />
      <span>La inicial es menor que el mínimo del nivel. Confirmo que {provider.name} la aprobó (promoción o comercio aliado).</span></label>}
    <div className="grid gap-1 rounded-lg bg-canvas p-2">
      <p className="flex justify-between"><span>Inicial que paga hoy</span><b>{money(resolved.down)}{rate ? ` · Bs ${number(toCents(resolved.down * rate) / 100, 2)}` : ""}</b></p>
      <p className="flex justify-between"><span>Financia {provider.name}</span><b>{money(Math.max(resolved.financed, 0))}</b></p>
      <p className={cn("text-xs", resolved.problem ? "font-semibold text-crimson" : "text-muted")} role={resolved.problem ? "alert" : undefined}>
        {resolved.problem ?? (resolved.plan.length ? `${resolved.plan.map((part) => `${part.times} ${part.times === 1 ? "cuota" : "cuotas"} de ${money(part.amount)}`).join(" y ")} cada ${provider.interval_days} días.`
          : "Sin cuotas: la inicial cubre todo el total.")}</p>
    </div>
  </div>;
}
