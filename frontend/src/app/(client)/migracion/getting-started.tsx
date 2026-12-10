"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Card } from "@/components/ui/card";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";

type Summary = { products: number; customers: number; warehouses: number; retail_warehouses: number; providers: number; sales: number;
  rate_today: boolean; opening_balances: number };
const HIDDEN_KEY = "kortex-primeros-pasos-oculto";

const steps: { title: string; detail: string; href: string; action: string; done: (data: Summary) => boolean; optional?: boolean }[] = [
  { title: "Crea tus almacenes", detail: "Uno basta. Si vendes al mayor y al detal, crea uno de cada tipo.", href: "/almacen",
    action: "Ir a Productos y almacén", done: (data) => data.warehouses > 0 },
  { title: "Carga tus productos", detail: "Impórtalos desde Treinta o un Excel, con su existencia, o créalos uno por uno.", href: "/migracion",
    action: "Migración inicial", done: (data) => data.products > 0 },
  { title: "Carga tus clientes", detail: "Con su RIF, teléfono, lista de precios y crédito. Para ventas al detal basta «Consumidor final».",
    href: "/migracion", action: "Migración inicial", done: (data) => data.customers > 0, optional: true },
  { title: "Revisa la tasa BCV de hoy", detail: "Los precios están en USD y los cobros en Bs se calculan con esta tasa.",
    href: "/finanzas/ventas-financiadas/tasas", action: "Ver tasas", done: (data) => data.rate_today },
  { title: "Carga lo que te deben", detail: "Si tienes clientes con deudas (fiados), súbelas para cobrarlas aquí.", href: "/migracion",
    action: "Migración inicial", done: (data) => data.opening_balances > 0, optional: true },
  { title: "Registra tu financiadora", detail: "Si vendes con Cashea u otra app, registra su inicial, cuotas y comisión.",
    href: "/finanzas/ventas-financiadas/financiadoras", action: "Financiadoras", done: (data) => data.providers > 0, optional: true },
  { title: "Haz tu primera venta", detail: "En Venta rápida: busca el producto, elige la forma de pago y cobra.", href: "/facturacion/caja",
    action: "Venta rápida", done: (data) => data.sales > 0 },
];

/** Lista de primeros pasos para una empresa nueva; desaparece sola cuando todo lo necesario está hecho. */
export function GettingStarted({ className }: { className?: string }) {
  const [data, setData] = useState<Summary>();
  const [hidden, setHidden] = useState(true);
  useEffect(() => {
    setHidden(localStorage.getItem(HIDDEN_KEY) === "1");
    const controller = new AbortController();
    api<Summary>("/migracion/resumen", { signal: controller.signal }).then(setData).catch(() => undefined);
    return () => controller.abort();
  }, []);
  if (!data || hidden) return null;
  const required = steps.filter((step) => !step.optional);
  const done = required.filter((step) => step.done(data)).length;
  if (done === required.length) return null;
  const next = steps.find((step) => !step.optional && !step.done(data));
  return <Card className={cn("grid gap-3", className)}>
    <div className="flex flex-wrap items-start justify-between gap-2">
      <div><h2>Primeros pasos</h2><p className="text-sm text-muted">{done} de {required.length} listos. Sigue el orden y en pocos minutos estarás vendiendo.</p></div>
      <button type="button" className="text-sm font-semibold text-muted hover:underline" onClick={() => { localStorage.setItem(HIDDEN_KEY, "1"); setHidden(true); }}>Ocultar</button>
    </div>
    <div className="h-2 overflow-hidden rounded-full bg-canvas" role="progressbar" aria-valuemin={0} aria-valuemax={required.length} aria-valuenow={done}>
      <div className="h-full rounded-full bg-primary" style={{ width: `${(100 * done) / required.length}%` }} /></div>
    <ol className="grid gap-2">{steps.map((step, index) => {
      const complete = step.done(data);
      return <li key={step.title} className={cn("flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line p-3", step === next && "border-primary bg-brand-soft")}>
        <div className="flex min-w-0 gap-3">
          <span aria-hidden="true" className={cn("grid size-7 shrink-0 place-items-center rounded-full text-sm font-bold", complete ? "bg-primary text-white" : "bg-canvas text-muted")}>
            {complete ? "✓" : index + 1}</span>
          <div className="min-w-0"><p className={cn("font-semibold", complete && "text-muted line-through")}>{step.title}{step.optional && <span className="font-normal text-muted"> (opcional)</span>}
            <span className="sr-only">{complete ? ": listo" : ": pendiente"}</span></p>
            {!complete && <p className="text-sm text-muted">{step.detail}</p>}</div>
        </div>
        {!complete && <Link className={cn("rounded-xl px-3 py-2 text-sm font-semibold", step === next ? "bg-primary text-white" : "border border-line")} href={step.href}>{step.action}</Link>}
      </li>;
    })}</ol>
  </Card>;
}
