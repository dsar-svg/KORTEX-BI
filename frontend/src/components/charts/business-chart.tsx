"use client";

import { useId } from "react";
import {
  Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, Legend, Line, LineChart, Pie, PieChart,
  ReferenceLine, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis,
} from "recharts";
import type { DataRow } from "@/lib/api";
import { money, number } from "@/lib/utils";

export const chartColors = ["#0f4c81", "#0d9488", "#38bdf8", "#94a3b8", "#d97706", "#334155"];
const tick = { fill: "#475569", fontSize: 11 };
const tooltip = { border: "1px solid #e2e8f0", borderRadius: 12, boxShadow: "0 8px 24px -4px #0f172a14", fontSize: 12 };

type Series = { key: string; name: string };
type Props = { rows: DataRow[]; label: string; series: Series[]; currency?: string; kind?: "area" | "bar" | "line" | "horizontal" | "donut" | "scatter"; };

export function BusinessChart(props: Props) {
  const { rows, label, series } = props;
  const values = { columns: [label, ...series.map(({ name }) => name)],
    rows: rows.map((row) => [row[label], ...series.map(({ key }) => row[key])]) };
  return <div className="min-w-0" data-report-chart={JSON.stringify(values)}>
    <ChartGraphic {...props} />
  </div>;
}

