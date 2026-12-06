"use client";

import { useEffect, useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { SolarIcon } from "@/components/ui/solar-icon";
import { PlanFeatures } from "@/components/admin/plan-features";
import { api, type Plan } from "@/lib/api";
import { priceUSD, type CommercialPlan } from "@/lib/pricing";

type Scope = Record<string, string[]>;
type DemoSettings = {
  plan_tier: Plan;
  is_active: boolean;
  has_dual_sales_channels: boolean;
  scope: Scope;
};
export type DemoCompanyData = DemoSettings & {
  id: string;
  company_name: string;
  data_updated_at: string;
  companies: { id: number; name: string; warehouses: string[] }[];
};

const demoPath = "/superadmin/demo";
const dateFormat = new Intl.DateTimeFormat("es-VE", { dateStyle: "medium", timeStyle: "short", timeZone: "America/Caracas" });

export function DemoCompany({ plans, onSave }: { plans: CommercialPlan[]; onSave: (value: DemoCompanyData) => void }) {
  const [previous, setPrevious] = useState<DemoCompanyData>();
  const [draft, setDraft] = useState<DemoSettings>();
  const [pending, setPending] = useState<"save" | "refresh">();
  const [notice, setNotice] = useState<{ error: boolean; text: string }>();

  useEffect(() => {
    const controller = new AbortController();
    api<DemoCompanyData>(demoPath, { signal: controller.signal }).then((value) => {
      setPrevious(value);
      setDraft(value);
    }).catch((issue: Error) => {
      if (!controller.signal.aborted) setNotice({ error: true, text: issue.message });
    });
    return () => controller.abort();
  }, []);

  if (!previous || !draft) return <p role={notice?.error ? "alert" : "status"} className={notice?.error ? "notice-error" : "empty"}>
    {notice?.text ?? "Cargando la empresa demo…"}
  </p>;

  const plan = plans.find((item) => item.id === draft.plan_tier);
  const companyCount = Object.keys(draft.scope).length;
  const warehouseCount = Object.values(draft.scope).flat().length;
  const valid = !!plan && companyCount > 0 && companyCount <= plan.legal_entity_limit &&
    (plan.warehouse_limit === null || warehouseCount <= plan.warehouse_limit);
  const changed = draft.plan_tier !== previous.plan_tier || draft.is_active !== previous.is_active ||
    draft.has_dual_sales_channels !== previous.has_dual_sales_channels ||
    JSON.stringify(draft.scope) !== JSON.stringify(previous.scope);

  function chooseWarehouse(company: number, warehouse: string, checked: boolean) {
    setDraft((current) => {
      if (!current) return current;
      const scope = { ...current.scope };
      const existing = scope[company] ?? [];
      const next = checked ? [...existing, warehouse].sort() : existing.filter((name) => name !== warehouse);
      if (next.length) scope[company] = next;
      else delete scope[company];
      return { ...current, scope };
    });
  }

  async function run(action: "save" | "refresh") {
    if (!draft) return;
    setPending(action);
    setNotice(undefined);
    try {
      const result = await api<DemoCompanyData>(action === "save" ? demoPath : `${demoPath}/refresh`, action === "save" ? {
        method: "PATCH",
        body: JSON.stringify({ plan_tier: draft.plan_tier, is_active: draft.is_active,
          has_dual_sales_channels: draft.has_dual_sales_channels, scope: draft.scope }),
      } : { method: "POST" });
      setPrevious(result);
      setDraft(result);
      onSave(result);
      setNotice({ error: false, text: action === "save" ? "Configuración demo guardada." : "Datos de demostración actualizados." });
    } catch (issue) {
      setNotice({ error: true, text: (issue as Error).message });
    } finally { setPending(undefined); }
  }
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (valid && changed) void run("save");
  }

  return <form onSubmit={submit} className="grid gap-4" aria-busy={!!pending}>
    <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-teal-soft px-4 py-3 text-sidebar">
      <div className="flex items-center gap-2 font-semibold"><SolarIcon name="test-tube" /> Datos de demostración</div>
      <span className="text-xs">Actualizados el {dateFormat.format(new Date(previous.data_updated_at))}</span>
    </div>
    <fieldset disabled={!!pending} className="grid gap-4">
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="field-label">Plan de demostración
          <select className="field" value={draft.plan_tier} onChange={(event) => setDraft({ ...draft, plan_tier: event.target.value as Plan })}>
            {plans.map((item) => <option key={item.id} value={item.id}>{item.name} · {priceUSD(item.monthly_usd)}/mes</option>)}
          </select>
        </label>
        <label className="field-label">Estado de acceso
          <select className="field" value={draft.is_active ? "active" : "inactive"} onChange={(event) => setDraft({ ...draft, is_active: event.target.value === "active" })}>
            <option value="inactive">Desactivada</option><option value="active">Activa</option>
          </select>
        </label>
      </div>
      <PlanFeatures plan={plan} />
      <p className="text-xs text-muted">Genera la clave temporal en Usuarios de la empresa. Al desactivar la demo se cierran sus sesiones.</p>
      <fieldset className="grid gap-3 rounded-xl border border-line p-4">
        <legend className="px-2 text-sm font-semibold">Razones sociales y almacenes</legend>
        <p className="text-xs text-muted">
          {companyCount} de {plan?.legal_entity_limit} razones sociales · {warehouseCount} almacenes
          {plan?.warehouse_limit && ` (máximo ${plan.warehouse_limit})`}
        </p>
        <div className="grid gap-2 sm:grid-cols-2">
          {previous.companies.map((company) => <div key={company.id} className="grid content-start gap-2 rounded-lg bg-canvas p-3">
            <p className="text-sm font-semibold">{company.name}</p>
            <div className="flex flex-wrap gap-x-4 gap-y-2">{company.warehouses.map((name) => <label key={name} className="flex items-center gap-1.5 text-xs text-muted">
              <input type="checkbox" className="accent-primary" checked={draft.scope[company.id]?.includes(name) ?? false}
                onChange={(event) => chooseWarehouse(company.id, name, event.target.checked)} /> {name}
            </label>)}</div>
          </div>)}
        </div>
        {!valid && <p className="text-xs font-medium text-crimson" role="status">Selecciona al menos un almacén y respeta los límites del plan.</p>}
      </fieldset>
      <label className="flex items-center gap-2 text-sm font-medium">
        <input type="checkbox" role="switch" className="accent-primary" checked={draft.has_dual_sales_channels}
          onChange={(event) => setDraft({ ...draft, has_dual_sales_channels: event.target.checked })} />
        Mostrar segmentación Al Mayor / Al Detal
      </label>
    </fieldset>
    {notice && <p role={notice.error ? "alert" : "status"} className={notice.error ? "notice-error" : "notice-ok"}>{notice.text}</p>}
    <div className="flex flex-wrap justify-end gap-2 border-t border-line pt-3">
      <Button variant="outline" disabled={!!pending || changed} onClick={() => void run("refresh")}>
        <SolarIcon name="refresh" /> {pending === "refresh" ? "Actualizando…" : "Actualizar datos demo"}
      </Button>
      <Button type="submit" disabled={!!pending || !changed || !valid}>{pending === "save" ? "Guardando…" : "Guardar configuración"}</Button>
    </div>
  </form>;
}
