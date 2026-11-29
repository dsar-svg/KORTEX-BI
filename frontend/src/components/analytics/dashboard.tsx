"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import Link from "next/link";
import { SolarIcon } from "@/components/ui/solar-icon";
import { BusinessChart } from "@/components/charts/business-chart";
import { Metric } from "@/components/kpi-cards/metric";
import { useFilters } from "@/components/layout/client-shell";
import { useSession } from "@/components/layout/session";
import { Card } from "@/components/ui/card";
import { DataTable, ExcelButton, type Column } from "@/components/ui/data-table";
import { DashboardSkeleton } from "@/components/ui/dashboard-skeleton";
import { ReportAvailability } from "@/components/ui/report-availability";
import { ReportExport } from "@/components/ui/report-export";
import { api, ApiError, labels, channelLabels, type AnalyticsData } from "@/lib/api";
import { localDate, money, number } from "@/lib/utils";

type AnalyticsModule = "pulso" | "ventas" | "finanzas" | "inventario";
const sales = { key: "sales", name: "Ingresos" };
const costs = { key: "costs", name: "Costos" };
const amount = { key: "amount", name: "Saldo" };
const invoiceColumns: Column[] = [
  { key: "customer_name", label: "Cliente" }, { key: "invoice_number", label: "Factura", display: "sku" },
  { key: "due_date", label: "Vencimiento", display: "date" }, { key: "days_overdue", label: "Días de mora", display: "number" },
  { key: "amount_due", label: "Saldo vencido", display: "overdue" },
];
const overdueCustomerColumns: Column[] = [
  { key: "customer_name", label: "Cliente" }, { key: "invoices", label: "Facturas", display: "number" },
  { key: "amount_due", label: "Monto", display: "overdue" }, { key: "days_overdue", label: "Días de mora", display: "number" },
  { key: "salesperson", label: "Vendedor" },
];
const stockColumns: Column[] = [
  { key: "sku", label: "SKU", display: "sku" }, { key: "name", label: "Producto" },
  { key: "available", label: "Disponible", display: "number" },
];

function Panel({ title, detail, children, className = "", action }: {
  title: string; detail?: string; children: ReactNode; className?: string; action?: ReactNode;
}) {
  return <Card data-report-panel={title} className={`grid content-start gap-4 ${className}`}>
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div><h2>{title}</h2>{detail && <p className="mt-1 text-xs text-muted">{detail}</p>}</div>
      {action}
    </div>
    {children}
  </Card>;
}

