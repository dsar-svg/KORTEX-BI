export type Role = "superadmin" | "owner_admin" | "area_manager" | "sales_rep";
export type Plan = "pulso" | "brujula" | "estratega";
export type SalesChannel = "wholesale" | "retail";
export const channelLabels: Record<SalesChannel, string> = { wholesale: "Al Mayor", retail: "Al Detal" };
export type Cell = string | number | boolean | null;
export type DataRow = Record<string, Cell>;
export type Module = "pulso" | "ventas" | "clientes" | "finanzas" | "inventario" | "agente" | "facturacion" | "almacen" | "equipo" | "suscripcion" | "configuracion";

export interface Session {
  id: string;
  email: string;
  full_name: string;
  role: Role;
  can_view_margins: boolean;
  modules: Module[];
  native_reports?: boolean;
  operation_warehouses?: string[];
  warehouses: string[];
  companies: { id: number; name: string; warehouses: string[] }[];
  must_change_password: boolean;
  tenant: { id: string; company_name: string; plan_tier: Plan; product_type: "erp" | "connected"; permits_financing: boolean; warehouse_limit: number | null; single_channel: "retail" | "wholesale"; plan_name: string; base_currency: string; has_dual_sales_channels: boolean; is_demo: boolean } | null;
  sync: { status: "healthy" | "error" | "syncing" | null; last_sync_at: string | null; sales_rules_revision?: string; plan_tier?: Plan; erp_type?: "odoo_17" | "profit_plus" | "excel" } | null;
}

export interface AnalyticsData {
  currency: string;
  has_snapshot?: boolean;
  source?: "operations" | "connected";
  origins?: DataRow[];
  cash_accounts?: DataRow[];
  payables?: DataRow[];
  stock_values?: DataRow[];
  start: string;
  end: string;
  metrics: Record<string, number | null>;
  trend?: DataRow[];
  categories?: DataRow[];
  products?: DataRow[];
  customers?: DataRow[];
  salespeople?: DataRow[];
  warehouses?: DataRow[];
  aging?: DataRow[];
  cashflow?: DataRow[];
  overdue_invoices?: DataRow[];
  overdue_30_invoices?: DataRow[];
  overdue_customers?: DataRow[];
  stock_alerts?: DataRow[];
  stock_aging?: DataRow[];
  reorder?: DataRow[];
  shortages?: DataRow[];
  weekly_summary?: { sales: number | string; period_end: string };
  channel_comparison?: {
    channels: { channel: SalesChannel; sales: number | string; invoices: number }[];
    unclassified_invoices: number;
  };
}

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, {
    cache: "no-store",
    ...init,
    headers: { "Content-Type": "application/json", ...init?.headers },
  });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new ApiError(response.status, typeof body?.detail === "string" ? body.detail : "Revisa los datos e inténtalo de nuevo.");
  }
  return response.status === 204 ? (undefined as T) : response.json() as Promise<T>;
}

export const labels = {
  pulso: "Pulso Ejecutivo",
  ventas: "Ventas y Rentabilidad",
  clientes: "Análisis de clientes",
  finanzas: "Finanzas y Cartera",
  inventario: "Inventario y Rotación",
  agente: "Agente Estratega",
  facturacion: "Facturación",
  almacen: "Productos y almacén",
  equipo: "Equipo",
  suscripcion: "Suscripción y Facturación",
  configuracion: "Configuración",
};

export const routes: Record<Module, string> = {
  pulso: "/dashboard", ventas: "/ventas", clientes: "/clientes", finanzas: "/finanzas", inventario: "/inventario",
  agente: "/agente", facturacion: "/facturacion", almacen: "/almacen", equipo: "/equipo", suscripcion: "/suscripcion", configuracion: "/configuracion",
};

export const cashPlannerPath = `${routes.finanzas}/planificador`;
export const financedSalesPath = `${routes.finanzas}/ventas-financiadas`;
export const receivablesPath = "/cobranzas";
export const purchasesPath = "/compras";
export const commissionsPath = "/comisiones";
export const treasuryPath = `${routes.finanzas}/caja-bancos`;

export function landing(session: Session) {
  if (session.must_change_password) return "/cambiar-clave";
  if (session.role === "superadmin") return "/superadmin";
  const initialModule = (Object.keys(routes) as Module[])
    .find((module) => session.modules.includes(module));
  return initialModule ? routes[initialModule] : "/dashboard";
}
