"use client";

import { useState } from "react";
import { BusinessChart } from "@/components/charts/business-chart";
import { SolarIcon } from "@/components/ui/solar-icon";
import { money } from "@/lib/utils";
import { cashDate, cashDemo, openingCash, sources, type Source, type CollectionMode, type Delay } from "./cash-demo-data";
import styles from "./landing.module.css";
import sheet from "./cash-demo.module.css";

const dollars = (cents: number) => money(cents / 100);

export function CashDemo({ onDemo }: { onDemo: () => void }) {
  return <section id="ventas-financiadas" className={sheet.section} aria-labelledby="cash-title">
    <div className={styles.container}>
      <header className={sheet.heading}>
        <div><p className={sheet.kicker}>Plan Estratega · Ventas financiadas</p>
          <h2 id="cash-title">Saber cuándo cobras cambia cuándo puedes pagar.</h2></div>
        <div><p>Mira qué día entran tus cuotas y cuánto queda en caja después de pagar mercancía, nómina y servicios.</p>
          <button type="button" className={styles.textLink} onClick={onDemo}>Consultar el piloto de Cashea <SolarIcon name="arrow-right" size={17} /></button></div>
      </header>
      <CashSimulator />
    </div>
  </section>;
}

export function CashSimulator({ portalView }: { portalView?: "sales" | "cash" }) {
  const [publicView, setView] = useState<"cash" | "sales">("cash");
  const view = portalView ?? publicView;
  const [mode, setMode] = useState<CollectionMode>("installments");
  const [delay, setDelay] = useState<Delay>("history");
  const [confirmed, setConfirmed] = useState(false);
  const { sales, weeks, days, next, first, shortfall, finalBalance, timing } = cashDemo(mode, delay, confirmed);
  const automatic = delay === "history";
  return <section className={sheet.console} aria-label="Proyección de ventas financiadas">
    <header className={sheet.context}>
      <span>Distribuidora Horizonte{!portalView && " · Datos ficticios"}</span>
      <span>7 dic 2026 – 3 ene 2027 · USD</span>
    </header>
    {!portalView && <nav aria-label="Vista financiera" className={sheet.nav}>
      <button type="button" aria-pressed={view === "sales"} onClick={() => setView("sales")}>Ventas y cuotas</button>
      <button type="button" aria-pressed={view === "cash"} onClick={() => setView("cash")}>Flujo de caja</button>
    </nav>}
    {view === "sales" ? <SalesLedger sales={sales} /> : <>
    <div className={sheet.answers} aria-live="polite">
      <div className={sheet.deposit}>
        <h2><SolarIcon name="calendar" size={20} /> Próximo cobro financiado</h2>
        <strong>{next ? dollars(next.net) : "Sin cobros pendientes"}</strong>
        {next ? <div>
          <p>{sources[next.source].name} · {next.label} · Vence el {cashDate(next.due)}</p>
          {next.estimated && <p><b>{automatic ? "Cobro estimado" : "Cobro simulado"} · {cashDate(next.day)}</b></p>}
        </div> : <p>Dentro de estas cuatro semanas</p>}
      </div>
      <div className={sheet.coverage} data-risk={!!shortfall}>
        <h2><SolarIcon name={shortfall ? "danger-triangle" : "check-circle"} size={20} /> ¿Alcanza para los gastos?</h2>
        <strong>{shortfall ? `Faltan ${dollars(-shortfall.balance)} el ${cashDate(shortfall.day)}` : "Sí, durante las cuatro semanas"}</strong>
        <p>{shortfall ? `Primer día con saldo negativo al pagar ${shortfall.expenseLabel.toLowerCase()}.` : `Después del último pago quedarían ${dollars(finalBalance)} en caja.`}</p>
      </div>
    </div>
    <div className={sheet.ledger}>
      <div className={sheet.ledgerHeading}><div><h3>Evolución del saldo</h3>
        <p>Saldo inicial de {dollars(openingCash)}</p></div>
      </div>
        <BusinessChart kind="line" currency="USD" zeroLine label="date" series={[{ key: "balance", name: "Saldo al final del día" }]}
          rows={days.map(day => ({ date: cashDate(day.day), balance: day.balance / 100 }))} />
      <h3 className={sheet.sectionTitle}>Cobros y gastos por semana</h3>
      <p className={sheet.note}>Incluye los cobros de todas las fuentes, otros ingresos y los pagos previstos de mercancía, proveedores, nómina, alquiler y servicios.</p>
      <div className={sheet.timing}>
        {timing.medianDays != null ? <p>De {timing.count} cuotas cobradas por Cashea, {timing.onTime} llegaron a tiempo. El retraso habitual fue de <b>{timing.medianDays} días</b> (mediana). Para las otras fuentes se usa el vencimiento.</p>
          : <p>Aún falta historial de adelantos para estimar el retraso. La proyección automática usa las fechas programadas.</p>}
        {!automatic && <p role="status">Estás viendo un supuesto de {delay === "0" ? "pago puntual" : `${delay} días de atraso`}. <button type="button" onClick={() => setDelay("history")}>Volver a la proyección automática</button></p>}
        <details><summary>Probar otro escenario</summary><div className={sheet.controls}>
          <label>Modalidad para F-1059 (Cashea)<select value={mode} onChange={(e) => { setMode(e.target.value as CollectionMode); setDelay("history"); setConfirmed(false); }}>
            <option value="installments">Por cuotas</option><option value="weekly">Adelanto semanal</option></select></label>
          <label>Supuesto de cobro<select value={delay} onChange={(e) => setDelay(e.target.value as Delay)}>
            <option value="history">Automático</option><option value="0">Al vencimiento</option><option value="7">7 días después</option><option value="14">14 días después</option></select></label>
        </div></details>
      </div>
      <div className={sheet.tableWrap} tabIndex={0} role="region" aria-label="Flujo de caja semanal">
        <table className={sheet.table}>
          <thead><tr>{["Semana", "Ventas financiadas", "Otros cobros", "Gastos", "Saldo final"].map(label => <th scope="col" key={label}>{label}</th>)}</tr></thead>
          <tbody>{weeks.map(week => <tr key={week.start}><th scope="row">{cashDate(week.start)} – {cashDate(week.end)}</th>
            <td data-label="Ventas financiadas" className={sheet.income}>{dollars(week.financed)}</td><td data-label="Otros cobros">{dollars(week.other)}</td><td data-label="Gastos">−{dollars(week.expense)}</td>
            <td data-label="Saldo final" className={sheet.balance} data-risk={week.balance < 0}>{dollars(week.balance)}</td></tr>)}</tbody>
        </table>
      </div>
      <details className={sheet.detail}><summary>Ver fechas de cobro y pago</summary>
        <ul>{days.filter(day => day.financed || day.other || day.expense).map(day =>
          <li key={day.day}><b>{cashDate(day.day)}</b><div>
            {day.deposits.map(item => <p key={item.label}><span>{sources[item.source].name} · {item.label} · {item.settled ? "Recibido" : `Programado para el ${cashDate(item.due)}`}</span><strong>{dollars(item.net)}</strong></p>)}
            {day.other > 0 && <p><span>Otros cobros</span><strong>{dollars(day.other)}</strong></p>}
            {day.expense > 0 && <p><span>{day.expenseLabel}</span><strong>−{dollars(day.expense)}</strong></p>}
          </div></li>)}</ul>
        {first && <label className={sheet.confirm}><input type="checkbox" checked={confirmed} onChange={e => setConfirmed(e.target.checked)} />
          Dar por recibido el primer depósito de {first.label} el {cashDate(first.due)}</label>}
        <p className={sheet.note}>Comisiones ilustrativas sobre las cuotas: Cashea 4 %, Cuota Norte 2,5 %. El crédito propio se cobra íntegro.</p>
      </details>
    </div>
    </>}
  </section>;
}

