"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import { animate, motion, useMotionValue, useReducedMotion, useTransform } from "framer-motion";
import { slogan } from "@/components/layout/kortex-logo";
import { SolarIcon, type SolarIconName } from "@/components/ui/solar-icon";
import { priceUSD } from "@/lib/pricing";
import { downloadReport } from "@/lib/report-export";
import { demoQuestions } from "./landing-data";
import styles from "./landing.module.css";

export const easeOut = [0.22, 1, 0.36, 1] as const;
export const stagger = { initial: {}, shown: { transition: { staggerChildren: 0.09 } } };
export const reveal = {
  initial: { y: 14, opacity: 0.94 },
  shown: { y: 0, opacity: 1, transition: { duration: 0.55, ease: easeOut } },
};

export function AnimatedNumber({ value, format = priceUSD }: { value: number; format?: (value: number) => string }) {
  const current = useMotionValue(value);
  const formatted = useTransform(current, format);
  const reduceMotion = useReducedMotion();

  useEffect(() => {
    if (reduceMotion) {
      current.set(value);
      return;
    }
    const animation = animate(current, value, { duration: 0.62, ease: easeOut });
    return () => animation.stop();
  }, [current, reduceMotion, value]);

  return <motion.span aria-hidden="true" className="tabular-nums">{formatted}</motion.span>;
}

export function Segmented<T extends string>({
  label, items, value, onChange, layoutId,
}: {
  label: string;
  items: { value: T; label: ReactNode }[];
  value: T;
  onChange: (value: T) => void;
  layoutId: string;
}) {
  return (
    <div className={styles.segmented} role="group" aria-label={label}>
      {items.map((item) => (
        <button key={item.value} type="button" aria-pressed={item.value === value} onClick={() => onChange(item.value)}>
          {item.value === value && <motion.span className={styles.segmentActive} layoutId={layoutId} transition={{ duration: 0.27, ease: easeOut }} />}
          <span className={styles.segmentLabel}>{item.label}</span>
        </button>
      ))}
    </div>
  );
}

const channels = [
  { value: "all", label: "Todos" },
  { value: "wholesale", label: "Al Mayor" },
  { value: "retail", label: "Al Detal" },
] as const;

type Channel = (typeof channels)[number]["value"];

const monthlySales = {
  wholesale: [13000, 17600, 15300, 21600, 19600, 25740],
  retail: [8000, 10500, 10000, 12800, 14000, 16480],
};
const demoPeriods = ["01–05", "06–10", "11–15", "16–20", "21–25", "26–30"];
const percent = (amount: number) => `${amount.toFixed(1)}%`;
const dashboardNav: [SolarIconName, string][] = [
  ["chart-square", "Pulso"], ["graph-up", "Ventas"], ["box", "Inventario"], ["wallet", "Finanzas"], ["users-group-rounded", "Clientes"],
];

