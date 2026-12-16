"use client";

import { useEffect, useState, type FormEvent } from "react";
import { SolarIcon } from "@/components/ui/solar-icon";
import { useSession } from "@/components/layout/session";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { api, labels, type Module, type Role } from "@/lib/api";
import { cn } from "@/lib/utils";

type Member = {
  id: string; email: string; full_name: string; role: Role; erp_salesperson_name: string | null;
  allowed_modules: Module[]; allowed_warehouses: string[]; can_view_margins: boolean;
  company_warehouses: Record<string, string[]> | null;
};

export default function Team() {
  const profile = useSession();
  const [users, setUsers] = useState<Member[] | null>(null);
  const [selected, setSelected] = useState<Member | null>(null);
  const pulso = profile.tenant?.plan_tier === "pulso";
  const creatingAdmin = pulso && !selected;
  const [role, setRole] = useState<"area_manager" | "sales_rep">("area_manager");
  const [pending, setPending] = useState(false);
  const [notice, setNotice] = useState<{ text: string; error: boolean } | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    api<Member[]>("/team", { signal: controller.signal }).then(setUsers).catch((error: Error) => {
      if (!controller.signal.aborted) setLoadError(error.message);
    });
    return () => controller.abort();
  }, [attempt]);
  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    setPending(true);
    setNotice(null);
    const body = {
      full_name: form.get("full_name"), role: creatingAdmin ? "owner_admin" : role, erp_salesperson_name: form.get("erp_salesperson_name") || null,
      allowed_modules: form.getAll("module"), allowed_warehouses: form.getAll("warehouse"),
      can_view_margins: role === "area_manager" && form.has("can_view_margins"),
      company_warehouses: !creatingAdmin && profile.companies.length ? Object.fromEntries(profile.companies
        .filter(({ id }) => form.has(`company-${id}`))
        .map(({ id }) => [id, form.getAll(`warehouses-${id}`)])) : null,
      ...(selected ? {} : { email: form.get("email"), password: form.get("password") }),
    };
    try {
      const member = await api<Member>(selected ? `/team/${selected.id}` : "/team", {
        method: selected ? "PATCH" : "POST", body: JSON.stringify(body),
      });
      setUsers((current) => [...(current ?? []).filter((user) => user.id !== member.id), member]
        .sort((first, second) => first.email.localeCompare(second.email)));
      if (creatingAdmin) {
        formElement.reset();
        setNotice({ text: "Administrador creado.", error: false });
      } else {
        setSelected(member);
        setNotice({ text: "Permisos guardados.", error: false });
      }
    } catch (error) { setNotice({ text: error instanceof Error ? error.message : "No se pudieron guardar los permisos.", error: true }); }
    finally { setPending(false); }
  }
  const availableModules = profile.modules.filter((module) => !["equipo", "suscripcion", "configuracion"].includes(module) &&
    (role === "area_manager" || ["ventas", "clientes", "finanzas"].includes(module)));
  return <main className="workspace grid gap-5 xl:grid-cols-[5fr_7fr]">
    <Card className="grid content-start gap-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2>Usuarios de la empresa</h2><Button variant="outline" disabled={pending} onClick={() => { setSelected(null); setRole("area_manager"); setNotice(null); }}><SolarIcon name="add-circle" /> Nuevo usuario</Button>
      </div>
      {!users && (loadError ? <div className="empty grid justify-items-center gap-3" role="alert"><span>{loadError}</span>
        <Button variant="outline" onClick={() => { setLoadError(null); setAttempt((value) => value + 1); }}>Reintentar</Button></div>
        : <p className="empty" aria-busy="true">Cargando usuarios…</p>)}
      <ul className="grid gap-2">{(users ?? []).map((member) => <li key={member.id}>
        <button type="button" title={member.role === "owner_admin" ? "Administrador" : undefined}
          disabled={member.role === "owner_admin" || pending} className={cn("flex w-full items-center gap-3 rounded-xl border border-line p-3 text-left enabled:hover:bg-canvas", selected?.id === member.id && "bg-brand-soft")}
          onClick={() => {
            if (member.role === "area_manager" || member.role === "sales_rep") {
              setSelected(member); setRole(member.role); setNotice(null);
            }
          }}>
          <span className="icon-tile"><SolarIcon name="users-group-rounded" /></span><span className="min-w-0"><strong className="block truncate">{member.full_name}</strong>
            <small className="block truncate text-muted">{member.email}</small>
            <small>{member.role === "owner_admin" ? "Administrador" : member.role === "sales_rep" ? "Ejecutivo comercial" : "Gerente de área"}</small></span>
        </button>
      </li>)}</ul>
    </Card>
    <Card className="grid content-start gap-4">
      <h2>{selected ? "Editar usuario" : "Crear usuario"}</h2>
      <form key={selected?.id ?? "new"} onSubmit={save} className="grid gap-4">
        <label className="field-label">Nombre<input className="field" name="full_name" defaultValue={selected?.full_name} required maxLength={240} /></label>
        {!selected && <div className="grid gap-4 sm:grid-cols-2">
          <label className="field-label">Correo<input className="field" name="email" type="email" required /></label>
          <label className="field-label">Contraseña inicial<input className="field" name="password" type="password" autoComplete="new-password" minLength={8} required /></label>
        </div>}
        {creatingAdmin ? <div className="grid gap-3 rounded-xl border border-line p-4 text-sm">
          <p>En Pulso, cada usuario nuevo es administrador. Puede gestionar el equipo, cambiar la configuración y consultar los costos y márgenes de toda la empresa.</p>
          <label className="flex items-center gap-2"><input type="checkbox" required /> Confirmo que esta persona tendrá acceso completo.</label>
        </div> : <>
        {pulso && <p className="text-sm text-muted">Esta cuenta conserva su rol anterior. Puedes ajustar sus permisos.</p>}
        <label className="field-label">Rol<select className="field" disabled={pulso} value={role} onChange={(event) => setRole(event.target.value as typeof role)}>
          <option value="area_manager">Gerente de área</option><option value="sales_rep">Ejecutivo comercial</option>
        </select></label>
        {role === "sales_rep" && <label className="field-label">Nombre exacto del vendedor en el ERP
          <input className="field" name="erp_salesperson_name" required defaultValue={selected?.erp_salesperson_name ?? ""} maxLength={240} /></label>}
        <fieldset className="flex flex-wrap gap-x-4 gap-y-2 rounded-xl border border-line p-3">
          <legend className="px-2 font-semibold">Módulos permitidos</legend>
          {availableModules.includes("agente") && <p className="w-full text-xs text-muted">
            El agente comparte el cupo mensual de la empresa. Cada persona puede hacer hasta 100 consultas al día.
          </p>}
          {availableModules.map((module) => <label key={module} className="flex items-center gap-2">
            <input type="checkbox" name="module" value={module} defaultChecked={selected?.allowed_modules.includes(module)} />{labels[module]}
          </label>)}
        </fieldset>
        {profile.companies.length ? <fieldset className="grid gap-3 rounded-xl border border-line p-3">
          <legend className="px-2 font-semibold">Razones sociales y almacenes permitidos</legend>
          {profile.companies.map((company) => {
            const legacy = profile.companies.length === 1 && selected?.company_warehouses == null && !!selected?.allowed_warehouses.length;
            const permitted = selected?.company_warehouses?.[company.id] ?? (legacy ? selected?.allowed_warehouses : []);
            return <div key={company.id} className="rounded-lg border border-line p-3">
              <label className="flex items-center gap-2 font-semibold">
                <input type="checkbox" name={`company-${company.id}`} defaultChecked={legacy || !!selected?.company_warehouses?.[company.id]} />
                {company.name}
              </label>
              <div className="mt-2 flex flex-wrap gap-x-4 gap-y-2 pl-5 text-sm">
                {company.warehouses.map((warehouse) => <label key={warehouse} className="flex items-center gap-2">
                  <input type="checkbox" name={`warehouses-${company.id}`} value={warehouse} defaultChecked={permitted?.includes(warehouse)} />{warehouse}
                </label>)}
                {!company.warehouses.length && <span className="text-muted">Todavía no hay almacenes sincronizados.</span>}
              </div>
            </div>;
          })}
        </fieldset> : <fieldset className="flex flex-wrap gap-x-4 gap-y-2 rounded-xl border border-line p-3">
          <legend className="px-2 font-semibold">Almacenes permitidos</legend>
          {Array.from(new Set([...profile.warehouses, ...selected?.allowed_warehouses ?? []])).map((warehouse) =>
            <label key={warehouse} className="flex items-center gap-2"><input type="checkbox" name="warehouse" value={warehouse}
              defaultChecked={selected?.allowed_warehouses.includes(warehouse)} />{warehouse}</label>)}
          {!profile.warehouses.length && !selected?.allowed_warehouses.length && <span className="text-muted">Todavía no hay almacenes disponibles.</span>}
        </fieldset>}
        {role === "area_manager" && <label className="flex items-center gap-2"><input type="checkbox" name="can_view_margins" defaultChecked={selected?.can_view_margins} /> Permitir ver costos y márgenes</label>}
        </>}
        {notice && <p role={notice.error ? "alert" : "status"} className={notice.error ? "notice-error" : "notice-ok"}>{notice.text}</p>}
        <Button type="submit" className="justify-self-end" disabled={pending}>{pending ? "Guardando…" : creatingAdmin ? "Crear administrador" : "Guardar usuario"}</Button>
      </form>
    </Card>
  </main>;
}