function ChartGraphic({ rows, label, series, currency, kind = "bar" }: Props) {
  const id = useId().replace(/[^a-zA-Z0-9]/g, "");
  const format = (value: unknown) => currency ? money(value, currency) : number(value, 1);
  const compact = (value: number) => currency ? money(value, currency, true) : number(value);
  if (rows.length === 0) return <p className="empty">Sin datos para este período.</p>;
  const data = rows.map((row) => {
    const parsed = { ...row };
    for (const item of series) parsed[item.key] = row[item.key] === null || row[item.key] === undefined ? null : Number(row[item.key]);
    return parsed;
  });
  const horizontal = kind === "horizontal";
  const bars = series.map((item, index) => <Bar key={item.key} dataKey={item.key} name={item.name}
    fill={chartColors[index]} radius={horizontal ? [0, 5, 5, 0] : [5, 5, 0, 0]} maxBarSize={horizontal ? 16 : 34} isAnimationActive={false} />);
  const legend = series.length > 1 ? <Legend iconType="circle" iconSize={8} wrapperStyle={{ fontSize: 12 }} /> : null;
  const grid = <CartesianGrid stroke="#e2e8f0" strokeDasharray="4 4" vertical={horizontal} horizontal={!horizontal} />;
  const tooltipElement = <Tooltip contentStyle={tooltip} formatter={(value) => format(value)} />;
  const x = <XAxis dataKey={label} tick={tick} tickLine={false} axisLine={false} minTickGap={18} />;
  const y = <YAxis tick={tick} tickLine={false} axisLine={false} width={62} tickFormatter={compact} />;
  if (kind === "donut") {
    const key = series[0].key;
    const positive = data.filter((row) => Number(row[key]) > 0);
    if (!positive.length) return <p className="empty">Sin datos para este período.</p>;
    const total = positive.reduce((sum, row) => sum + Number(row[key]), 0);
    return <div className="grid gap-3">
      <div className="relative h-[180px] min-w-0">
        <ResponsiveContainer width="100%" height="100%" minWidth={0} minHeight={0}>
          <PieChart><Pie data={positive} dataKey={key} nameKey={label} outerRadius={83} innerRadius={60} paddingAngle={2}
            stroke="none" isAnimationActive={false}>{positive.map((_, i) => <Cell key={i} fill={chartColors[i % chartColors.length]} />)}</Pie>{tooltipElement}</PieChart>
        </ResponsiveContainer>
        <div className="pointer-events-none absolute inset-0 grid place-content-center text-center"><strong className="text-lg">{compact(total)}</strong><span className="text-xs text-muted">Total</span></div>
      </div>
      <ul className="grid gap-2">
        {positive.map((row, i) => <li key={i} className="flex justify-between gap-2 text-xs">
          <span className="flex min-w-0 items-center gap-2"><span className="size-2 shrink-0 rounded-full" style={{ background: chartColors[i % chartColors.length] }} />
            <span className="truncate">{row[label]}</span></span><span className="font-semibold">{(100 * Number(row[key]) / total).toFixed(1)}%</span>
        </li>)}
      </ul>
    </div>;
  }
  if (kind === "scatter") {
    const [first, second] = series;
    const mean = (key: string) => data.reduce((sum, row) => sum + Number(row[key]), 0) / data.length;
    return <div className="h-[250px] min-w-0"><ResponsiveContainer width="100%" height="100%" minWidth={0} minHeight={0}>
      <ScatterChart margin={{ top: 14, right: 20, bottom: 12, left: -7 }}>
        <CartesianGrid stroke="#e2e8f0" strokeDasharray="4 4" />
        <XAxis type="number" dataKey={first.key} name={first.name} tick={tick} axisLine={false} />
        <YAxis type="number" dataKey={second.key} name={second.name} tick={tick} tickFormatter={compact} axisLine={false} width={65} />
        <ReferenceLine x={mean(first.key)} stroke="#94a3b8" strokeDasharray="4 4" />
        <ReferenceLine y={mean(second.key)} stroke="#94a3b8" strokeDasharray="4 4" />
        <Tooltip contentStyle={tooltip} cursor={{ strokeDasharray: "4 4" }} content={({ active, payload }) => {
          const row = payload?.[0]?.payload as DataRow | undefined;
          if (!active || !row) return null;
          return <div className="card grid gap-1 p-3 text-xs"><strong>{row[label]}</strong><span>{first.name} · {number(row[first.key])}</span><span>{second.name} · {format(row[second.key])}</span></div>;
        }} />
        <Scatter data={data} fill={chartColors[0]} isAnimationActive={false}>{data.map((_, index) => <Cell key={index} fill={chartColors[index % chartColors.length]} />)}</Scatter>
      </ScatterChart>
    </ResponsiveContainer></div>;
  }
  return <div className={kind === "area" ? "h-[270px] min-w-0" : "h-[240px] min-w-0"}>
    <ResponsiveContainer width="100%" height="100%" minWidth={0} minHeight={0}>
      {kind === "area" ? <AreaChart data={data} margin={{ top: 12, right: 14, left: -10 }}>
        <defs>{series.map((item, index) => <linearGradient key={item.key} id={`${id}${index}`} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor={chartColors[index]} stopOpacity={0.2} /><stop offset="100%" stopColor={chartColors[index]} stopOpacity={0.025} />
        </linearGradient>)}</defs>
        {grid}{x}{y}{tooltipElement}{legend}
        {series.map((item, index) => <Area key={item.key} type="monotone" dataKey={item.key} name={item.name}
          stroke={chartColors[index]} strokeWidth={2.5} fill={`url(#${id}${index})`} isAnimationActive={false} />)}
      </AreaChart> : kind === "line" ? <LineChart data={data} margin={{ top: 14, right: 14, left: -10 }}>
        {grid}{x}{y}{tooltipElement}{legend}{series.map((item, index) => <Line key={item.key} dataKey={item.key} name={item.name}
          type="monotone" strokeWidth={2.5} stroke={chartColors[index]} isAnimationActive={false} />)}
      </LineChart> : <BarChart data={data} layout={horizontal ? "vertical" : "horizontal"} margin={{ top: 14, right: 10, left: horizontal ? 0 : -10 }}>
        {grid}
        {horizontal ? <XAxis type="number" tick={tick} tickFormatter={compact} axisLine={false} tickLine={false} /> : x}
        {horizontal ? <YAxis type="category" dataKey={label} tick={tick} width={110} tickLine={false} axisLine={false} /> : y}
        {tooltipElement}{legend}{bars}
      </BarChart>}
    </ResponsiveContainer>
  </div>;
}