export function DashboardPreview({ mark }: { mark: ReactNode }) {
  const [channel, setChannel] = useState<Channel>("all");
  const reduceMotion = useReducedMotion();
  const barTransition = { duration: reduceMotion ? 0 : 0.55, ease: easeOut };
  const wholesale = channel !== "retail";
  const retail = channel !== "wholesale";
  const series = monthlySales.wholesale.map((amount, index) => {
    const major = wholesale ? amount : 0;
    const minor = retail ? monthlySales.retail[index] : 0;
    return { sales: major + minor, costs: major * 0.758 + minor * 0.645 };
  });
  const sales = series.reduce((total, period) => total + period.sales, 0);
  const costs = series.reduce((total, period) => total + period.costs, 0);
  const metrics = [
    { label: "Ventas Netas", value: sales, format: priceUSD, icon: "wallet-money" },
    { label: "Margen Bruto", value: (1 - costs / sales) * 100, format: percent, icon: "graph-up" },
    { label: "Cartera Vencida", value: (wholesale ? 18340 : 0) + (retail ? 6420 : 0), format: priceUSD, icon: "bill-list" },
    { label: "Capital Inmovilizado", value: (wholesale ? 25950 : 0) + (retail ? 16530 : 0), format: priceUSD, icon: "box" },
  ] satisfies { label: string; value: number; format: (value: number) => string; icon: SolarIconName }[];

  return (
    <div className={styles.dashboard} id="panel-demo" aria-label="Vista interactiva del panel ejecutivo">
      <div className={styles.dashboardTop}>
        <span className={styles.dashboardBrand}>{mark} KÓRTEX<span className={styles.windowDivider} /> <span>Vista de producto</span></span>
        <span className={styles.dashboardStatus}><i /> Datos de ejemplo</span>
      </div>
      <div className={styles.dashboardLayout}>
        <div className={styles.dashboardSide} aria-hidden="true">
          <span>ANALÍTICA ERP</span>
          {dashboardNav.map(([icon, label]) => (
            <div key={label}><SolarIcon name={icon} size={15} />{label}</div>
          ))}
        </div>
        <div className={styles.dashboardMain}>
          <div className={styles.dashboardHeading}>
            <div>
              <h2>Pulso Ejecutivo</h2>
              <p>Resumen financiero · Abril</p>
            </div>
            <Segmented<Channel> label="Canal de ventas" items={[...channels]} value={channel} onChange={setChannel} layoutId="channel" />
          </div>
          <div className={styles.dashboardMetrics} aria-live="polite" aria-atomic="true">
            {metrics.map(({ label, value, format, icon }) => (
              <div key={label} className={styles.dashboardMetric}>
                <SolarIcon name={icon} size={16} />
                <span>{label}</span>
                <strong><span className="sr-only">{format(value)}</span><AnimatedNumber value={value} format={format} /></strong>
              </div>
            ))}
          </div>
          <figure className={styles.dashboardChart}>
            <figcaption>
              <span>Ventas vs. costos</span>
              <span className={styles.legend}><span><i />Ventas</span><span><i />Costos</span></span>
            </figcaption>
            <div className={styles.chartLayout} aria-hidden="true">
              <div className={styles.chartScale}><span>$45k</span><span>$30k</span><span>$15k</span><span>$0</span></div>
              <div className={styles.chartGrid}>
                <div className={styles.chartLines}><i /><i /><i /><i /></div>
                <div className={styles.chartBars}>
                  {series.map(({ sales, costs }, index) => (
                    <div key={demoPeriods[index]} className={styles.chartBarPair} title={`${demoPeriods[index]} · Ventas ${priceUSD(sales)} · Costos ${priceUSD(costs)}`}>
                      <motion.i initial={false} animate={{ height: `${sales / 450}%` }} transition={barTransition} />
                      <motion.i initial={false} animate={{ height: `${costs / 450}%` }} transition={barTransition} />
                    </div>
                  ))}
                </div>
              </div>
              <div className={styles.chartDates}>{demoPeriods.map((period) => <span key={period}>{period}</span>)}</div>
            </div>
            <p className="sr-only">{series.map((period, index) => `${demoPeriods[index]} de abril, ventas ${priceUSD(period.sales)} y costos ${priceUSD(period.costs)}.`).join(" ")}</p>
          </figure>
        </div>
      </div>
    </div>
  );
}

