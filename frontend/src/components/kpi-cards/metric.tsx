import { Card } from "@/components/ui/card";
import { SolarIcon, type SolarIconName } from "@/components/ui/solar-icon";
import { cn } from "@/lib/utils";

export function Metric({ label, value, detail, icon, tone = "blue", change }: {
  label: string; value: string; detail: string; icon: SolarIconName;
  tone?: "blue" | "teal" | "amber" | "red" | "dark"; change?: number | null;
}) {
  const dark = tone === "dark";
  return <Card className={cn("flex min-h-[145px] flex-col justify-between gap-3 p-4.5", dark && "border-primary bg-linear-to-br from-ink to-primary text-white")}>
    <div className="flex items-center justify-between gap-2">
      <span className={cn("icon-tile", tone === "teal" && "bg-teal-soft text-teal", tone === "amber" && "bg-amber-soft text-amber",
        tone === "red" && "bg-crimson-soft text-crimson", dark && "bg-white/15 text-[#2DD4BF]")}>
        <SolarIcon name={icon} size={24} className="size-6" />
      </span>
      {change !== undefined && change !== null && <span title="Variación frente al período anterior"
        className={cn("inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-semibold", change >= 0 ? "bg-teal-soft text-[#005049]" : "bg-crimson-soft text-[#920028]")}>
        <SolarIcon name={change >= 0 ? "arrow-right-up" : "arrow-right-down"} size={13} />{change >= 0 ? "+" : ""}{change.toFixed(1)}%
      </span>}
    </div>
    <div><h2 className={cn("text-[13px] leading-5 font-semibold", dark ? "text-blue-100" : "text-muted")}>{label}</h2>
      <div className="mt-0.5 text-[25px] leading-8 font-bold tracking-tight">{value}</div>
      <div className={cn("mt-0.5 text-xs", dark ? "text-blue-100" : "text-muted")}>{detail}</div>
    </div>
  </Card>;
}