function Pulse({ data }: { data: AnalyticsData }) {
  const { metrics: m, currency } = data;
  const margins = "margin_rate" in m;
  const { modules } = useSession();
  const rows = data.products ?? [];
  return <>
    <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
      <Metric label="Ventas Netas" value={money(m.sales, currency)} detail="En el período seleccionado" icon="wallet-money" change={m.sales_change}
        breakdown={<BusinessChart kind="area" rows={data.trend ?? []} label="period" currency={currency} series={[sales]} />} />
      {margins && <Metric label="Margen Bruto Promedio" value={`${number(m.margin_rate, 1)}%`} detail="Sobre las ventas netas" icon="chart-square" tone="teal"
        breakdown={<BusinessChart kind="area" rows={data.trend ?? []} label="period" currency={currency} series={[sales, costs]} />} />}
      <Metric label="Cartera Vencida (+30d)" value={money(m.overdue, currency)} detail="Saldo pendiente al día de hoy" icon="alarm" tone="red"
        breakdown={<DataTable columns={invoiceColumns} rows={data.overdue_30_invoices ?? []} currency={currency} initialRows={8} />} />
      {"immobilized" in m ? <Metric label="Capital Inmovilizado (>60d)" value={money(m.immobilized, currency)} detail="Existencias sin ventas recientes" icon="box" tone="dark"
        breakdown={<DataTable columns={[...stockColumns, { key: "value", label: "Capital", display: "money" }]} rows={data.stock_alerts ?? []} currency={currency} initialRows={8} />} />
        : <Metric label="Ticket Promedio" value={money(m.average_ticket, currency)} detail="Venta neta por factura" icon="bill-list" tone="dark" />}
    </div>
    <div className="grid gap-5 lg:grid-cols-12">
      <Panel title={margins ? "Evolución de Ingresos vs. Costos" : "Evolución de Ingresos"} detail="Comportamiento durante el período seleccionado" className="lg:col-span-8">
        <BusinessChart kind="area" rows={data.trend ?? []} label="period" currency={currency} series={margins ? [sales, costs] : [sales]} />
      </Panel>
      <Panel title="Distribución por Categoría" detail="Participación en ventas netas" className="lg:col-span-4">
        <BusinessChart kind="donut" rows={data.categories ?? []} label="category" series={[sales]} currency={currency} />
      </Panel>
      <Panel title={margins ? "Top Productos por Rentabilidad" : "Top Productos por Ventas"} detail="Productos con mayor contribución al período" className="lg:col-span-7"
        action={modules.includes("ventas") && <Link href="/ventas" className="flex items-center gap-1 text-xs font-semibold text-primary">Ver ventas <SolarIcon name="arrow-right" size={14} /></Link>}>
        <DataTable rows={rows} initialRows={5} currency={currency} columns={[
          { key: "sku", label: "SKU", display: "sku" }, { key: "product", label: "Producto" },
          rows.some((row) => "available" in row) ? { key: "available", label: "Stock actual", display: "number" } :
            { key: "units", label: "Unidades", display: "number" },
          { key: "sales", label: "Ventas", display: "money" }, ...(margins ? [{ key: "margin_rate", label: "Margen %", display: "percent" } as const] : []),
        ]} />
      </Panel>
      <Panel title="Alertas Operativas del ERP" detail="Existencias y cuentas por cobrar que requieren atención" className="lg:col-span-5">
        {!(data.overdue_invoices?.length || data.shortages?.length) && <p className="empty">Sin alertas en el alcance actual.</p>}
        <ul className="grid gap-2">
          {(data.shortages ?? []).slice(0, 2).map((row, index) => <li key={index} className="flex items-start gap-3 rounded-xl border border-line p-3">
            <span className="icon-tile bg-amber-soft text-amber"><SolarIcon name="danger-triangle" /></span>
            <div><div className="font-semibold">Quiebre de stock</div><div className="text-xs text-muted">{row.name} · {row.sku}</div></div>
          </li>)}
          {(data.overdue_invoices ?? []).slice(0, 3).map((row, index) => <li key={index} className="flex items-start gap-3 rounded-xl border border-line p-3">
            <span className="icon-tile bg-crimson-soft text-crimson"><SolarIcon name="bill-cross" /></span>
            <div><div className="font-semibold">Factura vencida</div><div className="text-xs text-muted">{row.customer_name} · {money(row.amount_due, currency)}</div></div>
          </li>)}
        </ul>
      </Panel>
    </div>
    {data.weekly_summary && <Panel title="Resumen Ejecutivo Semanal">
      <p className="text-muted"><strong className="text-ink">{money(data.weekly_summary.sales, currency)}</strong> en ventas netas en los siete días hasta el {localDate(data.weekly_summary.period_end)}.</p>
    </Panel>}
  </>;
}

