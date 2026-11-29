import type { ReactNode } from "react";
import { cn } from "@/lib/utils";
import { KortexSpinner } from "./kortex-spinner";

export type DashboardSkeletonModule = "pulso" | "ventas" | "finanzas" | "inventario" | "superadmin";

const panels = {
  pulso: { kpis: 4, first: "lg:col-span-8", second: "lg:col-span-4", table: "lg:col-span-7", side: "lg:col-span-5" },
  ventas: { kpis: 3, first: "lg:col-span-6", second: "lg:col-span-6", table: "lg:col-span-12" },
  finanzas: { kpis: 3, first: "lg:col-span-6", second: "lg:col-span-6", table: "lg:col-span-12" },
  inventario: { kpis: 4, first: "lg:col-span-7", second: "lg:col-span-5", table: "lg:col-span-12" },
};
const bars = ["h-[30%]", "h-[52%]", "h-[39%]", "h-[67%]", "h-[58%]", "h-[74%]", "h-[68%]", "h-[88%]"];
const rows = ["w-4/5", "w-3/5", "w-full", "w-2/3"];

function Shape({ className }: { className: string }) {
  return <div aria-hidden="true" className={cn("rounded-md bg-slate-200/60 motion-safe:animate-pulse", className)} />;
}

function Panel({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={cn("min-w-0 rounded-2xl border border-slate-200/80 bg-white p-5", className)}>{children}</div>;
}

function PanelTitle() {
  return <div className="grid gap-2">
    <Shape className="h-4 w-44 max-w-full" />
    <Shape className="h-3 w-60 max-w-full" />
  </div>;
}

function Rows() {
  return <div aria-hidden="true" className="mt-4 grid">
    <Shape className="h-8 rounded-lg" />
    {rows.map((width) => (
      <div key={width} className="grid h-11 grid-cols-[2fr_1fr_1fr] items-center gap-4 border-b border-slate-200/70 last:border-b-0">
        <Shape className={cn("h-2.5", width)} />
        <Shape className="h-2.5 w-4/5" />
        <Shape className="h-2.5 w-3/5 justify-self-end" />
      </div>
    ))}
  </div>;
}

function Chart({ donut, primary }: { donut?: boolean; primary?: boolean }) {
  return <div className="relative mt-4 grid h-60 place-items-center">
    {donut ? (
      <div aria-hidden="true" className="size-36 rounded-full border-[17px] border-slate-200/60 motion-safe:animate-pulse" />
    ) : (
      <div aria-hidden="true" className="absolute inset-x-2 inset-y-4 flex items-end justify-between gap-2 border-b border-l border-slate-200/80 p-3">
        {bars.map((height) => <Shape key={height} className={cn("w-[9%] rounded-b-none", height)} />)}
      </div>
    )}
    {primary && <div className="relative rounded-2xl bg-white/95 px-5 py-3 ring-1 ring-slate-200/80">
      <KortexSpinner />
    </div>}
  </div>;
}

function AdminSkeleton() {
  return <>
    <Panel>
      <PanelTitle />
      <Shape className="mt-4 h-7 w-32 rounded-full" />
    </Panel>
    <div className="grid gap-5 lg:grid-cols-12">
      <Panel className="lg:col-span-7">
        <PanelTitle />
        <div className="relative">
          <div className="mt-5 grid gap-4">
            {[1, 2, 3].map((field) => <Shape key={field} className="h-11 w-full" />)}
          </div>
          <div className="absolute inset-0 grid place-items-center">
            <div className="rounded-2xl bg-white/95 px-5 py-3 ring-1 ring-slate-200/80"><KortexSpinner /></div>
          </div>
        </div>
      </Panel>
      <Panel className="lg:col-span-5"><PanelTitle /><Rows /></Panel>
    </div>
  </>;
}

export function DashboardSkeleton({ module, embedded = false }: {
  module: DashboardSkeletonModule;
  embedded?: boolean;
}) {
  const Root = embedded ? "div" : "main";
  if (module === "superadmin") return <Root className={cn("grid gap-5", !embedded && "workspace")}><AdminSkeleton /></Root>;

  const layout = panels[module];
  const inventory = module === "inventario";
  return <Root className={cn("grid gap-5", !embedded && "workspace")}>
    <div aria-hidden="true" className={cn("grid gap-4", layout.kpis === 4 ? "sm:grid-cols-2 xl:grid-cols-4" : "sm:grid-cols-3")}>
      {Array.from({ length: layout.kpis }, (_, index) => (
        <Panel key={index} className="grid min-h-[145px] content-between gap-3">
          <Shape className="size-9 rounded-xl" />
          <div className="grid gap-2"><Shape className="h-3 w-28 max-w-full" /><Shape className="h-6 w-36 max-w-full" /><Shape className="h-2.5 w-24" /></div>
        </Panel>
      ))}
    </div>
    <div className="grid gap-5 lg:grid-cols-12">
      <Panel className={layout.first}><PanelTitle />{inventory ? <Rows /> : <Chart primary />}</Panel>
      <Panel className={layout.second}><PanelTitle /><Chart donut={inventory || module === "pulso"} primary={inventory} /></Panel>
      <Panel className={layout.table}><PanelTitle /><Rows /></Panel>
      {module === "pulso" && <Panel className={panels.pulso.side}><PanelTitle /><Rows /></Panel>}
    </div>
  </Root>;
}
