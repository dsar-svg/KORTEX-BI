"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { SolarIcon } from "@/components/ui/solar-icon";
import { useLogout } from "@/components/layout/session";
import { ErpSetupQuote } from "@/components/admin/erp-setup-quote";
import { ErpScope } from "@/components/admin/erp-scope";
import { DemoCompany, type DemoCompanyData } from "@/components/admin/demo-company";
import { PlanFeatures } from "@/components/admin/plan-features";
import { TenantUsers } from "@/components/admin/tenant-users";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { DashboardSkeleton } from "@/components/ui/dashboard-skeleton";
import { api, type Plan } from "@/lib/api";
import { priceUSD, setupBase, type AdminPricing } from "@/lib/pricing";
import { cn } from "@/lib/utils";

const salesChannelRules = {
  journal_pos: "Por Diario / Punto de Venta",
  sales_team: "Por Equipo de Ventas",
  pricelist: "Por Lista de Precios",
};

type Tenant = {
  id: string; company_name: string; product_type: "erp" | "connected"; paid_seats: number; plan_tier: Plan; base_currency: string; is_active: boolean; is_demo: boolean;
  ai_packages: number; extra_users: number; extra_entities: number; financing_enabled: boolean; legacy_channels: boolean;
  single_channel: "retail" | "wholesale"; has_dual_sales_channels: boolean; sales_channel_rule: keyof typeof salesChannelRules;
  wholesale_erp_values: string[]; retail_erp_values: string[];
};
type Connector = {
  id: string; tenant_id: string; erp_type: "odoo_17" | "profit_plus" | "excel"; url: string; db_name: string; username: string;
  last_sync_at: string | null; sync_status: "healthy" | "error" | null; last_error_message: string | null;
};
type SyncLog = { id: string; occurred_at: string; action: string; succeeded: boolean; message: string };