function Sales({ data }: { data: AnalyticsData }) {
  const { metrics: m, currency } = data;
  const { tenant } = useSession();
  const comparison = data.channel_comparison;
  const margins = "profit" in m;
  const [dimension, setDimension] = useState<"salesperson" | "warehouse">("salesperson");
  const customers = data.customers ?? [];
  const customerColumns: Column[] = [
    { key: "rank", label: "#", display: "number" }, { key: "customer", label: "Cliente" },
    { key: "sales", label: "Ventas netas", display: "money" },
    ...(margins ? [{ key: "margin_rate", label: "Margen %", display: "percent" } as const] : []),
    { key: "sales_share", label: "% acumulado", display: "percent" },
  ];
  return <>
    <div className="grid gap-4 sm:grid-cols-3">
      <Metric label="Ventas Netas" value={money(m.sales, currency)} detail="En el período seleccionado" icon="wallet-money" change={m.sales_change}
        breakdown={<BusinessChart kind="area" rows={data.trend ?? []} label="period" currency={currency} series={[sales]} />} />
      {margins && <Metric label="Utilidad Bruta Real" value={money(m.profit, currency)} detail={`${number(m.margin_rate, 1)}% sobre las ventas netas`} icon="chart-square" tone="teal"
        breakdown={<BusinessChart kind="horizontal" rows={data.categories ?? []} label="category" currency={currency} series={[{ key: "margin", name: "Margen" }]} />} />}
      <Metric label="Ticket Promedio" value={money(m.average_ticket, currency)} detail="Venta neta por factura" icon="bill-list" />
    </div>
    {tenant?.has_dual_sales_channels === true && comparison && <Panel title="Mayor vs. Detal"
      detail="Ventas netas de ambos canales para el período y almacén seleccionados">
      <div className="grid gap-3 sm:grid-cols-2" data-report-values={JSON.stringify({
        columns: ["Canal", "Ventas netas", "Facturas"],
        rows: comparison.channels.map((row) => [channelLabels[row.channel], row.sales, row.invoices]),
      })}>
        {comparison.channels.map((row) => <div key={row.channel}
          className={`grid gap-1 rounded-xl p-4 ${row.channel === "wholesale" ? "bg-brand-soft text-primary" : "bg-teal-soft text-sidebar"}`}>
          <p className="text-sm font-semibold">{channelLabels[row.channel]}</p>
          <p className="text-xl font-bold tabular-nums">{money(row.sales, currency)}</p>
          <p className="text-xs">{number(row.invoices)} {row.invoices === 1 ? "factura" : "facturas"}</p>
        </div>)}
      </div>
      {comparison.unclassified_invoices > 0 && <p className="text-xs text-muted">
        {number(comparison.unclassified_invoices)} {comparison.unclassified_invoices === 1 ? "factura sin canal asignado" : "facturas sin canal asignado"}.
      </p>}
    </Panel>}
    <div className="grid gap-5 lg:grid-cols-2">
      {data.salespeople?.length || data.warehouses?.length ? <Panel
        title={dimension === "salesperson" ? "Rendimiento por Vendedor" : "Rendimiento por Almacén"} detail="Ventas netas en el período"
        action={<select className="pill" aria-label="Dimensión del rendimiento" value={dimension} onChange={(event) => setDimension(event.target.value as typeof dimension)}><option value="salesperson">Vendedor</option><option value="warehouse">Almacén</option></select>}>
        <BusinessChart kind="horizontal" rows={(dimension === "salesperson" ? data.salespeople : data.warehouses) ?? []} label={dimension} currency={currency} series={[sales]} />
      </Panel> : <Panel title="Evolución de Ventas"><BusinessChart kind="area" rows={data.trend ?? []} label="period" currency={currency} series={[sales]} /></Panel>}
      <Panel title={margins ? "Matriz Volumen vs. Margen por Línea" : "Ventas por Categoría"} detail="Distribución por línea de productos">
        <BusinessChart kind={margins ? "scatter" : "bar"} rows={data.categories ?? []} label="category" currency={currency}
          series={margins ? [{ key: "units", name: "Volumen" }, { key: "margin", name: "Margen" }] : [sales]} />
      </Panel>
    </div>
    <Panel title="Ranking Top 10 Clientes (Pareto 80/20)" detail="Clientes ordenados por ventas netas" action={customers.length > 0 &&
      <ExcelButton filename="kortex-ventas-clientes" columns={customerColumns.map((column) => column.label)}
        rows={customers.map((row) => customerColumns.map((column) => row[column.key]))} />}>
      <DataTable rows={customers} currency={currency} columns={customerColumns} />
    </Panel>
  </>;
}