export function ModulePreview({ id }: { id: string }) {
  const reduceMotion = useReducedMotion();
  if (id === "pulso") {
    return (
      <figure className={styles.moduleCash}>
        <figcaption><span>Saldo proyectado a 30 días</span><strong>$86,420</strong></figcaption>
        <svg viewBox="0 0 440 130" role="img" aria-label="Proyección de flujo de caja ascendente" preserveAspectRatio="none">
          <defs>
            <linearGradient id="cash-fill" x1="0" x2="0" y1="0" y2="1">
              <stop offset="0%" stopColor="#0D9488" stopOpacity=".31" />
              <stop offset="100%" stopColor="#0D9488" stopOpacity="0" />
            </linearGradient>
          </defs>
          <path d="M0 23H440 M0 59H440 M0 95H440 M0 129H440" fill="none" stroke="currentColor" strokeOpacity=".14" />
          <path d="M2 111 C36 103 47 81 76 85 S125 99 149 85 S184 54 213 59 S263 68 292 41 S330 22 357 33 S403 48 438 9 V129 H2Z" fill="url(#cash-fill)" />
          <motion.path d="M2 111 C36 103 47 81 76 85 S125 99 149 85 S184 54 213 59 S263 68 292 41 S330 22 357 33 S403 48 438 9" fill="none" stroke="#0D9488" strokeWidth="3.5" strokeLinecap="round" vectorEffect="non-scaling-stroke"
            initial={{ pathLength: 0 }} animate={reduceMotion ? { pathLength: 1 } : undefined} whileInView={{ pathLength: 1 }}
            viewport={{ once: true }} transition={{ duration: reduceMotion ? 0 : 1, ease: easeOut }} />
        </svg>
        <div aria-hidden="true"><span>Hoy</span><span>+10 días</span><span>+20 días</span><span>+30 días</span></div>
      </figure>
    );
  }
  if (id === "canales") {
    return (
      <div className={styles.moduleChannels}>
        {([["Al Mayor", 24.2], ["Al Detal", 35.5]] as const).map(([label, amount]) => (
          <div key={label}>
            <div><span>{label}</span><strong>{percent(amount)}</strong></div>
            <span className={styles.moduleTrack}>
              <motion.i style={{ width: `${amount / 40 * 100}%` }} initial={{ scaleX: 0 }}
                animate={reduceMotion ? { scaleX: 1 } : undefined} whileInView={{ scaleX: 1 }}
                viewport={{ once: true }} transition={{ duration: reduceMotion ? 0 : 0.7, ease: easeOut }} />
            </span>
          </div>
        ))}
        <div className={styles.moduleScale} aria-hidden="true"><span>0%</span><span>20%</span><span>40%</span></div>
      </div>
    );
  }
  if (id === "inventario") {
    return <div className={styles.moduleFact}><strong>$42,480</strong><span>Sin rotación en +60 días</span></div>;
  }
  if (id === "clientes") {
    return <div className={styles.moduleFact}><strong>80/20</strong><span>Concentración de ventas</span></div>;
  }
  return <div className={styles.moduleRoles}><span><SolarIcon name="eye" size={15} /> Gerencia</span><span><SolarIcon name="lock-keyhole" size={15} /> Vendedor</span></div>;
}

type DemoAnswer = (typeof demoQuestions)[number];
const csvNumber = new Intl.NumberFormat("es-VE", { useGrouping: false, maximumFractionDigits: 2 });
const reportTimestamp = new Intl.DateTimeFormat("es-VE", {
  dateStyle: "short", timeStyle: "short", timeZone: "America/Caracas", hourCycle: "h23",
});

function displayAmount(amount: number, unit: string) {
  return unit === "%" ? percent(amount) : priceUSD(amount);
}

function downloadAnswer(report: DemoAnswer) {
  const [subject, detailLabel, amountLabel] = report.columns;
  const lines = [
    ["KÓRTEX | Agente Estratega", "", ""],
    [slogan, "", ""],
    ["Reporte", report.title, ""],
    ["Consulta", report.question, ""],
    ["Fuente", "Datos de ejemplo", ""],
    ["Generado", `${reportTimestamp.format(new Date())} VET`, ""],
    ["Resumen", report.answer, ""],
    ["", "", ""],
    [subject, report.unit === "%" ? `${detailLabel} (USD)` : detailLabel, `${amountLabel} (${report.unit})`],
    ...report.rows.map(({ label, detail, amount }) => [label, detail, amount]),
  ];
  const csv = lines.map((line) => line.map((value) =>
    typeof value === "number" ? csvNumber.format(value) : `"${value.replaceAll('"', '""')}"`,
  ).join(";")).join("\r\n");
  const bytes = new TextEncoder().encode(`\uFEFF${csv}\r\n`);
  downloadReport(bytes, "text/csv;charset=utf-8", `kortex-agente-estratega-${report.id}.csv`);
}

