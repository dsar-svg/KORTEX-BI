"use client";
import { useState } from "react";
import { plans, money, estimate } from "./landing-data";
const icons = [
  <svg
    viewBox="0 0 64 54"
    fill="none"
    stroke="currentColor"
    strokeWidth="3"
    strokeLinecap="round"
    strokeLinejoin="round"
    aria-hidden="true"
  >
    <path d="M6 16h12v10h5l6-16 8 29 6-17h15M10 32v15h45V32" />
  </svg>,
  <svg
    viewBox="0 0 64 54"
    fill="none"
    stroke="currentColor"
    strokeWidth="3"
    strokeLinecap="round"
    strokeLinejoin="round"
    aria-hidden="true"
  >
    <path d="M33 4a23 23 0 1 0 .01 0M33 4v5m0 36v5M10 27h5m36 0h5M22 38l6-16 16-6-6 16ZM28 22l10 10" />
  </svg>,
  <svg
    viewBox="0 0 64 54"
    fill="none"
    stroke="currentColor"
    strokeWidth="3"
    strokeLinecap="round"
    strokeLinejoin="round"
    aria-hidden="true"
  >
    <path d="M5 42h54M10 42V31h9v11m8 0V21h9v21m8 0V11h9v31M8 24 29 6m-10 0h10v10" />
  </svg>,
];
export function Plans() {
  const [annual, setAnnual] = useState(false);
  const [index, setIndex] = useState(1);
  const [qty, setQty] = useState("5");
  const [dual, setDual] = useState(true);
  const [financing, setFinancing] = useState(false);
  const users = Math.min(9999, Math.max(1, Math.floor(Number(qty)) || 1));
  const plan = plans[index];
  const perUser = plan.name === "Estratega";
  const finIncluded = plan.name !== "Pulso";
  const period = annual ? "anual" : "mensual";
  const { fee, setup, seats, extras, monthlyExtras, firstYear } = estimate(
    plan,
    users,
    annual,
    dual,
    financing,
  );
  const summary = [
    "Usuarios solicitados: " + users,
    ...extras.map(([label, price]) => label + " · " + money(price) + " al mes"),
    "Estimado del primer año: " + money(firstYear),
  ].join("\n");
  return (
    <section id="planes" className="wrap pad">
      <div className="between pricehead">
        <div>
          <h2>Un plan para tu operación.</h2>
          <p>Los tres incluyen facturación, compras, inventario y caja.</p>
          <a className="link toCalc" href="#cotizador">
            Calcular el costo de mi primer año{" "}
            <svg className="ic" aria-hidden="true" viewBox="0 0 24 24">
              <path d="M12 3v17m-7-7 7 7 7-7" />
            </svg>
          </a>
        </div>
        <div id="billing" className="options" role="group" aria-label="Facturación">
          <button aria-pressed={!annual} onClick={() => setAnnual(false)}>
            Mensual
          </button>
          <button aria-pressed={annual} onClick={() => setAnnual(true)}>
            Anual · ahorras 2 meses
          </button>
        </div>
      </div>
      <div className="plans">
        {plans.map((item, i) => {
          const base = estimate(item, item.included, annual, false, false);
          const perUser = item.name === "Estratega";
          return (
            <article
              key={item.name}
              id={perUser ? "plan-estratega" : undefined}
              className={i === 1 ? "plan best" : "plan"}
            >
              <div className="cap">
                {icons[i]}
                <span>{item.caption}</span>
              </div>
              <h3>{item.name}</h3>
              <p>{item.summary}</p>
              <div className="amount">
                <b key={period}>{money(base.fee)}</b>
                <span>USD / {annual ? "año" : "mes"}</span>
              </div>
              <small>
                {perUser
                  ? money(base.fee / item.included) + " por usuario · mínimo " + item.included
                  : item.included + " usuarios incluidos"}
              </small>
              <button className="btn" data-demo={item.name} data-period={period}>
                Consultar {item.name}{" "}
                <svg className="ic" aria-hidden="true" viewBox="0 0 24 24">
                  <path d="M4 12h16m-7-7 7 7-7 7" />
                </svg>
              </button>
              <ul>
                {item.features.map((feature) => (
                  <li key={feature}>
                    <svg className="ic" aria-hidden="true" viewBox="0 0 24 24">
                      <path d="m4 12 5 5L20 6" />
                    </svg>
                    {feature}
                  </li>
                ))}
              </ul>
              <div className="setup">
                Implementación · pago único
                <b key={period}>
                  {perUser ? "Desde " : ""}
                  {money(base.setup)}
                </b>
                <span>{item.support}</span>
              </div>
            </article>
          );
        })}
      </div>
      <p className="note" id="rate">
        {annual
          ? "Los precios anuales incluyen dos meses de ahorro y el 50 % de descuento en la implementación base."
          : "Al contratar el año, pagas diez mensualidades y recibes 50 % de descuento en la implementación base."}
      </p>
      <section id="cotizador" className="quote" aria-labelledby="calcTitle">
        <div>
          <h3 id="calcTitle">¿Cuánto pagaría mi tienda?</h3>
          <p>Elige tu plan y ajusta el equipo para estimar el costo en dólares.</p>
          <div className="inputs">
            <label>
              Plan
              <select id="choice" value={index} onChange={(e) => setIndex(Number(e.target.value))}>
                {plans.map((item, i) => (
                  <option key={item.name} value={i}>
                    {item.name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Usuarios
              <span className="stepper">
                <button
                  id="minus"
                  onClick={() => setQty(String(Math.max(1, users - 1)))}
                  aria-label="Un usuario menos"
                >
                  −
                </button>
                <input
                  type="number"
                  min="1"
                  max="9999"
                  value={qty}
                  onChange={(e) => setQty(e.target.value)}
                  onBlur={() => setQty(String(users))}
                  aria-label="Usuarios"
                  id="qty"
                  inputMode="numeric"
                />
                <button
                  id="plus"
                  onClick={() => setQty(String(Math.min(9999, users + 1)))}
                  aria-label="Un usuario más"
                >
                  +
                </button>
              </span>
            </label>
          </div>
          <label className="addon">
            <input
              id="dual"
              type="checkbox"
              disabled={perUser}
              checked={perUser || dual}
              onChange={(e) => setDual(e.target.checked)}
            />
            Mayor y detal<span>{perUser ? "Incluido" : "+ $30 / mes"}</span>
          </label>
          <label className="addon">
            <input
              id="fin"
              type="checkbox"
              disabled={finIncluded}
              checked={finIncluded || financing}
              onChange={(e) => setFinancing(e.target.checked)}
            />
            Ventas a cuotas<span>{finIncluded ? "Incluidas" : "+ $45 / mes"}</span>
          </label>
          <p id="limits">
            {perUser
              ? "Se cobran " +
                seats +
                " usuarios. La implementación cubre hasta 10 y suma $50 por cada usuario adicional antes de descuentos."
              : (finIncluded
                  ? "Incluye 10 usuarios y análisis de ventas a cuotas."
                  : "Incluye 3 usuarios. El complemento de cuotas cubre depósitos y cobros sin análisis avanzado.") +
                " Cada usuario extra cuesta $8 al mes."}
          </p>
        </div>
        <div className="bill" aria-live="polite">
          <div className="between">
            <b id="quotePlan">Plan {plan.name}</b>
            <button className="switch" id="switch" onClick={() => setAnnual(!annual)}>
              Ver {annual ? "mensual" : "anual"}
            </button>
          </div>
          <div id="lines">
            <div className="between">
              <span>Suscripción {period}</span>
              <b>{money(fee)}</b>
            </div>
            <div className="between">
              <span>Implementación única</span>
              <b>{money(setup)}</b>
            </div>
            {extras.map(([label, cost]) => (
              <div key={label} className="between">
                <span>{label} / mes</span>
                <b>{money(cost)}</b>
              </div>
            ))}
          </div>
          <div id="total">
            <div className="between">
              <span>Primer año</span>
              <b key={period}>{money(firstYear)}</b>
            </div>
            <small>
              Incluye implementación y {annual ? "una anualidad" : "12 mensualidades"}
              {monthlyExtras ? ", más " + money(monthlyExtras) + " al mes en adicionales." : "."}
            </small>
          </div>
          <button
            className="btn"
            data-demo={plan.name}
            data-period={period}
            data-summary={summary}
            id="quoteContact"
          >
            Consultar este cálculo{" "}
            <svg className="ic" aria-hidden="true" viewBox="0 0 24 24">
              <path d="M4 12h16m-7-7 7 7-7 7" />
            </svg>
          </button>
        </div>
      </section>
      <details className="matrix">
        <summary>Comparar soporte, usuarios y complementos</summary>
        <div>
          <b>Soporte</b>
          <span data-name="Pulso">Correo en 48 h</span>
          <span data-name="Brújula">WhatsApp en 24 h</span>
          <span data-name="Estratega">WhatsApp VIP en 4 h</span>
        </div>
        <div>
          <b>Usuarios adicionales</b>
          <span data-name="Pulso">$8 al mes</span>
          <span data-name="Brújula">$8 al mes</span>
          <span data-name="Estratega">$55 al mes por usuario</span>
        </div>
        <div>
          <b>Razón social adicional</b>
          <span data-name="Pulso">$25 al mes</span>
          <span data-name="Brújula">$25 al mes</span>
          <span data-name="Estratega">$25 al mes</span>
        </div>
        <div>
          <b>Mayor y detal</b>
          <span data-name="Pulso">+ $30 al mes</span>
          <span data-name="Brújula">+ $30 al mes</span>
          <span data-name="Estratega">Incluido</span>
        </div>
        <div>
          <b>Ventas financiadas</b>
          <span data-name="Pulso">+ $45 al mes¹</span>
          <span data-name="Brújula">Incluidas</span>
          <span data-name="Estratega">Incluidas</span>
        </div>
        <div>
          <b>Consultas de IA</b>
          <span data-name="Pulso">Sin agente</span>
          <span data-name="Brújula">100 al mes por empresa</span>
          <span data-name="Estratega">200 al mes por usuario habilitado²</span>
        </div>
        <p>
          ¹ En Pulso, el complemento registra cuotas y depósitos sin análisis avanzado. <br />² Las consultas
          se comparten entre los usuarios habilitados, con un límite de 100 por usuario al día. En Estratega
          puedes sumar 1.000 consultas por $20 al mes.
        </p>
      </details>
    </section>
  );
}
