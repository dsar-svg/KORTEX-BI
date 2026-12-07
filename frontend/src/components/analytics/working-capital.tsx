import { Card } from "@/components/ui/card";
import { useSession } from "@/components/layout/session";
import { number } from "@/lib/utils";

type Value = number | string | null | undefined;

export function WorkingCapital({ metrics }: { metrics: Record<string, Value> }) {
  const { tenant, role } = useSession();
  if (role === "sales_rep" || tenant?.plan_tier === "pulso") return null;
  const value = (key: string) => metrics[key] == null ? null : Number(metrics[key]);
  const collection = value("weighted_receipt_days"), inventory = value("inventory_days"), vendors = value("average_vendor_payment_days");
  const cycle = collection != null && inventory != null && vendors != null ? collection + inventory - vendors : null;
  const timing = [
    { label: "Cobro a clientes", value: collection, detail: "Desde la emisión hasta cada abono, ponderado por monto." },
    { label: "Entre abonos", value: value("average_installment_gap"),
      detail: metrics.installment_interval_count ? `${number(metrics.installment_interval_count)} intervalos entre abonos de una misma factura.` : "Requiere dos abonos en una misma factura." },
    { label: "Inventario", value: inventory, detail: "Cobertura según stock actual y costo de ventas." },
    { label: "Pago a proveedores", value: vendors, detail: "De la factura del proveedor a su último pago." },
  ];
  if (timing.every(item => item.value == null)) return <Card className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
    <h2>Capital de trabajo</h2>
    <p className="text-sm text-muted">Aparecerá cuando el ERP tenga cobros y pagos conciliados de facturas emitidas en el período.</p>
  </Card>;
  return <Card className="grid gap-4">
    <div><h2>Capital de trabajo</h2><p className="mt-1 text-xs text-muted">Días promedio de cobros y pagos conciliados de facturas emitidas en el período.</p></div>
    <dl className="grid gap-px overflow-hidden rounded-xl border border-line bg-line sm:grid-cols-2 xl:grid-cols-5">
      {timing.map(({ label, value, detail }) => <div key={label} className="grid content-start gap-1.5 bg-canvas p-4">
        <dt className="text-sm font-semibold">{label}</dt>
        <dd className="text-2xl font-bold tabular-nums text-navy">{value == null ? "—" : number(value, 1)}
          {value != null && <span className="ml-1.5 text-sm font-medium text-muted">días</span>}</dd>
        <dd className="text-xs text-muted">{detail}</dd>
      </div>)}
      <div className="grid content-start gap-1.5 bg-navy p-4 text-white sm:col-span-2 xl:col-span-1">
        <dt className="text-sm font-semibold">Ciclo de caja</dt>
        <dd className="text-2xl font-bold tabular-nums">{cycle == null ? "—" : number(cycle, 1)}
          {cycle != null && <span className="ml-1.5 text-sm font-medium text-slate-300">días</span>}</dd>
        <dd className="text-xs text-slate-300">{cycle == null ? "Requiere cobro, inventario y pago a proveedores." : "Cobro + inventario − pago a proveedores."}</dd>
      </div>
    </dl>
  </Card>;
}
