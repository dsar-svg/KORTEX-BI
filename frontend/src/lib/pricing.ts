import type { Plan } from "@/lib/api";

export interface CommercialPlan {
  id: Plan;
  name: string;
  monthly_usd: number;
  annual_usd: number;
  sync_minutes: number;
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
  currency: "USD";
  plans: CommercialPlan[];
}

export type Subscription = PlanCatalog & { active_plan: Plan };
export type AdminPricing = PlanCatalog & { setup_tiers: SetupTier[] };

const usd = new Intl.NumberFormat("es-VE", { style: "currency", currency: "USD", currencyDisplay: "narrowSymbol", maximumFractionDigits: 0 });
export const priceUSD = (amount: number) => usd.format(amount);

export function syncInterval(minutes: number) {
  return minutes < 60 ? `${minutes} min` : `${minutes / 60} h`;
}
