"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { BusinessChart } from "@/components/charts/business-chart";
import { useSession } from "@/components/layout/session";
import { Card } from "@/components/ui/card";
import { DashboardSkeleton } from "@/components/ui/dashboard-skeleton";
import { SolarIcon } from "@/components/ui/solar-icon";
import { api } from "@/lib/api";
import { localDate, money } from "@/lib/utils";

type Amount = number | string;
type CashPlan = { has_snapshot: false; currency: string } | {
  has_snapshot: true;
  currency: string;
  opening_balance: Amount | null;
  overdue_receivables: Amount;
  payables_available: boolean;
  weeks: { start: string; end: string; receipts: Amount; payments: Amount | null; balance: Amount | null }[];
};

export default function CashPlannerPage() {
  const { role, tenant, companies, sync } = useSession();
  const [requestedCompany, setRequestedCompany] = useState<number>();
  const [days, setDays] = useState("30");
  const [delay, setDelay] = useState("0");
  const company = companies.find(({ id }) => id === requestedCompany) ?? companies[0];
  const ready = role === "owner_admin" && tenant?.plan_tier === "estratega";
  const query = new URLSearchParams({ days, delay, ...(company ? { company_id: String(company.id) } : {}) }).toString();
  const lastSync = sync?.last_sync_at;
  const [result, setResult] = useState<{ key: string; data?: CashPlan; error?: string }>();

  useEffect(() => {
    if (!ready) return;
    const controller = new AbortController();
    api<CashPlan>(`/analytics/finanzas/planificador?${query}`, { signal: controller.signal }).then((data) => {
      if (!controller.signal.aborted) setResult({ key: query, data });
    }).catch((issue: Error) => {
      if (!controller.signal.aborted) setResult({ key: query, error: issue.message });
    });
    return () => controller.abort();
  }, [ready, query, lastSync]);

  if (!ready) return <main className="workspace">
    <Card className="grid max-w-xl gap-3 p-6">
      <span className="icon-tile"><SolarIcon name="lock-keyhole" /></span>
      <h2>{role === "owner_admin" ? "Disponible en el Plan Estratega" : "Disponible para Dirección"}</h2>
      <p className="text-sm text-muted">Proyecta tus cobros y pagos a 30, 60 y 90 días por razón social.</p>
      <Link className="pill w-fit text-primary" href={role === "owner_admin" ? "/suscripcion" : "/finanzas"}>
        {role === "owner_admin" ? "Ver planes" : "Volver a Finanzas"}
      </Link>
    </Card>
  </main>;

  const current = result?.key === query ? result : undefined;
  const data = current?.data;
  return <main className="workspace grid gap-5">
    <section className="grid gap-5 rounded-2xl bg-navy p-5 text-white sm:p-6" aria-label="Escenario de caja">
      <div className="flex items-start gap-3">
        <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-white/10 text-[#5eead4]"><SolarIcon name="wallet-money" /></span>
        <div><h2 className="text-xl">Proyección de caja por semana</h2>
          <p className="mt-1 text-sm text-slate-300">Parte del saldo de bancos y caja. Suma las facturas por cobrar al vencimiento y descuenta las facturas pendientes de proveedores con vencimiento en el ERP.</p></div>
      </div>
      <div className="grid gap-3 text-ink sm:grid-cols-3">
        <label className="field-label text-slate-200">Razón social
          {companies.length ? <select className="field bg-white text-ink" value={company?.id ?? ""} onChange={(event) => setRequestedCompany(Number(event.target.value))}>
            {companies.map(({ id, name }) => <option key={id} value={id}>{name}</option>)}
          </select> : <span className="field block bg-white text-ink">{tenant?.company_name}</span>}
        </label>
        <label className="field-label text-slate-200">Horizonte
          <select className="field bg-white text-ink" value={days} onChange={(event) => setDays(event.target.value)}>
            {["30", "60", "90"].map((value) => <option key={value} value={value}>{value} días</option>)}
          </select>
        </label>
        <label className="field-label text-slate-200">Escenario de cobro
          <select className="field bg-white text-ink" value={delay} onChange={(event) => setDelay(event.target.value)}>
            <option value="0">Al vencimiento</option><option value="7">Atraso de 7 días</option><option value="14">Atraso de 14 días</option>
          </select>
        </label>
      </div>
    </section>
    {!current && <DashboardSkeleton module="finanzas" embedded />}
    {current?.error && <p role="alert" className="notice-error">{current.error}</p>}
    {data?.has_snapshot === false && <p className="empty">Sin datos del ERP para esta razón social. Publica una sincronización para generar la proyección.</p>}
    {data?.has_snapshot && <CashResults data={data} />}
  </main>;
}

function CashResults({ data }: { data: Extract<CashPlan, { has_snapshot: true }> }) {
  const { currency, weeks, payables_available: payables } = data;
  const closing = weeks.at(-1)?.balance;
  const firstDeficit = weeks.find(({ balance }) => balance != null && Number(balance) < 0);
  const chartRows = weeks.map((week) => ({ ...week, period: localDate(week.start) }));
  return <>
    <div className="grid gap-3 sm:grid-cols-3">
      {[
        ["Saldo inicial contabilizado", data.opening_balance], ["Saldo al cierre del escenario", closing],
        ["Cartera ya vencida fuera del escenario", data.overdue_receivables],
      ].map(([label, amount]) => <Card key={label} className="grid gap-2">
        <p className="text-sm text-muted">{label}</p><strong className="text-2xl tabular-nums text-navy">{money(amount, currency)}</strong>
      </Card>)}
    </div>
    {firstDeficit && <p className="notice-error" role="status">El escenario proyecta un saldo negativo al cierre de la semana del {localDate(firstDeficit.start)}.</p>}
    {closing == null && <p role="status" className="empty">El saldo proyectado requiere una posición de caja y vencimientos de proveedores completos.</p>}
    {weeks.some(week => week.balance != null) && <Card className="grid gap-4">
      <h2>Evolución del saldo proyectado</h2>
      <BusinessChart kind="line" zeroLine rows={chartRows} label="period" currency={currency}
        series={[{ key: "balance", name: "Saldo al cierre de la semana" }]} />
    </Card>}
    <Card className="grid gap-4">
      <div><h2>Cobros y pagos esperados</h2><p className="mt-1 text-xs text-muted">Los pagos a proveedores ya vencidos se incluyen en la primera semana.</p></div>
      <BusinessChart kind="bar" rows={chartRows} label="period" currency={currency} series={[
        { key: "receipts", name: "Entradas previstas" }, ...(payables ? [{ key: "payments", name: "Pagos a proveedores" }] : []),
      ]} />
      <div className="overflow-x-auto">
        <table className="w-full min-w-128 text-sm">
          <thead className="border-b border-line text-muted"><tr>
            <th scope="col" className="px-2 py-2 text-left font-medium">Semana</th>
            <th scope="col" className="px-2 py-2 text-right font-medium">Cobros</th>
            <th scope="col" className="px-2 py-2 text-right font-medium">Pagos</th>
            <th scope="col" className="px-2 py-2 text-right font-medium">Saldo de cierre</th>
          </tr></thead>
          <tbody>{weeks.map(({ start, end, receipts, payments, balance }) => <tr className="border-b border-line last:border-0" key={start}>
            <th scope="row" className="px-2 py-2.5 text-left font-medium">{localDate(start)} – {localDate(end)}</th>
            <td className="px-2 py-2.5 text-right tabular-nums">{money(receipts, currency)}</td>
            <td className="px-2 py-2.5 text-right tabular-nums">{money(payments, currency)}</td>
            <td className={`px-2 py-2.5 text-right font-semibold tabular-nums ${balance != null && Number(balance) < 0 ? "text-crimson" : ""}`}>{money(balance, currency)}</td>
          </tr>)}</tbody>
        </table>
      </div>
    </Card>
  </>;
}
