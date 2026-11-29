"use client";

import { useState } from "react";
import type { Plan } from "@/lib/api";
import { priceUSD, type AdminPricing } from "@/lib/pricing";

export function ErpSetupQuote({ plan, tiers }: { plan: Plan; tiers: AdminPricing["setup_tiers"] }) {
  const [selected, setSelected] = useState(tiers[0].id);
  const tier = tiers.find((item) => item.id === selected) ?? tiers[0];

  return <fieldset className="grid gap-3 rounded-xl border border-line bg-canvas p-4 sm:grid-cols-[1fr_auto]">
    <legend className="px-2 text-[13px] font-semibold text-ink">Setup único del ERP</legend>
    <label className="field-label">Complejidad del ERP
      <select className="field" value={tier.id} onChange={(event) => setSelected(event.target.value)}>
        {tiers.map((item) => <option key={item.id} value={item.id}>{item.label} ({item.examples})</option>)}
      </select>
    </label>
    <div className="grid content-end gap-1 sm:min-w-36 sm:text-right" aria-live="polite">
      <span className="text-xs text-muted">{tier.range_usd ? "Rango de cotización · USD" : "Pago único · USD"}</span>
      <strong className="text-lg text-navy">{tier.range_usd ?
        `${priceUSD(tier.range_usd.min)} – ${priceUSD(tier.range_usd.max)}` : priceUSD(tier.prices_usd[plan])}</strong>
    </div>
  </fieldset>;
}
