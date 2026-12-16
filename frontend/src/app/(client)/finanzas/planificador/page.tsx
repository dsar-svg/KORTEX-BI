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
  source?: "operations";
  missing_rate?: boolean;
  bcv_rate?: Amount | null;
  overdue_financed?: Amount;
  currency: string;
  opening_balance: Amount | null;
  overdue_receivables: Amount;
  payables_available: boolean;
  weeks: { start: string; end: string; receipts: Amount; payments: Amount | null; balance: Amount | null }[];
};

export default function CashPlannerPage() {
  const { role, tenant, companies, sync, can_view_margins } = useSession();
  const [source, setSource] = useState("auto");
  const [requestedCompany, setRequestedCompany] = useState<number>();
  const [days, setDays] = useState("30");
  const [delay, setDelay] = useState("0");
  const company = companies.find(({ id }) => id === requestedCompany) ?? companies[0];
  const ready = role === "owner_admin" && tenant?.plan_tier !== "pulso";
  const scenarios = tenant?.plan_tier === "estratega";
  const query = new URLSearchParams({ days, delay, source, ...(company && source !== "operations" ? { company_id: String(company.id) } : {}) }).toString();
  const lastSync = sync?.last_sync_at;
  const [result, setResult] = useState<{ key: string; data?: CashPlan; error?: string }>();

  useEffect(() => {
    if (!ready) return;
    const controller = new AbortController();
    api<CashPlan>(`/analytics/finanzas/planificador?${query}`, { signal: controller.signal }).then((data) => {
      if (!controller.signal.aborted) {
        setResult({ key: query, data });
      }
    }).catch((issue: Error) => {
      if (!controller.signal.aborted) setResult({ key: query, error: issue.message });
    });
    return () => controller.abort();
  }, [ready, query, lastSync]);

  if (!ready) return <main className="workspace">
    <Card className="grid max-w-xl gap-3 p-6">
      <span className="icon-tile"><SolarIcon name="lock-keyhole" /></span>
      <h2>{role === "owner_admin" ? "Disponible desde el Plan Brújula" : "Disponible para Dirección"}</h2>
      <p className="text-sm text-muted">Proyecta tus cobros y pagos semana a semana por razón social. Estratega agrega horizontes de 60 y 90 días y escenarios de atraso.</p>
      <Link className="pill w-fit text-primary" href={role === "owner_admin" ? "/suscripcion" : "/finanzas"}>
        {role === "owner_admin" ? "Ver planes" : "Volver a Finanzas"}
      </Link>
    </Card>
  </main>;

  const current = result?.key === query ? result : undefined;
  const data = current?.data;
  const operations = data?.has_snapshot && data.source === "operations";
  return <main className="workspace grid gap-5">
    <section className="grid gap-5 rounded-2xl bg-navy p-5 text-white sm:p-6" aria-label="Escenario de caja">
      <div className="flex items-start gap-3">
        <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-white/10 text-[#5eead4]"><SolarIcon name="wallet-money" /></span>
        <div><h2 className="text-xl">Proyección de caja por semana</h2>
          <p className="mt-1 text-sm text-slate-300">{operations
            ? "Operación · Saldo de caja y bancos en USD, más cobros y cuotas netas de la comisión prevista, menos pagos a proveedores."
            : "Proyecta el saldo de caja y bancos con los cobros y pagos previstos por semana."}</p></div>
      </div>
      <div className={`grid gap-3 text-ink ${scenarios ? "sm:grid-cols-3" : "sm:grid-cols-[2fr_1fr]"}`}>
        <label className="field-label text-slate-200">Fuente
          <select aria-label="Fuente" className="field bg-white text-ink" value={source === "auto" && !data ? "auto" : operations || source === "operations" ? "operations" : String(company?.id ?? "erp")}
            onChange={(event) => {
              const value = event.target.value;
              setSource(value === "operations" ? "operations" : "erp");
              if (value !== "operations" && value !== "erp") setRequestedCompany(Number(value));
            }}>
            {source === "auto" && !data && <option value="auto" disabled>Detectando fuente…</option>}
            {can_view_margins && tenant?.product_type !== "connected" && <option value="operations">Operación</option>}
            {companies.length ? companies.map(({ id, name }) => <option key={id} value={id}>ERP · {name}</option>)
              : <option value="erp">ERP conectado</option>}
          </select>
        </label>
        <label className="field-label text-slate-200">Horizonte
          {scenarios ? <select className="field bg-white text-ink" value={days} onChange={(event) => setDays(event.target.value)}>
            {["30", "60", "90"].map((value) => <option key={value} value={value}>{value} días</option>)}
          </select> : <span className="field block bg-white text-ink">30 días</span>}
        </label>
        {scenarios && <label className="field-label text-slate-200">Escenario de cobro
          <select className="field bg-white text-ink" value={delay} onChange={(event) => setDelay(event.target.value)}>
            <option value="0">Al vencimiento</option><option value="7">Atraso de 7 días</option><option value="14">Atraso de 14 días</option>
          </select>
        </label>}
      </div>
      {!scenarios && <p className="text-xs text-slate-300">Los horizontes de 60 y 90 días y los escenarios de atraso están en el <Link href="/suscripcion" className="font-semibold text-[#5eead4] hover:underline">Plan Estratega</Link>.</p>}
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
  const nextReceipt = weeks.find(({ receipts }) => Number(receipts) > 0);
  const chartRows = weeks.map((week) => ({ ...week, period: localDate(week.start) }));
  return <>
    <div className="grid gap-4 md:grid-cols-2" aria-live="polite">
      <Card className="grid content-start gap-2">
        <h2 className="flex items-center gap-2 text-sm font-semibold text-muted"><SolarIcon name="calendar" size={18} /> Próximos cobros esperados</h2>
        <strong className="text-3xl tabular-nums text-navy">{nextReceipt ? money(nextReceipt.receipts, currency) : "Sin cobros por vencer"}</strong>
        <p className="text-sm text-muted">{nextReceipt ? `Cobros previstos entre el ${localDate(nextReceipt.start)} y el ${localDate(nextReceipt.end)}` : "Sin cobros previstos en este horizonte."}</p>
      </Card>
      <Card className={`grid content-start gap-2 ${firstDeficit ? "bg-crimson-soft" : closing != null ? "bg-teal-soft" : ""}`}>
        <h2 className="flex items-center gap-2 text-sm font-semibold text-muted">
          <SolarIcon name={firstDeficit ? "danger-triangle" : "check-circle"} size={18} /> ¿Alcanza la caja?</h2>
        <strong className={`text-3xl tabular-nums ${firstDeficit ? "text-crimson" : "text-navy"}`}>
          {firstDeficit ? `Faltan ${money(-Number(firstDeficit.balance), currency)}` : closing != null ? "Sí, en todo el horizonte" : "Sin datos suficientes"}</strong>
        <p className="text-sm text-muted">{firstDeficit ? `Saldo negativo al cierre de la semana del ${localDate(firstDeficit.start)}.`
          : closing != null ? `Saldo proyectado al cierre: ${money(closing, currency)}.`
           : data.source === "operations" ? (data.missing_rate ? "Falta la tasa BCV vigente para convertir el saldo en Bs." : "Crea una cuenta activa en Caja y bancos para proyectar el saldo.")
          : "Se necesita el saldo de bancos y caja y los vencimientos de proveedores del ERP."}</p>
      </Card>
    </div>
    <dl className="flex flex-wrap gap-x-6 gap-y-1 text-sm">
      <div className="flex gap-1.5"><dt className="text-muted">Saldo inicial contabilizado:</dt><dd className="font-semibold tabular-nums">{data.opening_balance == null ? "Sin calcular" : money(data.opening_balance, currency)}</dd></div>
      <div className="flex gap-1.5"><dt className="text-muted">Cartera vencida fuera del escenario:</dt><dd className="font-semibold tabular-nums">{money(data.overdue_receivables, currency)}</dd></div>
      {data.source === "operations" && <>
        <div>Cuotas vencidas en bruto fuera del escenario · {money(data.overdue_financed, currency)}</div>
        {data.bcv_rate != null && <div>BCV · {Number(data.bcv_rate).toLocaleString("es-VE")} Bs/USD</div>}
      </>}
    </dl>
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