function Finance({ data }: { data: AnalyticsData }) {
  const { metrics: m, currency } = data;
  const { role } = useSession();
  const [detail, setDetail] = useState(false);
  const rows = (detail ? data.overdue_invoices : data.overdue_customers) ?? [];
  const columns = detail ? invoiceColumns : overdueCustomerColumns;
  const cashflow = data.cashflow ?? [];
  const hasOutflows = cashflow.some((row) => "outflow" in row);
  return <>
    <div className="grid gap-4 sm:grid-cols-3">
      {"available_liquidity" in m && <Metric label="Liquidez Disponible" value={money(m.available_liquidity, currency)}
        detail={m.available_liquidity == null ? "Saldos bancarios sin fuente conectada" : "Saldo contabilizado de bancos y caja"} icon="wallet" tone="teal" />}
      <Metric label={role === "sales_rep" ? "Cartera Vencida" : "Total por Cobrar"} value={money(m.receivable, currency)} detail="Saldos contabilizados pendientes" icon="card"
        breakdown={<BusinessChart kind="bar" rows={data.aging ?? []} label="period" currency={currency} series={[amount]} />} />
      {role === "sales_rep" ? <Metric label="Cartera Vencida (+30d)" value={money(m.overdue, currency)} detail="Facturas con más de 30 días vencidas" icon="alarm" tone="red"
        breakdown={<DataTable columns={invoiceColumns} rows={data.overdue_30_invoices ?? []} currency={currency} initialRows={8} />} />
        : <Metric label="Días Promedio Cobro" value={number(m.average_collection_days, 1)}
          detail={m.average_collection_days == null ? "Sin fechas de pago conciliadas" : "Según facturas emitidas en el período"} icon="clock-circle" tone="amber" />}
    </div>
    <div className="grid gap-5 lg:grid-cols-2">
      <Panel title="Antigüedad de Cartera" detail="Saldos según días de vencimiento">
        <BusinessChart kind="bar" rows={data.aging ?? []} label="period" currency={currency} series={[amount]} />
      </Panel>
      {role !== "sales_rep" && <Panel title="Proyección Flujo de Caja 30 días"
        detail={hasOutflows ? "Cobros estimados y vencimientos de proveedores" : "Entradas previstas según vencimientos de facturas"}>
        <BusinessChart kind="area" rows={cashflow} label="period" currency={currency}
          series={hasOutflows ? [{ key: "outflow", name: "Salidas" }, { key: "amount", name: "Entradas" }] : [{ key: "amount", name: "Entradas previstas" }]} />
      </Panel>}
    </div>
    <Panel title="Clientes con Saldo Vencido" detail="Saldos actuales de facturas emitidas hasta el fin del período" action={<div className="flex flex-wrap gap-2">
      <select className="pill" aria-label="Detalle de cartera" value={detail ? "invoices" : "customers"} onChange={(event) => setDetail(event.target.value === "invoices")}>
        <option value="customers">Por cliente</option><option value="invoices">Por factura</option>
      </select>
      {rows.length > 0 && <ExcelButton filename="kortex-cartera-vencida" columns={columns.map((column) => column.label)}
        rows={rows.map((row) => columns.map((column) => row[column.key]))} />}
    </div>}>
      <DataTable key={String(detail)} rows={rows} initialRows={8} currency={currency} columns={columns} />
    </Panel>
  </>;
}

