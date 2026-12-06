import Link from "next/link";
import { Card } from "@/components/ui/card";
import { SolarIcon } from "@/components/ui/solar-icon";
import { useSession } from "@/components/layout/session";
import { cashPlannerPath } from "@/lib/api";
import { number } from "@/lib/utils";

export function WorkingCapital({ metrics }: { metrics: Record<string, number | null> }) {
  const { tenant, role, modules } = useSession();
  if (role === "sales_rep" || tenant?.plan_tier === "pulso") return null;
  const timing = [
    { label: "Entre abonos", value: metrics.average_installment_gap,
      detail: metrics.installment_interval_count ? `${number(metrics.installment_interval_count)} intervalos entre abonos de una misma factura` : "Requiere dos fechas de abono en una misma factura." },
    { label: "Cobro ponderado", value: metrics.weighted_receipt_days, detail: "Desde la emisión hasta cada abono, según su monto." },
    { label: "Pago a proveedores", value: metrics.average_vendor_payment_days,
      detail: "De la factura al último pago conciliado. Disponible para Dirección, sin filtrar por almacén o canal." },
  ];
  return <Card className="grid gap-4">
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div><h2>Capital de trabajo</h2><p className="mt-1 text-xs text-muted">Cobros y pagos conciliados de facturas emitidas en el período.</p></div>
      {role === "owner_admin" && tenant?.plan_tier === "brujula" && <Link href={cashPlannerPath} className="pill text-primary">
        <SolarIcon name="wallet" size={16} /> Planificador · Plan Estratega <SolarIcon name="arrow-right" size={14} />
      </Link>}
    </div>
    <dl className="grid gap-px overflow-hidden rounded-xl border border-line bg-line sm:grid-cols-3">
      {timing.map(({ label, value, detail }) => <div key={label} className="grid content-start gap-2 bg-canvas p-4">
        <dt className="text-sm font-semibold">{label}</dt>
        <dd className="text-2xl font-bold tabular-nums text-navy">{value == null ? "—" : number(value, 1)}
          {value != null && <span className="ml-1.5 text-sm font-medium text-muted">días</span>}</dd>
        <dd className="text-xs text-muted">{detail}</dd>
      </div>)}
    </dl>
    <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs">
      {modules.includes("inventario") && <Link className="font-semibold text-primary hover:underline" href="/inventario">Consultar cobertura de inventario</Link>}
      <p className="text-muted">El ciclo de conversión de efectivo requiere históricos de inventario, cartera y proveedores.</p>
    </div>
  </Card>;
}
