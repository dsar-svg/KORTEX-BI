"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { BusinessChart } from "@/components/charts/business-chart";
import { Metric } from "@/components/kpi-cards/metric";
import { useFilters } from "@/components/layout/client-shell";
import { useSession } from "@/components/layout/session";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { DataTable, ExcelButton } from "@/components/ui/data-table";
import { KortexSpinner } from "@/components/ui/kortex-spinner";
import { ReportAvailability } from "@/components/ui/report-availability";
import { SolarIcon } from "@/components/ui/solar-icon";
import { api, channelLabels, type DataRow, type SalesChannel } from "@/lib/api";
import { cn, localDate, money, number } from "@/lib/utils";

type Customer = {
  customer_name: string; status: "active" | "cooling" | "at_risk"; last_purchase_date: string;
  days_since_last_purchase: number; sales_channel: SalesChannel | null; salesperson_name: string | null;
  invoice_count: number; total_purchased: number; total_margin?: number; margin_pct?: number | null; open_balance: number;
};
type Listing = { currency: string; has_snapshot?: boolean; total: number; customers: Customer[]; metrics: {
  active_customers: number; average_per_customer: number; top10_concentration_pct: number; churn_risk_count: number;
} };
type Detail = { currency: string; customer: Customer; trend: DataRow[]; products: DataRow[] };
const pageSize = 25;
const states = { all: "Todos", active: "Activos", at_risk: "En riesgo +60d", pending: "Con saldo pendiente" } as const;
const statuses = {
  active: ["Activo", "bg-teal-soft text-sidebar"], cooling: ["En observación", "bg-amber-soft text-amber"],
  at_risk: ["En riesgo", "bg-crimson-soft text-crimson"],
};

function Status({ status }: { status: Customer["status"] }) {
  const [label, style] = statuses[status];
  return <span className={cn("inline-flex whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-semibold", style)}>{label}</span>;
}

function LockedCustomers({ owner }: { owner: boolean }) {
  return <main className="workspace">
    <Card className="mx-auto mt-6 grid max-w-2xl justify-items-start gap-4 border-primary/15 bg-linear-to-br from-white to-teal-soft p-7 sm:p-10">
      <span className="icon-tile size-12"><SolarIcon name="lock-keyhole" size={24} /></span>
      <span className="inline-flex w-fit rounded-full bg-white px-3 py-1 text-xs font-semibold text-primary">Disponible desde Plan Brújula</span>
      <h2 className="text-2xl">Inteligencia comercial de clientes</h2>
      <p className="text-sm text-muted">Identifica quién dejó de comprar, cuánto pesa cada cliente en tus ventas y qué productos prefiere.</p>
      {owner && <Link className="inline-flex items-center gap-2 rounded-lg bg-primary px-4 py-2 text-sm font-semibold text-white" href="/suscripcion">
        Ver planes <SolarIcon name="arrow-right" size={15} />
      </Link>}
    </Card>
  </main>;
}

