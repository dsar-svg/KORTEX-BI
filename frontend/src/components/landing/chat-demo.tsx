"use client";
import { Fragment, useEffect, useRef, useState, type ReactNode } from "react";
type Exchange = [string, ReactNode, [string, string, number][]?];
const chats: Exchange[][] = [
  [
    [
      "¿Qué canal me deja más margen?",
      <>
        <strong>El detal.</strong> Su margen bruto supera al del mayor en 11,3 puntos porcentuales.
      </>,
      [
        ["Al detal", "35,5 %", 88.75],
        ["Al mayor", "24,2 %", 60.5],
      ],
    ],
    [
      "¿Y por cuál vendí más?",
      <>
        <strong>Al mayor.</strong> Vendiste $112.840 por ese canal y $71.780 al detal. Son $41.060 más al
        mayor.
      </>,
    ],
    [
      "¿Cuánto gané en bruto por canal?",
      <>
        Al multiplicar las ventas por el margen de cada canal, la ganancia bruta estimada es de{" "}
        <strong>$27.307 al mayor</strong> y <strong>$25.482 al detal</strong>. El volumen de ventas compensa
        el menor margen del mayor.
      </>,
    ],
    [
      "¿Y cuál fue mi margen total?",
      <>
        La ganancia bruta suma unos <strong>$52.789</strong> sobre $184.620 en ventas. El margen conjunto es
        de <strong>28,6 %</strong>.
      </>,
    ],
  ],
  [
    [
      "¿Qué lleva más de 60 días sin venderse?",
      <>
        Estas tres referencias suman <strong>$42.480</strong> en inventario sin rotación.
      </>,
      [
        ["A-104", "96 días", 96],
        ["B-208", "78 días", 78],
        ["C-314", "64 días", 64],
      ],
    ],
    [
      "¿Cuál concentra más dinero?",
      <>
        <strong>La A-104, con $19.200.</strong> Representa el 45 % del capital inmovilizado en esas tres
        referencias.
      </>,
    ],
    [
      "¿Cuánto suman las otras dos?",
      <>
        Entre las dos suman <strong>$23.280</strong>. Hay $13.800 en la B-208 y $9.480 en la C-314.
      </>,
    ],
    [
      "¿Qué reviso antes de reponer?",
      <>
        Empezaría por la <strong>A-104</strong>. Lleva 96 días sin ventas. Revisa si hay pedidos pendientes y
        en qué almacén están las unidades antes de comprar más.
      </>,
    ],
  ],
  [
    [
      "¿Quiénes tienen los mayores saldos vencidos?",
      <>
        Los tres primeros clientes acumulan <strong>$18.980</strong> vencidos.
      </>,
      [
        ["Central Uno", "$8.200", 82],
        ["Grupo Norte", "$6.100", 61],
        ["C. Andina", "$4.680", 46.8],
      ],
    ],
    [
      "¿Quién tiene más días de atraso?",
      <>
        <strong>Central Uno lleva 92 días.</strong> Le siguen Grupo Norte con 76 y Comercial Andina con 63.
      </>,
    ],
    [
      "¿Cuánto lleva más de 75 días vencido?",
      <>
        Entre Central Uno y Grupo Norte suman <strong>$14.300</strong>. Representan el 75,3 % de la deuda de
        estos tres clientes.
      </>,
    ],
    [
      "Si paga Central Uno, ¿cuánto queda?",
      <>
        Si recibes los $8.200 de Central Uno, quedarían <strong>$10.780</strong> por cobrar entre Grupo Norte
        y Comercial Andina.
      </>,
    ],
  ],
];
export function ChatDemo() {
  const log = useRef<HTMLDivElement>(null);
  const [topic, setTopic] = useState(0);
  const [answered, setAnswered] = useState(2);
  const [waiting, setWaiting] = useState(false);
  const [live, setLive] = useState(false);
  const conversation = chats[topic];
  const next = conversation[answered];
  function start(index: number, animate: boolean) {
    setLive(animate);
    setTopic(index);
    setAnswered(animate ? 0 : 2);
    setWaiting(animate);
    if (log.current) log.current.scrollTop = 0;
  }
  function ask() {
    if (waiting) return;
    if (!next) {
      start((topic + 1) % chats.length, false);
      return;
    }
    setLive(true);
    setWaiting(true);
  }
  useEffect(() => {
    const node = log.current;
    if (!node) return;
    node.scrollTop = live ? node.scrollHeight : 0;
    if (!waiting) return;
    const timer = setTimeout(
      () => {
        setAnswered(answered + 1);
        setWaiting(answered + 1 < 2);
      },
      matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 610,
    );
    return () => clearTimeout(timer);
  }, [answered, topic, waiting, live]);
  return (
    <section className="demo pad" id="analisis">
      <div className="split wrap">
        <div>
          <h2>Pregúntale a tu negocio.</h2>
          <p>
            El Agente Estratega te explica las cifras en español. Elige un tema y envía la pregunta sugerida.
            Esta simulación usa datos ficticios de otro negocio.
          </p>
          <div id="questions" role="group" aria-label="Conversaciones de ejemplo">
            <button
              className="topic"
              aria-pressed={topic === 0}
              onClick={() => start(0, true)}
              aria-controls="transcript"
            >
              <svg className="ic" aria-hidden="true" viewBox="0 0 24 24">
                <path d="M3 20h18M6 16V9m6 7V4m6 12v-5" />
              </svg>
              <span data-short="Margen">Margen por canal</span>
              <svg className="ic" aria-hidden="true" viewBox="0 0 24 24">
                <path d="M4 12h16m-7-7 7 7-7 7" />
              </svg>
            </button>
            <button
              className="topic"
              aria-pressed={topic === 1}
              onClick={() => start(1, true)}
              aria-controls="transcript"
            >
              <svg className="ic" aria-hidden="true" viewBox="0 0 24 24">
                <path d="M3 7 12 2l9 5v10l-9 5-9-5ZM3 7l9 5 9-5m-9 5v10M7.5 4.5l9 5" />
              </svg>
              <span data-short="Inventario">Inventario sin rotación</span>
              <svg className="ic" aria-hidden="true" viewBox="0 0 24 24">
                <path d="M4 12h16m-7-7 7 7-7 7" />
              </svg>
            </button>
            <button
              className="topic"
              aria-pressed={topic === 2}
              onClick={() => start(2, true)}
              aria-controls="transcript"
            >
              <svg className="ic" aria-hidden="true" viewBox="0 0 24 24">
                <path d="M20 8V5c0-1-1-2-2-2L5 5C2 5 2 8 5 8h15c1 0 1 1 1 2v9c0 1-1 2-2 2H5c-1 0-2-1-2-2V7m18 6h-5v3h5" />
              </svg>
              <span data-short="Cobranza">Cuentas por cobrar</span>
              <svg className="ic" aria-hidden="true" viewBox="0 0 24 24">
                <path d="M4 12h16m-7-7 7 7-7 7" />
              </svg>
            </button>
          </div>
        </div>
        <div className="chat">
          <div className="chatHead">
            <div className="bot">
              <svg className="ic" aria-hidden="true" viewBox="0 0 24 24">
                <path d="M10 3C9 10 8 11 2 12c6 1 7 2 8 9 1-7 2-8 8-9-6-1-7-2-8-9Zm9-2v6m-3-3h6" />
              </svg>
            </div>
            <div>
              <h3>Agente Estratega</h3>
              <small>Chat de ejemplo · Datos ficticios</small>
            </div>
            <button
              id="again"
              onClick={() => start(topic, false)}
              aria-label="Reiniciar conversación"
              title="Reiniciar conversación"
            >
              <svg className="ic" aria-hidden="true" viewBox="0 0 24 24">
                <path d="M3 12a9 9 0 1 1 3 6.7M3 5v7h7" />
              </svg>
            </button>
          </div>
          <div
            id="transcript"
            ref={log}
            className={live ? "live" : ""}
            role="log"
            tabIndex={0}
            aria-label="Mensajes de ejemplo"
            aria-live="polite"
            aria-relevant="additions"
          >
            {conversation.slice(0, answered + (waiting ? 1 : 0)).map(([question, answer, chart], n) => (
              <Fragment key={question}>
                <div className="userMsg" role="group" aria-label="Tú">
                  {question}
                </div>
                <div className="agentMsg" role="group" aria-label="Agente Estratega">
                  <img src="/images/landing/marca.png" alt="" />
                  <div className="replyBody">
                    {n === answered ? (
                      <span className="dots" aria-label="Escribiendo">
                        <i />
                        <i />
                        <i />
                      </span>
                    ) : (
                      <>
                        <p>{answer}</p>
                        {chart && (
                          <div className="chatChart">
                            {chart.map(([label, value, width]) => (
                              <div className="chatBar" key={label}>
                                <span>{label}</span>
                                <div>
                                  <i style={{ width: width + "%" }} />
                                </div>
                                <b>{value}</b>
                              </div>
                            ))}
                          </div>
                        )}
                      </>
                    )}
                  </div>
                </div>
              </Fragment>
            ))}
          </div>
          <div className="chatFoot">
            <button id="ask" aria-disabled={waiting} onClick={ask}>
              <span>
                {waiting ? "Estratega está escribiendo…" : (next?.[0] ?? "Probar otra conversación")}
              </span>
              <i>
                {next ? (
                  <svg className="ic" aria-hidden="true" viewBox="0 0 24 24">
                    <path d="m3 3 18 9-18 9 3-9-3-9Zm3 9h14" />
                  </svg>
                ) : (
                  <svg className="ic" aria-hidden="true" viewBox="0 0 24 24">
                    <path d="M3 12a9 9 0 1 1 3 6.7M3 5v7h7" />
                  </svg>
                )}
              </i>
            </button>
          </div>
        </div>
      </div>
    </section>
  );
}