function Report({ report, announce }: { report: DemoAnswer; announce: (message: string) => void }) {
  const reduceMotion = useReducedMotion();
  const [length, setLength] = useState(0);
  const conversation = useRef<HTMLDivElement>(null);
  const complete = reduceMotion || length >= report.answer.length;
  const maxAmount = Math.max(...report.rows.map(({ amount }) => amount));

  useEffect(() => {
    const reply = conversation.current;
    if (!reply) return;
    const { top, bottom } = reply.getBoundingClientRect();
    if (!complete || reduceMotion || (bottom > 0 && top < window.innerHeight)) {
      reply.scrollIntoView({ block: "nearest" });
    }
  }, [complete, reduceMotion]);

  useEffect(() => {
    if (complete) announce(report.answer);
  }, [announce, complete, report.answer]);

  useEffect(() => {
    if (reduceMotion) return;
    let written = 0;
    const timer = window.setInterval(() => {
      written += 3;
      setLength(written);
      if (written >= report.answer.length) window.clearInterval(timer);
    }, 22);
    return () => window.clearInterval(timer);
  }, [reduceMotion, report.answer.length]);

  return (
    <div className={styles.chatConversation} ref={conversation}>
      <p className={styles.chatQuestion}>{report.question}</p>
      <div className={styles.chatAnswer}>
        <p aria-hidden={!complete}>{complete ? report.answer : report.answer.slice(0, length)}{!complete && <i className={styles.typingCursor} />}</p>
        {complete && (
          <motion.div initial={{ y: 5, opacity: 0.85 }} animate={{ y: 0, opacity: 1 }} transition={{ duration: 0.26 }}>
            <table>
              <thead><tr>{report.columns.map((column) => <th key={column} scope="col">{column}</th>)}</tr></thead>
              <tbody>
                {report.rows.map(({ label, detail, amount }) => (
                  <tr key={label}>
                    <th scope="row">{label}</th><td>{report.unit === "%" ? priceUSD(detail) : detail}</td>
                    <td>{displayAmount(amount, report.unit)}<span className={styles.chatBar} aria-hidden="true"><motion.i initial={{ scaleX: 0 }} animate={{ scaleX: amount / maxAmount }} transition={{ duration: 0.48, ease: easeOut }} /></span></td>
                  </tr>
                ))}
              </tbody>
            </table>
            <button type="button" className={styles.chatExport} onClick={() => downloadAnswer(report)}><SolarIcon name="download" size={16} /> Descargar CSV</button>
          </motion.div>
        )}
      </div>
    </div>
  );
}

export function AgentPreview() {
  const [selected, setSelected] = useState<number | null>(null);
  const [announcement, setAnnouncement] = useState("");
  const reduceMotion = useReducedMotion();

  return (
    <div className={styles.chat}>
      <div className={styles.chatHeader}>
        <span className={styles.agentIcon}><SolarIcon name="stars" size={23} /></span>
        <div><h3>Agente Estratega</h3><p>Simulador · Datos de ejemplo</p></div>
        <span className={styles.chatLive}><i /> Demo</span>
      </div>
      <div className={styles.chatBody}>
        <div className={styles.chatWelcome}>
          <SolarIcon name="chat-round-dots" size={26} />
          <div><strong>¿Qué quieres saber de tu negocio?</strong><p>Elige una pregunta para ver un análisis de ejemplo.</p></div>
        </div>
        <div className={styles.chatPrompts} role="group" aria-label="Preguntas de ejemplo">
          {demoQuestions.map(({ question }, index) => (
            <button type="button" key={question} aria-pressed={selected === index} aria-controls="agent-response" onClick={() => {
              if (selected === index) return;
              setAnnouncement(reduceMotion ? "" : "El agente está escribiendo.");
              setSelected(index);
            }}>
              <span>{question}</span><SolarIcon name="arrow-right-up" size={15} />
            </button>
          ))}
        </div>
        <p className="sr-only" role="status">{announcement}</p>
        <div id="agent-response">
          {selected !== null && <Report key={selected} report={demoQuestions[selected]} announce={setAnnouncement} />}
        </div>
      </div>
    </div>
  );
}
