"use client";
import { useState, type KeyboardEvent } from "react";
import { money } from "./landing-data";
const cases = [
  {
    lo: 0,
    hi: 30000,
    now: [1400, 2200, 4400, 4600, 7500, 8900, 9000, 11400, 14900, 15100, 16200, 20100, 21000, 21600, 24600],
    last: [1200, 1750, 2500, 4200, 5000, 5800, 8350, 9100, 10500, 12100, 14000, 14900, 16700, 19100, 20500],
    desc: "Ventas acumuladas hasta el día 15. Este mes $24.600, el mes pasado $20.500.",
    title: "Vendiste $4.100 más.",
    copy: "Tu utilidad bruta se mantuvo en $6.150, igual que el mes pasado al día 15.",
    link: "Ver por qué",
  },
  {
    lo: 20,
    hi: 35,
    now: [31, 30.8, 30, 30.3, 29, 28.1, 28.7, 27.3, 27, 26, 26.2, 25.6, 25.9, 25.1, 25],
    last: [30.5, 30, 29.9, 30.5, 31, 31.2, 30.7, 30, 29.4, 30.5, 31, 30, 29.7, 30.1, 30],
    desc: "Margen bruto acumulado hasta el día 15. Este mes 25 %, el mes pasado 30 %.",
    title: "Te quedan $25 de cada $100.",
    copy: "Por cada $100 vendidos, el costo de la mercancía pasó de $70 a $75.",
    link: "Ver dinero en caja",
  },
  {
    lo: 3000,
    hi: 7500,
    now: [5750, 6150, 6200, 6550, 5350, 5800, 6100, 6000, 4650, 5200, 5550, 4100, 4550, 4400, 4800],
    last: [5500, 5800, 6400, 6300, 6500, 5900, 6250, 6900, 6350, 6150, 6750, 6300, 6650, 5800, 6000],
    desc: "Saldo en caja al día 15. Este mes $4.800, el mes pasado $6.000.",
    title: "Faltan $1.200 para el viernes.",
    copy: "Vencen pagos por $6.000 y tienes $4.800 en caja. ¿Qué puedes cobrar antes?",
    link: "Volver a ventas",
  },
];
export function BusinessPulse() {
  const [index, setIndex] = useState(0);
  const s = cases[index],
    y = (v: number) => (144 * (s.hi - v)) / (s.hi - s.lo);
  const curve = (points: number[]) =>
    points
      .map((v, i) => {
        const w = 400 / (points.length - 1),
          x = w * i;
        if (!i) return "M0 " + y(v);
        return (
          "C" +
          (x - 0.55 * w) +
          " " +
          y(points[i - 1]) +
          " " +
          (x - 0.45 * w) +
          " " +
          y(v) +
          " " +
          x +
          " " +
          y(v)
        );
      })
      .join(" ");
  const line = curve(s.now);
  function navigate(event: KeyboardEvent<HTMLDivElement>) {
    const { key } = event;
    if (!["Home", "End", "ArrowLeft", "ArrowRight"].includes(key)) return;
    event.preventDefault();
    const count = cases.length;
    const next =
      key === "Home"
        ? 0
        : key === "End"
          ? count - 1
          : (index + (key === "ArrowLeft" ? -1 : 1) + count) % count;
    event.currentTarget.querySelectorAll("button")[next].focus();
    setIndex(next);
  }
  return (
    <section className="businessPulse" aria-labelledby="pulseTitle">
      <div className="pulseHead">
        <h3 id="pulseTitle">
          <svg aria-hidden="true" className="ic" viewBox="0 0 24 24">
            <path d="M1 12h5l3-9 5 18 3-9h6" />
          </svg>
          Pulso del mes
        </h3>
        <small>Datos de ejemplo</small>
      </div>
      <div className="pulseTabs" onKeyDown={navigate} role="group" aria-label="Indicador que quieres ver">
        <button
          aria-pressed={index === 0}
          onClick={() => setIndex(0)}
          aria-controls="pulsePlot pulseStory"
          type="button"
        >
          <span>Ventas</span>
          <b>$24.600</b>
          <i>↑ 20 %</i>
        </button>
        <button
          aria-pressed={index === 1}
          onClick={() => setIndex(1)}
          aria-controls="pulsePlot pulseStory"
          type="button"
        >
          <span>Margen bruto</span>
          <b>25 %</b>
          <i>↓ 5 puntos</i>
        </button>
        <button
          aria-pressed={index === 2}
          onClick={() => setIndex(2)}
          aria-controls="pulsePlot pulseStory"
          type="button"
        >
          <span>En caja</span>
          <b>$4.800</b>
          <i>↓ 20 %</i>
        </button>
      </div>
      <div id="pulsePlot">
        <div className="pulseLegend">
          <span>Este mes</span>
          <span>Mes pasado</span>
        </div>
        <div className="pulseGraph" key={index} aria-label={s.desc} role="img">
          <div className="pulseLabels" aria-hidden="true">
            {[0, 1, 2, 3].map((i) => {
              const value = s.hi - ((s.hi - s.lo) * i) / 3;
              return <span key={i}>{index === 1 ? value + " %" : money(value)}</span>;
            })}
          </div>
          <svg aria-hidden="true" preserveAspectRatio="none" viewBox="0 0 400 144">
            <defs>
              <linearGradient id="pulseFade" x1="0" x2="0" y1="0" y2="1">
                <stop stopColor="#19b396" stopOpacity=".32" />
                <stop offset="1" stopColor="#19b396" stopOpacity=".025" />
              </linearGradient>
            </defs>
            <path
              d="M0 0H400 M0 48H400 M0 96H400 M0 144H400"
              stroke="#d5e3e3"
              strokeDasharray="3 3"
              fill="none"
              vectorEffect="non-scaling-stroke"
            />
            <path id="pulseFill" d={line + " L400 144 L0 144 Z"} fill="url(#pulseFade)" />
            <path
              id="pulsePrev"
              d={curve(s.last)}
              stroke="#869cba"
              strokeWidth="2.3"
              strokeDasharray="5 6"
              fill="none"
              strokeLinecap="round"
              vectorEffect="non-scaling-stroke"
            />
            <path
              id="pulseNow"
              d={line}
              stroke="#007a67"
              strokeWidth="3.2"
              strokeLinecap="round"
              strokeLinejoin="round"
              fill="none"
              vectorEffect="non-scaling-stroke"
              pathLength="1"
            />
          </svg>
          <span className="pulseDot" style={{ top: (y(s.now.at(-1)!) / 144) * 100 + "%" }}></span>
          <div className="pulseDays" aria-hidden="true">
            <span>Día 1</span>
            <span>5</span>
            <span>10</span>
            <span>15</span>
          </div>
        </div>
      </div>
      <div id="pulseStory">
        <div aria-live="polite" aria-atomic="true">
          {cases.map((entry, i) => (
            <div key={entry.title} aria-hidden={index !== i}>
              <h4>{entry.title}</h4>
              <p>{entry.copy}</p>
            </div>
          ))}
        </div>
        <button id="pulseNext" onClick={() => setIndex((index + 1) % cases.length)} type="button">
          <span>{s.link}</span>
          <svg className="ic" viewBox="0 0 24 24" aria-hidden="true">
            <path d="M3 12h17m-7-7 7 7-7 7" />
          </svg>
        </button>
      </div>
    </section>
  );
}
