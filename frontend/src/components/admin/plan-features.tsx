import type { CommercialPlan } from "@/lib/pricing";

export function PlanFeatures({ plan }: { plan?: CommercialPlan }) {
  if (!plan) return null;
  return <details className="rounded-xl border border-line bg-canvas px-4 py-3 text-sm">
    <summary className="cursor-pointer font-semibold text-primary">Qué incluye el Plan {plan.name}</summary>
    <ul className="mt-2 list-disc space-y-1 pl-5 text-muted">
      {plan.features.map((feature) => <li key={feature}>{feature}</li>)}
    </ul>
  </details>;
}