function SalesChannelFields({ tenant, enabled, onChange, price }: {
  tenant?: Tenant; enabled: boolean; onChange: (value: boolean) => void; price: number;
}) {
  return <fieldset className="grid gap-3 rounded-xl border border-line p-4">
    <legend className="px-2 font-semibold">Canales de venta</legend>
    <label className="flex cursor-pointer items-start gap-3">
      <span className="relative mt-0.5 shrink-0">
        <input className="peer sr-only" name="has_dual_sales_channels" type="checkbox" role="switch"
          checked={enabled} onChange={(event) => onChange(event.target.checked)} aria-describedby="sales-channel-help" />
        <span aria-hidden="true" className="block h-6 w-11 rounded-full bg-slate-300 transition-colors peer-checked:bg-teal peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-primary" />
        <span aria-hidden="true" className="pointer-events-none absolute top-1 left-1 size-4 rounded-full bg-white shadow transition-transform peer-checked:translate-x-5" />
      </span>
      <span className="text-sm font-semibold">Mayor y detal · {price ? `${priceUSD(price)}/mes` : "Incluido"}</span>
    </label>
    <p className="text-xs text-muted" id="sales-channel-help">Actívalo si la empresa maneja ambos canales de venta en su ERP para mostrar el filtro y comparativa en sus reportes.</p>
    {!enabled && <label className="field-label">Canal de venta
      <select name="single_channel" className="field" defaultValue={tenant?.single_channel ?? "retail"}>
        <option value="retail">Al detal</option><option value="wholesale">Al mayor</option>
      </select>
    </label>}
    <div className={enabled ? "grid gap-3" : "hidden"}>
      <label className="field-label">Regla de detección en el ERP
        <select name="sales_channel_rule" className="field" defaultValue={tenant?.sales_channel_rule ?? "journal_pos"}>
          {Object.entries(salesChannelRules).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
      </label>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="field-label">Nombres ERP para Al Mayor
          <textarea className="field" name="wholesale_erp_values" rows={3} defaultValue={tenant?.wholesale_erp_values.join("\n")} />
        </label>
        <label className="field-label">Nombres ERP para Al Detal
          <textarea className="field" name="retail_erp_values" rows={3} defaultValue={tenant?.retail_erp_values.join("\n")} />
        </label>
      </div>
      <p className="text-xs text-muted">Escribe un nombre del ERP por línea. Si cambias la regla o los nombres, vuelve a sincronizar para clasificar las facturas.</p>
    </div>
  </fieldset>;
}

function TenantManager({ tenants, selected, pricing, onChange, onSave, onSaveDemo }: {
  tenants: Tenant[]; selected: Tenant | undefined; onChange: (id: string) => void; onSave: (tenant: Tenant) => void;
  pricing: AdminPricing; onSaveDemo: (value: DemoCompanyData) => void;
}) {
  const [creating, setCreating] = useState(false);
  const [contract, setContract] = useState<{ product: Tenant["product_type"]; seats: string }>();
  const product = contract?.product ?? (creating ? "erp" : selected?.product_type ?? "erp");
  const seats = contract?.seats ?? String(creating ? 8 : selected?.paid_seats ?? 8);
  const plans = product === "erp" ? pricing.plans : pricing.connected_plans;
  const [planSelection, setPlanSelection] = useState<{ key: string; plan: Plan } | null>(null);
  const [notice, setNotice] = useState<{ error: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const formKey = creating ? "new" : selected?.id ?? "";
  const plan = planSelection?.key === formKey ? planSelection.plan : creating ? "pulso" : selected?.plan_tier ?? "pulso";
  const [options, setOptions] = useState<{ dual: boolean; financing: boolean; users: number; entities: number; packages: number }>();
  const current = creating ? undefined : selected;
  const addons = options ?? { dual: current?.has_dual_sales_channels ?? false, financing: current?.financing_enabled ?? false,
    packages: current?.ai_packages ?? 0, users: current?.extra_users ?? 0, entities: current?.extra_entities ?? 0 };
  const costs = pricing.addon_prices;
  const dualPrice = current?.legacy_channels || plan === "estratega" ? 0 : costs.dual_channels;
  const financingAvailable = product === "erp" && plan === "pulso";
  const extraUsers = plan === "estratega" ? 0 : addons.users;
  const packages = plan === "estratega" ? addons.packages : 0;
  const surcharge = packages * costs.ai_packages + (addons.dual ? dualPrice : 0) + (financingAvailable && addons.financing ? costs.financing : 0)
    + extraUsers * costs.extra_users + addons.entities * costs.extra_entities;
  const planName = (tier: Plan) => pricing.plans.find((item) => item.id === tier)?.name;
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setNotice(null);
    const form = Object.fromEntries(new FormData(event.currentTarget));
    const channels = {
      has_dual_sales_channels: addons.dual, single_channel: form.single_channel,
      ai_packages: packages, extra_users: extraUsers, extra_entities: addons.entities, financing_enabled: financingAvailable && addons.financing,
      sales_channel_rule: form.sales_channel_rule,
      wholesale_erp_values: String(form.wholesale_erp_values).split(/\r?\n/).map((value) => value.trim()).filter(Boolean),
      retail_erp_values: String(form.retail_erp_values).split(/\r?\n/).map((value) => value.trim()).filter(Boolean),
    };
    try {
      const tenant = await api<Tenant>(creating ? "/superadmin/tenants" : `/superadmin/tenants/${selected?.id}`, {
        method: creating ? "POST" : "PATCH",
        body: JSON.stringify(creating ? { ...form, ...channels } : {
          product_type: product, paid_seats: form.paid_seats, plan_tier: form.plan_tier, is_active: form.is_active === "active", ...channels,
        }),
      });
      onSave(tenant);
      setOptions(undefined); setContract(undefined);
      setCreating(false);
      setNotice({ error: false, text: "Empresa guardada." });
    } catch (error) { setNotice({ error: true, text: error instanceof Error ? error.message : "No se pudo guardar la empresa." }); }
    finally { setBusy(false); }
  }
  return <div className="grid gap-5 xl:grid-cols-[5fr_7fr]">
    <Card className="grid content-start gap-4">
      <div className="flex flex-wrap items-center justify-between gap-2"><h2>Empresas</h2>
        <Button variant="outline" onClick={() => { setCreating(true); setPlanSelection(null); setOptions(undefined); setContract(undefined); setNotice(null); }}><SolarIcon name="add-circle" /> Nueva empresa</Button>
      </div>
      {!tenants.length && <p className="empty">Todavía no hay empresas.</p>}
      <ul className="grid gap-2">{tenants.map((tenant) => <li key={tenant.id}>
        <button type="button" className={cn("flex w-full items-center gap-3 rounded-xl border border-line p-3 text-left hover:bg-canvas", !creating && selected?.id === tenant.id && "border-primary/25 bg-brand-soft")}
          onClick={() => { onChange(tenant.id); setCreating(false); setPlanSelection(null); setOptions(undefined); setContract(undefined); setNotice(null); }}>
          <span className={cn("icon-tile", tenant.is_demo && "bg-teal-soft text-sidebar")}><SolarIcon name={tenant.is_demo ? "test-tube" : "buildings-2"} /></span>
          <span><strong className="block">{tenant.company_name}</strong><small className="text-muted">{tenant.product_type === "connected" ? "Conectado" : "ERP"} · {planName(tenant.plan_tier)} · {tenant.is_active ? "Activa" : tenant.is_demo ? "Desactivada" : "Suspendida"}</small></span>
        </button>
      </li>)}</ul>
    </Card>
    <Card className="grid content-start gap-4">
      <h2>{creating ? "Registrar empresa" : selected?.company_name}</h2>
      {!creating && !selected ? <p className="empty">Selecciona una empresa.</p> : !creating && selected?.is_demo ?
        <DemoCompany plans={pricing.plans} onSave={onSaveDemo} /> :
        <form key={formKey} onSubmit={submit} className="grid gap-4">
          {creating && <label className="field-label">Razón social<input className="field" name="company_name" required maxLength={240} /></label>}
          <div className="grid gap-4 sm:grid-cols-2">
            <label className="field-label">Producto<select className="field" name="product_type" value={product}
              onChange={event => setContract({ product: event.target.value as Tenant["product_type"], seats })}>
              <option value="erp">KÓRTEX ERP</option><option value="connected">KÓRTEX Conectado · Odoo 17</option>
            </select></label>
            <label className="field-label">Plan<select className="field" name="plan_tier" value={plan} onChange={(event) => setPlanSelection({ key: formKey, plan: event.target.value as Plan })}>
              {plans.map(item => <option key={item.id} value={item.id}>{item.name} · {item.seat_price_usd ? `${priceUSD(item.seat_price_usd)}/usuario al mes` : `${priceUSD(item.monthly_usd)}/mes`}</option>)}</select></label>
            {creating ? <label className="field-label">Moneda base<input className="field" name="base_currency" defaultValue="USD" pattern="[A-Za-z]{3}" required /></label> :
              <label className="field-label">Estado<select className="field" name="is_active" defaultValue={selected?.is_active ? "active" : "suspended"}><option value="active">Activa</option><option value="suspended">Suspendida</option></select></label>}
          </div>
          {plan === "estratega" && <label className="field-label">Usuarios contratados (mínimo 8)
            <input className="field" name="paid_seats" value={seats} type="number" min={8} max={2147483647} required
              onChange={event => setContract({ product, seats: event.target.value })} />
          </label>}
          <PlanFeatures plan={plans.find(item => item.id === plan)} />
          <fieldset className="grid gap-3 rounded-xl border border-line p-4 sm:grid-cols-2">
            <legend className="px-2 font-semibold">Complementos mensuales</legend>
            {plan !== "estratega" && <label className="field-label">Usuarios extra · {priceUSD(costs.extra_users)} c/u
              <input className="field" type="number" min={0} max={1000000} value={addons.users}
                onChange={event => setOptions({ ...addons, users: Number(event.target.value) })} /></label>}
            {plan === "estratega" && <label className="field-label">Paquetes de 1.000 consultas IA · {priceUSD(costs.ai_packages)} al mes c/u
              <input className="field" type="number" min={0} max={1000000} value={addons.packages}
                onChange={event => setOptions({ ...addons, packages: Number(event.target.value) })} /></label>}
            <label className="field-label">Razones sociales extra · {priceUSD(costs.extra_entities)} c/u
              <input className="field" type="number" min={0} max={1000000} value={addons.entities}
                onChange={event => setOptions({ ...addons, entities: Number(event.target.value) })} /></label>
            {financingAvailable && <label className="flex items-center gap-2 text-sm sm:col-span-2">
              <input type="checkbox" checked={addons.financing} onChange={event => setOptions({ ...addons, financing: event.target.checked })} />
              Ventas financiadas · {priceUSD(costs.financing)}/mes
            </label>}
          </fieldset>
          <SalesChannelFields tenant={current} enabled={addons.dual} price={dualPrice}
            onChange={dual => setOptions({ ...addons, dual })} />
          <ErpSetupQuote key={product} plan={plans.find(item => item.id === plan)!} seats={Number(seats)} surcharge={surcharge}
            credit={current?.product_type === product ? setupBase(plans.find(item => item.id === current.plan_tier)!, current.paid_seats) : 0}
            newEntities={Math.max(0, addons.entities - (current?.extra_entities ?? 0))}
            newDual={addons.dual && !current?.has_dual_sales_channels}
            newFinancing={financingAvailable && addons.financing && !current?.financing_enabled} />
          {creating && <fieldset className="grid gap-3 rounded-xl border border-line p-4">
            <legend className="px-2 font-semibold">Cuenta de dirección inicial</legend>
            <label className="field-label">Nombre<input className="field" name="owner_name" required maxLength={240} /></label>
            <label className="field-label">Correo<input className="field" name="owner_email" required type="email" /></label>
            <label className="field-label">Contraseña inicial<input className="field" name="owner_password" type="password" autoComplete="new-password" minLength={8} required /></label>
          </fieldset>}
          {notice && <p role={notice.error ? "alert" : "status"} className={notice.error ? "notice-error" : "notice-ok"}>{notice.text}</p>}
          <Button type="submit" className="justify-self-end" disabled={busy}>{busy ? "Guardando…" : "Guardar empresa"}</Button>
        </form>}
    </Card>
    {!creating && selected && <div className="xl:col-start-2"><TenantUsers key={selected.id} tenantId={selected.id} /></div>}
  </div>;
}

function ConnectionPanel({ selected, connector, pricing, onSave }: {
  selected: Tenant; connector?: Connector; pricing: AdminPricing; onSave: (value: Connector) => void;
}) {
  const [logs, setLogs] = useState<SyncLog[]>([]);
  const [logError, setLogError] = useState("");
  const [pending, setPending] = useState("");
  const [scopeRefresh, setScopeRefresh] = useState(0);
  const [notice, setNotice] = useState<{ error: boolean; text: string } | null>(null);
  const base = `/superadmin/connectors/${selected.id}`;
  useEffect(() => {
    const controller = new AbortController();
    api<SyncLog[]>(`${base}/logs`, { signal: controller.signal }).then(setLogs).catch((error: Error) => {
      if (!controller.signal.aborted) setLogError(error.message);
    });
    return () => controller.abort();
  }, [base]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = Object.fromEntries(new FormData(form));
    setPending("save");
    setNotice(null);
    try {
      const value = await api<Connector>(base, { method: "PUT", body: JSON.stringify({ ...data, api_key: data.api_key || null }) });
      onSave(value);
      setScopeRefresh((value) => value + 1);
      (form.elements.namedItem("api_key") as HTMLInputElement).value = "";
      setNotice({ error: false, text: "Credenciales guardadas." });
    } catch (error) { setNotice({ error: true, text: error instanceof Error ? error.message : "No se pudieron guardar las credenciales." }); }
    finally { setPending(""); }
  }
  async function run(action: "test-connection" | "sync-now" | "import-excel", file?: File) {
    setPending(action);
    setNotice(null);
    try {
      const value = await api<Connector & { message: string }>(`${base}/${action}`, file ?
        { method: "POST", body: file, headers: { "Content-Type": file.type || "application/octet-stream" } } : { method: "POST" });
      onSave(value);
      if (action === "test-connection") setScopeRefresh((value) => value + 1);
      setNotice({ error: false, text: value.message });
    } catch (error) {
      setNotice({ error: true, text: error instanceof Error ? error.message : "No se pudo completar la operación." });
      try {
        const updated = (await api<Connector[]>("/superadmin/connectors")).find((item) => item.tenant_id === selected.id);
        if (updated) onSave(updated);
      } catch { /* El estado puede recuperarse al recargar la consola. */ }
    } finally {
      try { setLogs(await api<SyncLog[]>(`${base}/logs`)); setLogError(""); }
      catch (error) { setLogError(error instanceof Error ? error.message : "No se pudo actualizar el historial."); }
      setPending("");
    }
  }
  const excel = connector?.erp_type === "excel";
  const date = (value: string) => new Intl.DateTimeFormat("es-VE", { dateStyle: "short", timeStyle: "short", timeZone: "America/Caracas" }).format(new Date(value));
  return <>
    <Card className="flex flex-wrap items-center justify-between gap-4 bg-brand-soft/60">
      <div className="flex items-center gap-3">
        <span className="icon-tile size-12 bg-primary text-white"><SolarIcon name="database" /></span>
        <div><h2>{selected.company_name}</h2><p className="text-xs text-muted">Plan {pricing.plans.find((plan) => plan.id === selected.plan_tier)?.name} · {selected.is_active ? "Activa" : "Suspendida"}</p>
          <span className={cn("mt-2 inline-flex rounded-full px-2.5 py-1 text-xs font-semibold", connector?.sync_status === "healthy" ?
            "bg-teal-soft text-[#005049]" : connector?.sync_status === "error" ? "bg-crimson-soft text-[#920028]" : "bg-white text-muted")}>
            {connector?.sync_status === "healthy" ? "Conectado y sincronizado" : connector?.sync_status === "error" ? "Error de conexión o sincronización" : "Pendiente de sincronización"}
          </span>
          {connector?.last_sync_at && <span className="ml-2 font-mono text-xs text-muted">{date(connector.last_sync_at)}</span>}
        </div>
      </div>
      <Button disabled={!!pending || !connector || excel || !selected.is_active} onClick={() => void run("sync-now")}><SolarIcon name="refresh" />{pending === "sync-now" ? "Sincronizando…" : "Sincronizar ahora"}</Button>
    </Card>
    <div className="grid gap-5 xl:grid-cols-[7fr_5fr]">
      <Card className="grid content-start gap-4">
        <div><h2>Credenciales Odoo 17 (API)</h2><p className="mt-1 text-xs text-muted">Configura el acceso XML-RPC de la empresa seleccionada.</p></div>

        <form onSubmit={submit} className="grid gap-4">
          <input type="hidden" name="erp_type" value="odoo_17" />
          <label className="field-label">URL de la instancia<input name="url" required type="url" className="field" placeholder="https://empresa.odoo.com" defaultValue={connector?.url} /></label>
          <div className="grid gap-4 sm:grid-cols-2">
            <label className="field-label">Base de datos<input name="db_name" className="field" required defaultValue={connector?.db_name} /></label>
            <label className="field-label">Usuario de Odoo<input name="username" className="field" required autoComplete="off" defaultValue={connector?.username} /></label>
          </div>
          <label className="field-label">Clave API<input name="api_key" className="field" required={!connector}
            type="password" autoComplete="new-password" placeholder={connector ? "Introduce una clave para reemplazar la guardada" : "Introduce la clave de Odoo"} /></label>
          {notice && <p role={notice.error ? "alert" : "status"} className={notice.error ? "notice-error" : "notice-ok"}>{notice.text}</p>}
          <div className="flex flex-wrap justify-end gap-2 border-t border-line pt-3">
            <Button variant="outline" disabled={!!pending || !connector || !selected.is_active} onClick={() => void run("test-connection")}><SolarIcon name="test-tube" />{pending === "test-connection" ? "Probando…" : "Probar conexión guardada"}</Button>
            <Button type="submit" disabled={!!pending}>{pending === "save" ? "Guardando…" : "Guardar credenciales"}</Button>
          </div>
        </form>
      </Card>
      <Card className="grid content-start gap-4">
        <div><h2>Logs de Salud de Sincronización</h2><p className="mt-1 text-xs text-muted">Pruebas y sincronizaciones recientes.</p></div>
        {logError && <p className="notice-error" role="alert">{logError}</p>}
        {!logs.length && <p className="empty">Todavía no hay eventos para esta empresa.</p>}
        <ol className="grid max-h-[400px] gap-2 overflow-auto">{logs.map((log) => <li key={log.id} className="flex items-start gap-3 rounded-xl border border-line p-3">
          {log.succeeded ? <SolarIcon name="check-circle" size={18} className="mt-0.5 shrink-0 text-teal" /> : <SolarIcon name="close-circle" size={18} className="mt-0.5 shrink-0 text-crimson" />}
          <div><p className="font-semibold">{log.action === "sync" ? "Sincronización" : "Prueba de conexión"}</p><p className="text-xs text-muted">{log.message}</p><time className="mt-1 block font-mono text-xs text-muted">{date(log.occurred_at)}</time></div>
        </li>)}</ol>
      </Card>
    </div>
    {(!connector || excel) && <Card className="grid content-start gap-4">
      <div><h2>Carga por Excel (sin sistema administrativo)</h2><p className="mt-1 text-xs text-muted">
        Normaliza los registros del cliente en la plantilla (hojas Inventario y Ventas) y súbela. Cada carga reemplaza los datos anteriores.</p></div>
      {excel && notice && <p role={notice.error ? "alert" : "status"} className={notice.error ? "notice-error" : "notice-ok"}>{notice.text}</p>}
      <div className="flex flex-wrap justify-end gap-2 border-t border-line pt-3">
        <a className="inline-flex items-center gap-2 rounded-xl border border-line px-4 py-2 text-sm font-semibold" href="/api/superadmin/excel-template" download>
          <SolarIcon name="download" />Descargar plantilla</a>
        <label className={cn("inline-flex cursor-pointer items-center gap-2 rounded-xl bg-primary px-4 py-2 text-sm font-semibold text-white",
          (!!pending || !selected.is_active) && "pointer-events-none opacity-50")}>
          <SolarIcon name="archive" />{pending === "import-excel" ? "Cargando…" : "Subir Excel"}
          <input type="file" className="sr-only" accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            disabled={!!pending || !selected.is_active}
            onChange={(event) => { const file = event.target.files?.[0]; event.target.value = ""; if (file) void run("import-excel", file); }} />
        </label>
      </div>
    </Card>}
    {connector && !excel && <ErpScope base={base} currency={selected.base_currency} refresh={scopeRefresh}
      onSaved={(requiresSync) => { if (requiresSync) onSave({ ...connector, sync_status: null }); }} />}
  </>;
}

export function AdminConsole() {
  const path = usePathname();
  const managing = path.endsWith("/tenants");
  const logout = useLogout();
  const [data, setData] = useState<{ tenants: Tenant[]; connectors: Connector[]; pricing: AdminPricing } | null>(null);
  const [selected, setSelected] = useState("");
  const [error, setError] = useState("");
  const [webhookPending, setWebhookPending] = useState(false);
  const [webhookTest, setWebhookTest] = useState<{ error: boolean; message: string }>();
  const [demoError, setDemoError] = useState("");
  const [demoRetry, setDemoRetry] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    Promise.all([
      api<Tenant[]>("/superadmin/tenants", { signal: controller.signal }),
      api<Connector[]>("/superadmin/connectors", { signal: controller.signal }),
      api<AdminPricing>("/superadmin/pricing", { signal: controller.signal }),
    ]).then(([tenants, connectors, pricing]) => {
      setData({ tenants, connectors, pricing });
      setSelected(tenants.find((item) => !item.is_demo)?.id ?? tenants[0]?.id ?? "");
    })
      .catch((issue: Error) => { if (!controller.signal.aborted) setError(issue.message); });
    return () => controller.abort();
  }, []);
  const needsDemo = !!data && !data.tenants.some((item) => item.is_demo);
  useEffect(() => {
    if (!managing || !needsDemo) return;
    const controller = new AbortController();
    api<Tenant>("/superadmin/demo", { method: "POST", signal: controller.signal }).then((demo) => {
      setData((current) => current && { ...current, tenants: [...current.tenants.filter((item) => item.id !== demo.id), demo] });
      setSelected((current) => current || demo.id);
    }).catch((issue: Error) => {
      if (!controller.signal.aborted) setDemoError(issue.message);
    });
    return () => controller.abort();
  }, [demoRetry, managing, needsDemo]);
  const connectorTenants = data?.tenants.filter((item) => !item.is_demo) ?? [];
  const tenant = managing ? data?.tenants.find((item) => item.id === selected)
    : connectorTenants.find((item) => item.id === selected) ?? connectorTenants[0];
  const connector = data?.connectors.find((item) => item.tenant_id === tenant?.id);
  function saveTenant(value: Tenant) {
    setData((current) => current && ({ ...current, tenants: [...current.tenants.filter((item) => item.id !== value.id), value]
      .sort((first, second) => first.company_name.localeCompare(second.company_name)) }));
    setSelected(value.id);
  }
  function saveConnector(value: Connector) {
    setData((current) => current && ({ ...current, connectors: [...current.connectors.filter((item) => item.id !== value.id), value] }));
  }
  function saveDemo(value: DemoCompanyData) {
    setData((current) => current && { ...current, tenants: current.tenants.map((item) => item.id === value.id ?
      { ...item, plan_tier: value.plan_tier, is_active: value.is_active, has_dual_sales_channels: value.has_dual_sales_channels } : item) });
  }
  async function testWebhook() {
    setWebhookPending(true);
    setWebhookTest(undefined);
    try {
      const result = await api<{ message: string }>("/superadmin/n8n/test-webhook", { method: "POST" });
      setWebhookTest({ error: false, message: result.message });
    } catch (issue) { setWebhookTest({ error: true, message: (issue as Error).message }); }
    finally { setWebhookPending(false); }
  }
  return <>
    <div className="bg-navy text-white"><div className="mx-auto flex min-h-10 max-w-[1440px] items-center justify-between gap-4 px-4 sm:px-6">
      <span className="flex items-center gap-2 text-xs font-semibold"><SolarIcon name="shield-check" size={16} className="text-sky-300" /> Vista Interna de Ingeniería · KÓRTEX</span>
      <button className="flex items-center gap-2 text-xs font-medium" type="button" onClick={() => logout().catch((issue: Error) => setError(issue.message))}><SolarIcon name="logout-2" size={14} /> Salir</button>
    </div></div>
    <header className="sticky top-0 z-20 border-b border-line bg-white">
      <div className="mx-auto flex max-w-[1440px] flex-wrap items-center justify-between gap-3 px-4 py-4 sm:px-6">
        <h1>Panel de Soporte y Provisioning</h1>
        {!managing && !!connectorTenants.length && <label className="flex items-center gap-2 text-xs font-semibold">Empresa
          <select className="pill max-w-[300px]" value={tenant?.id ?? ""} onChange={(event) => setSelected(event.target.value)}>
            {connectorTenants.map((item) => <option key={item.id} value={item.id}>{item.company_name}</option>)}
          </select>
        </label>}
      </div>
    </header>
    <main className="workspace grid gap-5">
      <nav aria-label="Consola interna" className="flex gap-2">
        {[["Empresas", "/superadmin/tenants", managing], ["Conectores ERP", "/superadmin/conectores", !managing]].map(([label, href, active]) =>
          <Link key={String(href)} href={String(href)} aria-current={active ? "page" : undefined}
            className={cn("rounded-lg px-3 py-2 text-[13px] font-semibold", active ? "bg-brand-soft text-primary" : "text-muted hover:bg-white")}>{label}</Link>)}
      </nav>
      <div className="flex flex-wrap items-center justify-end gap-2">
        {webhookTest && <p role={webhookTest.error ? "alert" : "status"}
          className={webhookTest.error ? "notice-error" : "notice-ok"}>{webhookTest.message}</p>}
        <Button variant="outline" disabled={webhookPending} onClick={() => void testWebhook()}>
          <SolarIcon name="test-tube" />{webhookPending ? "Probando…" : "Probar Webhook n8n"}
        </Button>
      </div>
      {error && <p role="alert" className="notice-error">{error}</p>}
      {managing && needsDemo && demoError && <div className="flex flex-wrap items-center gap-2">
        <p className="notice-error" role="alert">No se pudo preparar la empresa demo. {demoError}</p>
        <Button variant="outline" onClick={() => { setDemoError(""); setDemoRetry((count) => count + 1); }}>Reintentar</Button>
      </div>}
      {!data && !error && <DashboardSkeleton module="superadmin" embedded />}
      {data && (managing ? <TenantManager tenants={data.tenants} selected={tenant} pricing={data.pricing} onChange={setSelected} onSave={saveTenant} onSaveDemo={saveDemo} />
        : tenant ? <ConnectionPanel key={tenant.id} selected={tenant} connector={connector} pricing={data.pricing} onSave={saveConnector} />
          : <p className="empty">Crea una empresa para configurar su conector ERP.</p>)}
    </main>
  </>;
}