function SalesLedger({ sales }: { sales: ReturnType<typeof cashDemo>["sales"] }) {
  const [source, setSource] = useState<Source | "all">("all");
  const selected = sales.filter(sale => source === "all" || sale.source === source);
  const saleAmount = selected.reduce((sum, sale) => sum + sale.down + sale.financed, 0);
  const pending = selected.flatMap(sale => sale.deposits).reduce((sum, deposit) => sum + (deposit.settled ? 0 : deposit.net), 0);
  return <div className={sheet.ledger}>
    <div className={sheet.ledgerHeading}><div><h3>Ventas por fuente de financiamiento</h3>
      <p>Consulta una venta para ver sus cuotas y el dinero que recibe el comercio.</p></div>
      <div className={sheet.controls}><label>Fuente<select value={source} onChange={e => setSource(e.target.value as Source | "all")}>
        <option value="all">Todas las fuentes</option>
        {Object.entries(sources).map(([id, item]) => <option key={id} value={id}>{item.name}</option>)}
      </select></label></div>
    </div>
    <dl className={sheet.totals}><div><dt>Importe de {selected.length} ventas</dt><dd>{dollars(saleAmount)}</dd></div>
      <div><dt>Neto pendiente de recibir</dt><dd>{dollars(pending)}</dd></div></dl>
    {selected.map(sale => <details key={sale.id} className={sheet.sale}>
      <summary><span><b>{sale.id} · {sale.customer}</b><small>{sources[sale.source].name} · {cashDate(sale.sold)}</small></span>
        <strong>{dollars(sale.down + sale.financed)}</strong></summary>
      <p>Inicial {dollars(sale.down)} · Financiado {dollars(sale.financed)} · {sale.count} cuotas</p>
      {sale.advance && <p>El cliente paga sus cuotas el {sale.installments.map(i => cashDate(i.due)).join(", ")}. El comercio recibe un solo adelanto.</p>}
      <div className={sheet.tableWrap}><table className={sheet.schedule}>
        <thead><tr>{["Cobro", "Vence", "Ingreso en caja", "Importe", "Neto al comercio"].map(col => <th scope="col" key={col}>{col}</th>)}</tr></thead>
        <tbody>{sale.deposits.map((d,i) => <tr key={d.id}><th scope="row">{sale.advance ? "Adelanto" : `Cuota ${i+1}`}</th>
          <td>{cashDate(d.due)}</td><td>{d.settled ? "Recibido" : d.estimated ? "Previsto" : "Según calendario"} · {cashDate(d.day)}</td>
          <td>{dollars(d.gross)}</td><td>{dollars(d.net)}</td></tr>)}</tbody>
      </table></div>
    </details>)}
  </div>;
}
