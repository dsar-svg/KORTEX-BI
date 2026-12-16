"use client";

import { useEffect, useState } from "react";
import { SolarIcon } from "@/components/ui/solar-icon";
import { api } from "@/lib/api";
import { UsageMeter } from "@/components/agent-usage";
import { addonLabels, priceUSD, syncSchedule, type CommercialPlan, type Subscription } from "@/lib/pricing";
import { Card } from "@/components/ui/card";
import { cn } from "@/lib/utils";

function PlanCard({ plan, active }: { plan: CommercialPlan; active: boolean }) {
  return <Card aria-label={`Plan ${plan.name}`} className={cn(
    "grid content-start gap-5 overflow-hidden p-0", active && "border-primary/60 ring-1 ring-primary/30",
  )}>
    <div className={cn("grid gap-3 border-b border-line px-5 pt-5 pb-4", active && "bg-brand-soft/50")}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2>Plan {plan.name}</h2>
        {plan.badge && <span className="rounded-full bg-teal-soft px-2.5 py-1 text-xs font-semibold text-[#005049]">{plan.badge}</span>}
      </div>
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <div className="text-3xl font-bold tracking-tight text-navy">{priceUSD(plan.monthly_usd)}<span className="ml-1 text-sm font-medium text-muted">/ mes</span></div>
        <span className="text-sm font-semibold text-primary">{priceUSD(plan.annual_usd)} / año</span>
      </div>
      {plan.seat_price_usd && <p className="text-sm text-muted">{priceUSD(plan.seat_price_usd)} por usuario al mes · mínimo 8</p>}
      {active && <span className="w-fit rounded-full bg-primary px-2.5 py-1 text-xs font-semibold text-white">Plan activo</span>}
    </div>
    <div className="grid gap-4 px-5 pb-5">
      <ul className="grid gap-2.5 text-[13px] text-muted">
        <li className="flex items-center gap-2"><SolarIcon name="garage" size={16} className="text-primary" />{plan.warehouse_limit === 1 ? "1 almacén" : plan.warehouse_limit ? `${plan.warehouse_limit} almacenes` : "Almacenes ilimitados"}</li>
        <li className="flex items-center gap-2"><SolarIcon name="buildings-2" size={16} className="text-primary" />{plan.legal_entity_limit === 1 ? "1 razón social" : `Multi-empresa · Hasta ${plan.legal_entity_limit} razones sociales`}</li>
        <li className="flex items-center gap-2"><SolarIcon name="clock-circle" size={16} className="text-primary" />{syncSchedule(plan)}</li>
        <li className="flex items-center gap-2"><SolarIcon name="users-group-rounded" size={16} className="text-primary" />{plan.user_limit === null ? "Usuarios ilimitados" : `Hasta ${plan.user_limit} usuarios`}</li>
      </ul>
      <ul className="grid gap-2.5 border-t border-line pt-4 text-[13px]">
        {plan.features.map((feature) => <li key={feature} className="flex items-start gap-2"><SolarIcon name="check-circle" size={16} className="mt-0.5 shrink-0 text-teal" />{feature}</li>)}
      </ul>
    </div>
  </Card>;
}

export default function SubscriptionPage() {
  const [catalog, setCatalog] = useState<Subscription | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    api<Subscription>("/billing/subscription", { signal: controller.signal }).then(setCatalog).catch((issue: unknown) => {
      if (!controller.signal.aborted) setError(issue instanceof Error ? issue.message : "No se pudieron cargar los planes.");
    });
    return () => controller.abort();
  }, []);
  const active = catalog?.plans.find((plan) => plan.id === catalog.active_plan);
  return <main className="workspace grid gap-5" aria-busy={!catalog && !error}>
    {error && <p role="alert" className="notice-error">{error}</p>}
    {!catalog && !error && <p className="empty">Cargando la suscripción…</p>}
    {active && catalog && <section className="grid gap-2 rounded-2xl bg-navy p-5 text-white sm:p-6">
      <p className="text-xs font-medium text-slate-300">KÓRTEX {catalog?.product_type === "connected" ? "Conectado" : "ERP"}</p>
      <h2 className="text-2xl leading-8">Plan {active.name}</h2>
      <p className="text-lg font-semibold tabular-nums">{priceUSD(catalog.monthly_total_usd)} al mes con complementos</p>
      {catalog.ai_usage && <div className="grid gap-2 border-t border-white/20 pt-3 text-white">
        <UsageMeter usage={catalog.ai_usage} subscription />
        {catalog.active_plan === "estratega" && <p className="text-xs">
          {catalog.ai_usage.enabled_users} con acceso × 200 consultas + {catalog.ai_usage.packages} paquetes × 1.000
        </p>}
      </div>}
      {!!catalog.addons.length && <ul className="grid gap-1 border-t border-white/20 pt-3 text-sm text-slate-200">
        {catalog.addons.map(item => <li className="flex justify-between gap-3" key={item.id}>
          <span>{addonLabels[item.id]}{item.quantity > 1 ? ` × ${item.quantity}` : ""}</span>
          <span>{item.monthly_usd ? priceUSD(item.monthly_usd) : "Sin costo"}</span>
        </li>)}
      </ul>}
    </section>}
    {catalog && <div className="grid gap-4 md:grid-cols-3">
      {catalog.plans.map((plan) => <PlanCard key={plan.id} plan={plan} active={plan.id === catalog.active_plan} />)}
    </div>}
  </main>;
}