function Inventory({ data }: { data: AnalyticsData }) {
  const { metrics: m, currency } = data;
  const margins = "immobilized" in m;
  return <>
    <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
      {margins && <Metric label="Rotación Anualizada" value={m.stock_turnover == null ? "—" : `${number(m.stock_turnover, 1)}×`} detail="Costo anualizado sobre stock actual" icon="refresh" />}
      {margins && <Metric label="Días de Inventario (DIO)" value={number(m.inventory_days, 1)} detail="Cobertura estimada según rotación" icon="clock-circle" tone="teal" />}
      <Metric label="SKUs en Quiebre" value={number(m.stockouts)} detail="Disponibilidad igual o menor a cero" icon="box" tone="amber"
        breakdown={<DataTable columns={stockColumns} rows={data.shortages ?? []} initialRows={8} />} />
      {margins && <Metric label="Capital Inmovilizado (>60d)" value={money(m.immobilized, currency)} detail="Existencias valoradas al costo" icon="box" tone="dark"
        breakdown={<DataTable columns={[...stockColumns, { key: "value", label: "Capital", display: "money" }]} rows={data.stock_alerts ?? []} currency={currency} initialRows={8} />} />}
    </div>
    <div className="grid gap-5 lg:grid-cols-12">
      <Panel title="Alertas de Existencias de Baja Rotación" detail="Productos con stock y más de 60 días desde su última venta" className="lg:col-span-7">
        <DataTable columns={[...stockColumns, { key: "days_without_sales", label: "Días sin venta", display: "number" },
          ...(margins ? [{ key: "value", label: "Capital", display: "money" } as const] : [])]} rows={data.stock_alerts ?? []} initialRows={6} currency={currency} />
      </Panel>
      <Panel title="Antigüedad del Inventario" detail={margins ? "Valor al costo por días desde la última venta" : "Unidades por días desde la última venta"} className="lg:col-span-5">
        <BusinessChart kind="donut" rows={data.stock_aging ?? []} label="period" currency={margins ? currency : undefined} series={[{ key: "amount", name: margins ? "Valor al costo" : "Unidades" }]} />
      </Panel>
    </div>
    <Panel title="Sugerencias de Reordenamiento" detail="Reposición según ventas observadas y cobertura de 30 días" action={<SolarIcon name="box" size={19} className="text-primary" />}>
      <DataTable rows={data.reorder ?? []} initialRows={6} columns={[...stockColumns, { key: "suggested", label: "Compra sugerida", display: "number" }]} />
    </Panel>
  </>;
}

const views = { pulso: Pulse, ventas: Sales, finanzas: Finance, inventario: Inventory };

export function AnalyticsDashboard({ module }: { module: AnalyticsModule }) {
  const { start, end, warehouse, channel, company } = useFilters();
  const params = new URLSearchParams({ start, end, ...(warehouse ? { warehouse } : {}) });
  if (channel) params.set("channel", channel);
  if (company) params.set("company_id", company);
  const path = `/analytics/${module}?${params}`;
  return <DashboardRequest key={path} module={module} path={path} />;
}

function DashboardRequest({ module, path }: { module: AnalyticsModule; path: string }) {
  const [result, setResult] = useState<{ data?: AnalyticsData; error?: string } | null>(null);
  const report = useRef<HTMLDivElement>(null);
  const { tenant, companies, sync } = useSession();
  const lastSync = sync?.last_sync_at;
  const salesRulesRevision = sync?.sales_rules_revision;
  const filters = useFilters();
  useEffect(() => {
    const controller = new AbortController();
    api<AnalyticsData>(path, { signal: controller.signal })
      .then((data) => {
        if (!controller.signal.aborted) setResult({ data });
      })
      .catch((issue: unknown) => {
        if (!controller.signal.aborted) setResult((previous) => ({
          data: issue instanceof ApiError && issue.status < 500 ? undefined : previous?.data,
          error: issue instanceof Error ? issue.message : "No se pudieron cargar los indicadores.",
        }));
      });
    return () => controller.abort();
  }, [path, lastSync, salesRulesRevision]);
  if (!result) return <DashboardSkeleton module={module} />;
  const View = views[module];
  return <main className="workspace grid gap-5">
    {result.error && <p role="alert" className="notice-error">{result.error}</p>}
    {result.data?.has_snapshot === false ? <ReportAvailability /> : result.data && <>
      <div className="flex justify-end">
        <ReportExport source={report} title={labels[module]} filename={`kortex-${module}-${filters.end}`}
          context={[tenant?.company_name, companies.find(({ id }) => String(id) === filters.company)?.name,
            `${localDate(filters.start)} – ${localDate(filters.end)}`, filters.warehouse,
            filters.channel ? channelLabels[filters.channel] : "", result.data.currency].filter(Boolean).join(" · ")} />
      </div>
      <div ref={report} className="grid gap-5"><View data={result.data} /></div>
    </>}
  </main>;
}
