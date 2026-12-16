import type { AgentUsage } from "@/lib/pricing";

export function UsageMeter({ usage, subscription = false }: { usage: AgentUsage; subscription?: boolean }) {
  const { monthly_used: month, monthly_limit: limit, daily_used: day, daily_limit: daily } = usage;
  const message = month >= limit ? "Cupo mensual agotado. Se renueva el día 1."
    : !subscription && day >= daily ? "Llegaste al límite diario. Vuelve mañana."
    : month >= limit * 0.8 ? `Quedan ${limit - month} consultas este mes para la empresa.`
    : !subscription && day >= daily * 0.8 ? `Te quedan ${daily - day} consultas hoy.` : null;
  return <div className="grid gap-1 text-xs" role="status">
    <div className="flex flex-wrap justify-between gap-2">
      <span>Consultas IA de la empresa este mes · {month} de {limit}</span>
      {!subscription && <span>Tus consultas hoy · {day} de {daily}</span>}
    </div>
    <progress className="h-1.5 w-full accent-teal-500" aria-label="Consultas de IA del mes" value={month} max={limit} />
    {message && <strong>{message}</strong>}
  </div>;
}
