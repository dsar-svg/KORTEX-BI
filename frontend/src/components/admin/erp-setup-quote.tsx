import { useState } from "react";
import { priceUSD, setupBase, setupPayments, type CommercialPlan } from "@/lib/pricing";

interface QuoteProps {
  plan: CommercialPlan;
  seats: number;
  surcharge: number;
  credit: number;
  newEntities: number;
  newDual: boolean;
  newFinancing: boolean;
}

export function ErpSetupQuote({ plan, seats, surcharge, credit, newEntities, newDual, newFinancing }: QuoteProps) {
  const [annual, setAnnual] = useState(false);
  const [visit, setVisit] = useState(false);
  const [cleanup, setCleanup] = useState("");
  if (plan.id === "estratega" && (!Number.isInteger(seats) || seats < 8 || seats > 2147483647)) {
    return <p className="notice-error" role="alert">Indica al menos 8 usuarios para calcular la cotización.</p>;
  }
  const monthly = plan.seat_price_usd ? plan.seat_price_usd * seats : plan.monthly_usd;
  const erp = plan.product_type === "erp";
  const setup = setupBase(plan, seats);
  const validCleanup = !cleanup || (Number.isInteger(Number(cleanup)) && Number(cleanup) >= 200 && Number(cleanup) <= 500);
  const extras = erp ? newEntities * 100 + (newDual ? 75 : 0) + (newFinancing ? 75 : 0)
    + (visit ? 80 : 0) + (validCleanup ? Number(cleanup) : 0) : 0;
  const quote = setupPayments(setup, credit, extras, annual);
  return <section className="grid gap-3 rounded-xl border border-line bg-canvas p-4">
    <h3 className="text-sm font-semibold">Tarifas de {plan.name} en USD</h3>
    <dl className="grid gap-3 text-sm sm:grid-cols-2">
      <div><dt>Mensualidad con complementos</dt><dd className="font-semibold tabular-nums">{priceUSD(monthly + surcharge)}</dd></div>
      <div><dt>Plan anual sin complementos</dt><dd className="font-semibold tabular-nums">{priceUSD(monthly * 10)}</dd></div>
      <div><dt>Implementación base</dt><dd>{priceUSD(setup)}</dd></div>
      {credit > 0 && <div><dt>Diferencia con el plan actual</dt><dd>{priceUSD(quote.difference)}</dd></div>}
    </dl>
    {plan.seat_price_usd && <p className="text-xs text-muted">La implementación incluye 10 usuarios. Cada usuario adicional suma $50 al pago único.</p>}
    {erp && <details className="text-sm">
      <summary className="cursor-pointer font-medium">Extras de implementación · {priceUSD(extras)}</summary>
      <div className="mt-3 grid gap-3">
        {newDual && <p>Configuración de mayor y detal · $75</p>}
        {newFinancing && <p>Configuración de Cashea · $75</p>}
        {newEntities > 0 && <p>Razones sociales nuevas · {newEntities} × $100</p>}
        <label className="field-label">Limpieza de datos ($200 a $500)
          <input className="field" value={cleanup} inputMode="numeric" placeholder="Sin limpieza"
            onChange={event => setCleanup(event.target.value.trim())} /></label>
        <label><input type="checkbox" checked={visit} onChange={event => setVisit(event.target.checked)} /> Visita presencial · $80 más viáticos</label>
      </div>
    </details>}
    {erp && <label className="text-sm"><input type="checkbox" checked={annual} onChange={event => setAnnual(event.target.checked)} /> Pago anual · 50 % de descuento en la implementación, excepto extras</label>}
    <div className="grid gap-1 border-t border-line pt-3 text-sm tabular-nums" aria-live="polite">
      {!validCleanup ? <p role="alert">Indica entre $200 y $500 para la limpieza o deja el campo vacío.</p> : <>
        <strong>Implementación a pagar · {priceUSD(quote.total)}</strong>
        {erp && quote.total > 0 && <>
          <p>{priceUSD(quote.total / 2)} al firmar y {priceUSD(quote.total / 2)} al arrancar.</p>
          {!annual && <p>O tres cuotas mensuales de {quote.installments.map(priceUSD).join(" · ")}.</p>}
        </>}
      </>}
    </div>
    <p className="text-xs text-muted">Cotización informativa. Las opciones de pago y los servicios opcionales no se guardan ni generan cargos.</p>
  </section>;
}
