import type { Plan } from "@/lib/api";

export interface CommercialPlan {
  product_type: "erp" | "connected";
  id: Plan;
  name: string;
  setup_usd: number;
  seat_price_usd: number | null;
  monthly_usd: number;
  annual_usd: number;
  sync_minutes: number;
  sync_hours?: [number, number, number] | null;
  user_limit: number | null;
  warehouse_limit: number | null;
  legal_entity_limit: number;
  features: string[];
  badge: string | null;
}

interface SetupTierBase {
  id: string;
  label: string;
  examples: string;
}

type SetupTier = SetupTierBase & (
  { prices_usd: Record<Plan, number>; range_usd: null } |
  { prices_usd: null; range_usd: { min: number; max: number } }
);

export interface PlanCatalog {
  product_type: "erp" | "connected";
  currency: "USD";
  plans: CommercialPlan[];
}

export const addonLabels = {
  ai_packages: "IA · 1.000 consultas al mes", extra_users: "Usuarios adicionales", extra_entities: "Razones sociales adicionales",
  dual_channels: "Mayor y detal", financing: "Ventas financiadas",
};
export type AgentUsage = {
  monthly_used: number; monthly_limit: number; daily_used: number; daily_limit: number;
  enabled_users: number; packages: number; day: string;
};
export type Subscription = PlanCatalog & {
  active_plan: Plan;
  ai_usage: AgentUsage | null;
  monthly_total_usd: number;
  addons: { id: keyof typeof addonLabels; quantity: number; monthly_usd: number }[];
};
export type AdminPricing = PlanCatalog & { addon_prices: Record<keyof typeof addonLabels, number>; connected_plans: CommercialPlan[]; setup_tiers: SetupTier[] };

const usd = new Intl.NumberFormat("es-VE", { style: "currency", currency: "USD", currencyDisplay: "narrowSymbol", minimumFractionDigits: 0, maximumFractionDigits: 2 });
export const priceUSD = (amount: number) => usd.format(amount);

export function setupBase(plan: CommercialPlan, seats: number) {
  return plan.setup_usd + (plan.seat_price_usd ? Math.max(0, seats - 10) * 50 : 0);
}

export function setupPayments(base: number, credit: number, extras: number, annual: boolean) {
  const difference = Math.max(0, base - credit);
  const total = difference * (annual ? 0.5 : 1) + extras;
  const cents = Math.round(total * 100);
  const installment = Math.round(cents / 3);
  return { difference, total, installments: [installment, installment, cents - 2 * installment].map(n => n / 100) };
}

export function syncSchedule(plan: CommercialPlan) {
  if (plan.product_type === "erp") return "Operación en tiempo real";
  const minutes = plan.sync_minutes;
  const interval = minutes < 60 ? `${minutes} min` : `${minutes / 60} h`;
  if (!plan.sync_hours) return `Sincronización cada ${interval}`;
  const [start, end, night] = plan.sync_hours;
  return `Sincronización cada ${interval} de ${start}:00 a ${end}:00 y una vez a las ${night}:00 (Caracas)`;
}