function CustomerSheet({ customer, currency, scope, onClose }: {
  customer: Customer; currency: string; scope: string; onClose: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const { sync } = useSession();
  const [result, setResult] = useState<Detail>();
  const [error, setError] = useState("");
  useEffect(() => { dialog.current?.showModal(); }, []);
  useEffect(() => {
    const controller = new AbortController();
    api<Detail>(`/analytics/clientes/${encodeURIComponent(customer.customer_name)}?${scope}`, { signal: controller.signal })
      .then((data) => { if (!controller.signal.aborted) { setError(""); setResult(data); } })
      .catch((issue: Error) => { if (!controller.signal.aborted) { setResult(undefined); setError(issue.message); } });
    return () => controller.abort();
  }, [customer.customer_name, scope, sync?.last_sync_at, sync?.sales_rules_revision]);
  const record = result?.customer ?? customer;
  return <dialog ref={dialog} onClose={onClose} aria-labelledby="customer-title"
    className="fixed inset-y-0 right-0 left-auto m-0 h-dvh max-h-none w-full max-w-[620px] overflow-y-auto border-l border-line bg-canvas p-0 text-ink shadow-2xl backdrop:bg-ink/40 open:animate-[sheet-in_180ms_ease-out] motion-reduce:animate-none">
    <header className="sticky top-0 z-10 flex items-start justify-between gap-3 border-b border-line bg-white p-5 sm:p-6">
      <div className="min-w-0"><h2 id="customer-title" className="wrap-break-word text-xl">{record.customer_name}</h2>
        <div className="mt-2 flex flex-wrap items-center gap-2"><Status status={record.status} />
          {record.salesperson_name && <span className="text-xs text-muted">{record.salesperson_name}</span>}</div>
      </div>
      <form method="dialog"><Button type="submit" variant="outline" aria-label="Cerrar ficha del cliente" autoFocus><SolarIcon name="close-circle" /></Button></form>
    </header>
    <div className="grid gap-4 p-5 sm:p-6">
      {!error && <div className="grid grid-cols-2 gap-3">
        {[
          ["Compras netas", money(record.total_purchased, currency)],
          ["Saldo por cobrar", money(record.open_balance, currency)],
          ["Facturas en el período", number(record.invoice_count)],
          ["Última compra", localDate(record.last_purchase_date)],
          ...(record.total_margin === undefined ? [] : [["Margen bruto", money(record.total_margin, currency)]]),
        ].map(([label, value]) => <Card key={label} className="min-w-0 p-3.5">
          <p className="text-xs text-muted">{label}</p><p className="mt-1 font-bold tabular-nums text-primary">{value}</p>
        </Card>)}
      </div>}
      {error && <p className="notice-error" role="alert">{error}</p>}
      {!result && !error && <KortexSpinner label="Cargando ficha…" />}
      {result && <>
        <Card className="grid gap-3" data-report-panel="Evolución mensual de compras"><h3 className="font-semibold">Evolución mensual de compras</h3>
          <BusinessChart kind="area" label="period" series={[{ key: "sales", name: "Compras netas" }]} rows={result.trend} currency={result.currency} />
        </Card>
        <Card className="grid gap-3"><h3 className="font-semibold">Top 5 productos por unidades</h3>
          <DataTable rows={result.products} currency={result.currency} columns={[
            { key: "sku", label: "SKU", display: "sku" }, { key: "product", label: "Producto" },
            { key: "units", label: "Unidades", display: "number" }, { key: "sales", label: "Compras", display: "money" },
          ]} />
        </Card>
      </>}
    </div>
  </dialog>;
}

export default function CustomersPage() {
  const session = useSession();
  const filters = useFilters();
  if (session.tenant?.plan_tier === "pulso") return <LockedCustomers owner={session.role === "owner_admin"} />;
  const scope = new URLSearchParams({ start: filters.start, end: filters.end });
  if (filters.warehouse) scope.set("warehouse", filters.warehouse);
  if (filters.company) scope.set(filters.company === "operations" ? "source" : "company_id", filters.company);
  if (filters.channel) scope.set("sales_channel", filters.channel === "wholesale" ? "mayor" : "detal");
  const query = scope.toString();
  return <CustomerReport key={query} scope={query} margins={session.can_view_margins} />;
}

function CustomerReport({ scope, margins }: { scope: string; margins: boolean }) {
  const { sync } = useSession();
  const listTitle = useRef<HTMLHeadingElement>(null);
  const [search, setSearch] = useState("");
  const [state, setState] = useState<keyof typeof states>("all");
  const [sort, setSort] = useState("volume");
  const [page, setPage] = useState(0);
  const [result, setResult] = useState<Listing>();
  const [selected, setSelected] = useState<Customer>();
  const [error, setError] = useState("");
  const [loaded, setLoaded] = useState("");
  const criteria = `${scope}&${new URLSearchParams({ search: search.trim(), status: state, sort })}`;
  const query = `${criteria}&limit=${pageSize}&offset=${page * pageSize}`;
  useEffect(() => {
    const controller = new AbortController();
    const timeout = window.setTimeout(() => {
      api<Listing>(`/analytics/clientes?${query}`, { signal: controller.signal })
        .then((data) => { setResult(data); setError(""); setLoaded(query); })
        .catch((issue: Error) => { if (!controller.signal.aborted) { setError(issue.message); setLoaded(query); } });
    }, 160);
    return () => { clearTimeout(timeout); controller.abort(); };
  }, [query, sync?.last_sync_at, sync?.sales_rules_revision]);
  const metrics = result?.metrics;
  if (loaded === query && !error && result?.has_snapshot === false) {
    return <main className="workspace"><ReportAvailability /></main>;
  }
  return <main className="workspace grid gap-5">
    {metrics && result && <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
      <Metric label="Clientes con compras" value={number(metrics.active_customers)} detail="Compraron en el período. «Activo» en la tabla significa compra en los últimos 30 días." icon="users-group-two-rounded" />
      <Metric label="Ticket medio por cliente" value={money(metrics.average_per_customer, result.currency)} detail="Compras netas por cliente activo" icon="wallet-money" tone="teal" />
      <Metric label="Concentración Top 10" value={`${number(metrics.top10_concentration_pct, 1)}%`} detail="Participación en las ventas netas" icon="chart-square" />
      <Metric label="Clientes en riesgo" value={number(metrics.churn_risk_count)} detail="Recurrentes con más de 60 días sin compra" icon="alarm" tone="red"
        action={{ label: "Ver clientes en riesgo", run: () => {
          setSearch(""); setState("at_risk"); setPage(0);
          listTitle.current?.focus({ preventScroll: true });
          listTitle.current?.scrollIntoView();
        } }} />
    </div>}
    <Card className="grid gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 data-scroll-target ref={listTitle} tabIndex={-1}>Cartera de clientes</h2>
        <ExcelButton path={`/analytics/clientes/export.xlsx?${criteria}`} />
        <label className="pill min-w-0 max-sm:w-full"><SolarIcon name="magnifer" size={17} className="shrink-0 text-primary" />
          <input aria-label="Buscar clientes por nombre" className="min-w-0 bg-transparent outline-none" placeholder="Buscar por nombre" maxLength={160}
            value={search} onChange={(event) => { setSearch(event.target.value); setPage(0); }} />
        </label>
      </div>
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line pb-3">
        <div className="flex flex-wrap gap-2" aria-label="Estado del cliente">{Object.entries(states).map(([key, value]) =>
          <Button key={key} variant={state === key ? "default" : "outline"} aria-pressed={state === key}
            onClick={() => { setState(key as keyof typeof states); setPage(0); }}>{value}</Button>)}</div>
        <label className="pill">Ordenar por <select className="bg-transparent" value={sort}
          onChange={(event) => { setSort(event.target.value); setPage(0); }}>
          <option value="volume">Volumen de compras</option>{margins && <option value="margin">Margen bruto</option>}
        </select></label>
      </div>
      {loaded !== query ? <KortexSpinner label="Buscando clientes…" /> : error ? <p className="notice-error" role="alert">{error}</p> :
        !result?.customers.length ? <p className="empty">Sin clientes para este alcance.</p> : <>
          <div className="overflow-x-auto"><table className="data-table">
            <thead><tr>{["Cliente", "Canal", "Facturas", "Compras netas", ...(margins ? ["Margen"] : []),
              "Saldo pendiente", "Última compra", "Estado"].map((title) => <th key={title} scope="col">{title}</th>)}</tr></thead>
            <tbody>{result.customers.map((item) => <tr key={item.customer_name} className="cursor-pointer hover:bg-brand-soft/70"
              onClick={() => setSelected(item)}>
              <td><button type="button" onClick={() => setSelected(item)} className="text-left font-semibold text-primary hover:underline">
                {item.customer_name}</button>
                {item.salesperson_name && <small className="block whitespace-nowrap text-muted">{item.salesperson_name}</small>}</td>
              <td className="whitespace-nowrap">{item.sales_channel ? channelLabels[item.sales_channel] : "—"}</td>
              <td>{number(item.invoice_count)}</td><td className="whitespace-nowrap">{money(item.total_purchased, result.currency)}</td>
              {margins && <td className="whitespace-nowrap">{money(item.total_margin, result.currency)}
                {item.margin_pct != null && <small className="block text-muted">{number(item.margin_pct, 1)}%</small>}</td>}
              <td className="whitespace-nowrap">{money(item.open_balance, result.currency)}</td>
              <td className="whitespace-nowrap">{localDate(item.last_purchase_date)}
                <small className="block text-muted">Hace {number(item.days_since_last_purchase)} días</small></td><td><Status status={item.status} /></td>
            </tr>)}</tbody>
          </table></div>
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted">
            <span>{number(page * pageSize + 1)}–{number(page * pageSize + result.customers.length)} de {number(result.total)} clientes</span>
            <div className="flex gap-2"><Button variant="outline" disabled={page === 0} onClick={() => setPage(page - 1)}>Anterior</Button>
              <Button variant="outline" disabled={(page + 1) * pageSize >= result.total} onClick={() => setPage(page + 1)}>Siguiente</Button></div>
          </div>
        </>}
    </Card>
    {selected && result && <CustomerSheet key={selected.customer_name} customer={selected} currency={result.currency} scope={scope}
      onClose={() => setSelected(undefined)} />}
  </main>;
}
