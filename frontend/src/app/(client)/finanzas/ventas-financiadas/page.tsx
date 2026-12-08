"use client";

import { CashSimulator } from "@/components/landing/cash-demo";
import { useSession } from "@/components/layout/session";
import { Card } from "@/components/ui/card";
import { SolarIcon } from "@/components/ui/solar-icon";

export default function FinancedSalesPage() {
  const { tenant } = useSession();
  // shortcut: solo la empresa demo ve la simulación; conectar datos reales de Cashea cuando exista la fuente.
  if (tenant?.is_demo) return <main className="workspace"><CashSimulator company={tenant.company_name} /></main>;
  return <main className="workspace">
    <Card className="grid max-w-xl gap-3 p-6">
      <span className="icon-tile"><SolarIcon name="calendar" /></span>
      <h2>Ventas financiadas</h2>
      <p className="text-sm text-muted">Verás aquí las ventas con Cashea y otras financiadoras, sus cuotas y cuándo entra cada cobro, cuando tu empresa tenga esa fuente conectada.</p>
    </Card>
  </main>;
}
