"use client";

import { useEffect, useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { api } from "@/lib/api";
import { money, number } from "@/lib/utils";

type Contact = { id: number; name: string };
type Scope = {
  companies: (Contact & { currency: string; default: boolean })[];
  selected_ids: number[];
  employees: Contact[];
  exclude_intercompany: boolean;
  limit: number;
};

export function ErpScope({ base, currency, refresh, onSaved }: {
  base: string; currency: string; refresh: number; onSaved: (requiresSync: boolean) => void;
}) {
  const [scope, setScope] = useState<Scope>();
  const [companies, setCompanies] = useState<number[]>([]);
  const [employees, setEmployees] = useState<Contact[]>([]);
  const [excludeGroup, setExcludeGroup] = useState(false);
  const [contacts, setContacts] = useState<Contact[]>([]);
  const [preview, setPreview] = useState<{ invoices: number; sales: number; currency: string }>();
  const [notice, setNotice] = useState<{ error: boolean; text: string }>();
  const [pending, setPending] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    api<Scope>(`${base}/scope`, { signal: controller.signal }).then((result) => {
      setScope(result);
      setCompanies(result.selected_ids.length ? result.selected_ids :
        result.companies.filter((company) => company.default && company.currency === currency).map(({ id }) => id));
      setEmployees(result.employees);
      setExcludeGroup(result.exclude_intercompany);
      setPreview(undefined);
      setNotice(undefined);
    }).catch((issue: Error) => {
      if (!controller.signal.aborted) setNotice({ error: true, text: issue.message });
    });
    return () => controller.abort();
  }, [base, currency, refresh]);

  async function search(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const query = String(new FormData(event.currentTarget).get("query") ?? "").trim();
    if (query.length < 2) return;
    setPending("search");
    setNotice(undefined);
    try { setContacts(await api<Contact[]>(`${base}/partners?q=${encodeURIComponent(query)}`)); }
    catch (issue) { setNotice({ error: true, text: (issue as Error).message }); }
    finally { setPending(""); }
  }

  async function apply(action: "preview" | "save") {
    setPending(action);
    setNotice(undefined);
    try {
      const body = JSON.stringify({
        company_ids: companies, exclude_intercompany: excludeGroup, employee_partner_ids: employees.map(({ id }) => id),
      });
      if (action === "preview") {
        setPreview(await api(`${base}/scope/preview`, { method: "POST", body }));
      } else {
        const result = await api<{ requires_sync: boolean }>(`${base}/scope`, { method: "PUT", body });
        onSaved(result.requires_sync);
        setNotice({ error: false, text: result.requires_sync
          ? "Configuración guardada. Sincroniza el ERP para publicar datos del alcance seleccionado."
          : "Configuración guardada. Las exclusiones se aplican a los reportes comerciales." });
      }
    } catch (issue) { setNotice({ error: true, text: (issue as Error).message }); }
    finally { setPending(""); }
  }

  return <Card className="grid gap-4">
    <div><h2>Alcance de la sincronización</h2><p className="mt-1 text-xs text-muted">
      {scope ? `${companies.length} de ${scope.limit} razones sociales del plan seleccionadas.` : "Obteniendo las razones sociales de Odoo…"}
    </p></div>
    {scope && <>
      <fieldset className="grid gap-2">
        <legend className="mb-2 text-sm font-semibold">Razones sociales</legend>
        <div className="grid gap-2 sm:grid-cols-2">
          {scope.companies.map((company) => <label key={company.id} className="flex items-start gap-3 rounded-xl border border-line p-3">
            <input type="checkbox" className="mt-1" checked={companies.includes(company.id)}
              disabled={!!pending || company.currency !== currency || (!companies.includes(company.id) && companies.length >= scope.limit)}
              onChange={(event) => { setPreview(undefined); setCompanies(event.target.checked
                ? [...companies, company.id] : companies.filter((id) => id !== company.id)); }} />
            <span className="text-sm"><strong className="block">{company.name}</strong>
              <small className="text-muted">{company.currency}{company.currency !== currency ? ` · Moneda base requerida: ${currency}` : ""}</small></span>
          </label>)}
        </div>
      </fieldset>
      <section className="grid gap-3 rounded-xl border border-line p-4">
        <h3 className="text-sm font-semibold">Ventas a excluir</h3>
        <p className="text-xs text-muted">Se excluyen las facturas cuyo cliente o vendedor sea un contacto seleccionado, y las ventas a empresas del grupo (incluidos contactos con el mismo RIF). Afectan ventas, márgenes y compras de clientes. Los saldos contables y las existencias siguen reflejando las operaciones de Odoo.</p>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={excludeGroup} disabled={!!pending}
          onChange={(event) => { setExcludeGroup(event.target.checked); setPreview(undefined); }} /> Entre empresas del grupo</label>
        <form onSubmit={search} className="flex flex-wrap items-end gap-2">
          <label className="field-label min-w-48 flex-1">Contactos de empleados en Odoo
            <input className="field" name="query" minLength={2} maxLength={100} placeholder="Nombre o identificación fiscal" required />
          </label>
          <Button type="submit" variant="outline" disabled={!!pending}>Buscar</Button>
        </form>
        {contacts.length > 0 && <ul className="grid gap-1">
          {contacts.map((item) => <li key={item.id} className="flex items-center justify-between gap-2 text-sm">
            <span>{item.name} <small className="text-muted">#{item.id}</small></span>
            <Button variant="ghost" disabled={!!pending || employees.some(({ id }) => id === item.id)} onClick={() => {
              setEmployees([...employees, item]); setPreview(undefined);
            }}>Excluir</Button>
          </li>)}
        </ul>}
        {employees.length > 0 && <div className="flex flex-wrap gap-2">{employees.map((item) =>
          <button key={item.id} type="button" className="pill" disabled={!!pending} aria-label={`Quitar a ${item.name} de las exclusiones`}
            onClick={() => { setEmployees(employees.filter(({ id }) => id !== item.id)); setPreview(undefined); }}>
            {item.name} ×
          </button>)}</div>}
      </section>
      {preview && <p className="notice-ok" role="status">Impacto histórico en Odoo · {number(preview.invoices)} facturas y {money(preview.sales, preview.currency)} excluidos de ventas.</p>}
      <div className="flex flex-wrap justify-end gap-2">
        <Button variant="outline" disabled={!!pending || !companies.length} onClick={() => void apply("preview")}>
          {pending === "preview" ? "Consultando…" : "Ver impacto"}
        </Button>
        <Button disabled={!!pending || !companies.length} onClick={() => void apply("save")}>
          {pending === "save" ? "Guardando…" : "Guardar alcance"}
        </Button>
      </div>
    </>}
    {notice && <p className={notice.error ? "notice-error" : "notice-ok"} role={notice.error ? "alert" : "status"}>{notice.text}</p>}
  </Card>;
}
