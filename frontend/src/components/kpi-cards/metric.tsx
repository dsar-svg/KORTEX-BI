"use client";

import { useId, useRef, useState, type ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { SolarIcon, type SolarIconName } from "@/components/ui/solar-icon";
import { cn, number } from "@/lib/utils";

export function Metric({ label, value, detail, icon, tone = "blue", change, breakdown, action }: {
  label: string; value: string; detail: string; icon: SolarIconName;
  tone?: "blue" | "teal" | "amber" | "red" | "dark"; change?: number | null; breakdown?: ReactNode; action?: { label: string; run: () => void };
}) {
  const dark = tone === "dark";
  const dialog = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const [open, setOpen] = useState(false);
  return <><Card data-report-metric={JSON.stringify([label, value])} className={cn(
    "relative flex min-h-[145px] flex-col justify-between gap-3 p-4.5",
    (action || breakdown) && "transition-shadow hover:ring-2 hover:ring-primary/30 focus-within:ring-2 focus-within:ring-primary/40",
    dark && "border-primary bg-linear-to-br from-ink to-primary text-white",
  )}>
    <div className="flex items-center justify-between gap-2">
      <span className={cn("icon-tile", tone === "teal" && "bg-teal-soft text-teal", tone === "amber" && "bg-amber-soft text-amber",
        tone === "red" && "bg-crimson-soft text-crimson", dark && "bg-white/15 text-[#2DD4BF]")}>
        <SolarIcon name={icon} size={24} className="size-6" />
      </span>
      {change !== undefined && change !== null && <span title="Variación frente al período anterior"
        className={cn("inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-semibold", change >= 0 ? "bg-teal-soft text-[#005049]" : "bg-crimson-soft text-[#920028]")}>
        <SolarIcon name={change >= 0 ? "arrow-right-up" : "arrow-right-down"} size={13} />{change >= 0 ? "+" : ""}{number(change, 1)}%
      </span>}
    </div>
    <div><h2 className={cn("text-[13px] leading-5 font-semibold", dark ? "text-blue-100" : "text-muted")}>{label}</h2>
      <div className="mt-0.5 text-[25px] leading-8 font-bold tracking-tight">{value}</div>
      <div className="mt-0.5 flex flex-wrap items-baseline justify-between gap-x-2 gap-y-0.5">
        <span className={cn("text-xs", dark ? "text-blue-100" : "text-muted")}>{detail}</span>
        {action ? <button type="button" onClick={action.run} className="font-semibold text-xs text-primary after:absolute after:inset-0 after:rounded-2xl">{action.label}</button>
          : breakdown && <span className={cn("text-xs font-semibold", dark ? "text-white" : "text-primary")}>Ver detalle</span>}
      </div>
    </div>
    {breakdown && <button type="button" aria-label={`Ver detalle de ${label}`} aria-haspopup="dialog"
      className={cn("absolute inset-0 flex cursor-pointer items-start justify-end rounded-2xl p-3.5 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary", dark ? "text-white" : "text-primary")}
      onClick={() => { setOpen(true); dialog.current?.showModal(); }}>
      {(change === undefined || change === null) && <SolarIcon name="alt-arrow-down" size={16} />}
    </button>}
  </Card>
    {breakdown && <dialog ref={dialog} aria-labelledby={titleId} onClose={() => setOpen(false)}
      className="m-auto max-h-[85dvh] w-[min(52rem,calc(100%_-_2rem))] overflow-y-auto rounded-2xl border border-line bg-white p-5 text-ink shadow-xl backdrop:bg-ink/35 sm:p-6">
      <header className="mb-5 flex items-start justify-between gap-3">
        <div><h2 id={titleId}>{label}</h2><p className="mt-1 text-xl font-bold text-primary">{value}</p><p className="text-sm text-muted">{detail}</p></div>
        <form method="dialog"><Button type="submit" variant="outline" autoFocus>Cerrar</Button></form>
      </header>
      {open && breakdown}
    </dialog>}
  </>;
}
