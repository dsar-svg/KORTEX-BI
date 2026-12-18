import { BusinessPulse } from "./business-pulse";
import { ChatDemo } from "./chat-demo";
import { Plans } from "./plans";
import { LandingShell } from "./landing-shell";
import { reports, ops } from "./gallery-data";
import "./home.css";
function BrandArt() {
  return (
    <svg
      className="heroart"
      aria-hidden="true"
      viewBox="0 0 800 720"
      preserveAspectRatio="xMidYMid slice"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.25"
    >
      {Array.from({ length: 27 }, (_, i) => (
        <path
          key={i}
          opacity={0.9 - 0.022 * i}
          d={`M${670 - 17 * i} -45 ${120 - 13 * i} 332 Q${75 - 13 * i} 361 ${120 - 13 * i} 390 L${670 - 17 * i} 765`}
        />
      ))}
    </svg>
  );
}
function Header() {
  return (
    <header>
      <div className="wrap between">
        <a className="brand" href="#inicio">
          <img src="/images/landing/marca.png" alt="" />
          KÓRTEX
        </a>
        <nav className="links" id="nav">
          <a href="#que-es">Qué es KÓRTEX</a>
          <a href="#reportes">Reportes</a>
          <a href="#operacion">Operación</a>
          <a href="#analisis">Análisis con IA</a>
          <a href="#nosotros">Quiénes somos</a>
          <a href="#planes">Planes</a>
        </nav>
        <div className="actions">
          <a className="link" href="/login" target="_blank" rel="noopener">
            Ingresar{" "}
            <svg className="ic" aria-hidden="true" viewBox="0 0 24 24">
              <path d="M5 19 19 5M6 5h13v13" />
            </svg>
          </a>
          <button data-demo="" className="btn">
            Pedir demo{" "}
            <svg className="ic" aria-hidden="true" viewBox="0 0 24 24">
              <path d="M4 12h16m-7-7 7 7-7 7" />
            </svg>
          </button>
          <button className="menu" aria-expanded="false" aria-controls="nav" aria-label="Abrir menú">
            <svg className="ic" aria-hidden="true" viewBox="0 0 24 24">
              <path d="M3 6h18M3 12h18M3 18h18" />
            </svg>
          </button>
        </div>
      </div>
    </header>
  );
}

function Hero() {
  return (
    <section className="dark hero">
      <BrandArt />
      <div className="wrap">
        <div className="intro">
          <div className="introCopy">
            <h1>
              El resultado del mes
              <span>
                se decide
                <br />
                todos los días.
              </span>
            </h1>
            <p>
              Entre el dato y la decisión, el tiempo cuenta.{" "}
              <strong>
                KÓRTEX reúne ventas, costos y cobros en un solo ERP para que veas dónde se reduce tu margen y
                cuándo puede faltarte dinero en caja.
              </strong>
            </p>
          </div>
          <div className="actions">
            <button className="btn light" data-demo="">
              Pedir demo{" "}
              <svg className="ic" aria-hidden="true" viewBox="0 0 24 24">
                <path d="M4 12h16m-7-7 7 7-7 7" />
              </svg>
            </button>
            <a href="#reportes" className="link">
              Ver el panel{" "}
              <svg className="ic" aria-hidden="true" viewBox="0 0 24 24">
                <path d="M12 3v17m-7-7 7 7 7-7" />
              </svg>
            </a>
          </div>
        </div>
        <BusinessPulse />
      </div>
    </section>
  );
}
function Definition() {
  return (
    <section id="que-es" aria-labelledby="definition-title">
      <div className="wrap">
        <div className="meaning">
          <div>
            <h2 id="definition-title">¿Qué es KÓRTEX?</h2>
            <p>
              KÓRTEX es un <strong>sistema de gestión empresarial (ERP)</strong> que conecta la facturación,
              las compras, el inventario y las cuentas por cobrar y pagar.
            </p>
            <p>
              Cuando registras una venta, tu equipo puede ver en el mismo sistema qué salió del almacén,
              cuánto dinero entró en caja y cuánto falta por cobrar.
            </p>
            <a className="link" href="#reportes">
              Explorar reportes{" "}
              <svg className="ic" aria-hidden="true" viewBox="0 0 24 24">
                <path d="M12 3v17m-7-7 7 7 7-7" />
              </svg>
            </a>
          </div>
          <figure className="example">
            <figcaption>Una venta, tres respuestas</figcaption>
            <p>
              Tienes 12 unidades y vendes 3 por $120 en total. Cambia la inicial para ver cuánto queda por
              cobrar.
            </p>
            <div className="payment">
              <label htmlFor="paid">
                Inicial del cliente{" "}
                <output id="paidLabel" htmlFor="paid">
                  $50
                </output>
              </label>
              <input
                type="range"
                id="paid"
                min="0"
                max="120"
                step="5"
                defaultValue="50"
                aria-label="Inicial del cliente en dólares"
                aria-valuetext="50 dólares"
              />
            </div>
            <dl>
              <div>
                <dt>
                  <svg className="ic" aria-hidden="true" viewBox="0 0 24 24">
                    <path d="M3 7 12 2l9 5v10l-9 5-9-5ZM3 7l9 5 9-5m-9 5v10M7.5 4.5l9 5" />
                  </svg>
                  ¿Cuántas unidades quedan?
                </dt>
                <dd>9 unidades</dd>
              </div>
              <div>
                <dt>
                  <svg className="ic" aria-hidden="true" viewBox="0 0 24 24">
                    <path d="M20 8V5c0-1-1-2-2-2L5 5C2 5 2 8 5 8h15c1 0 1 1 1 2v9c0 1-1 2-2 2H5c-1 0-2-1-2-2V7m18 6h-5v3h5" />
                  </svg>
                  ¿Cuánto entró en caja?
                </dt>
                <dd id="received">$50</dd>
              </div>
              <div>
                <dt>
                  <svg className="ic" aria-hidden="true" viewBox="0 0 24 24">
                    <path d="M5 3h14v18l-3.5-2-3.5 2-3.5-2L5 21ZM9 8h6M9 12h4" />
                  </svg>
                  ¿Cuánto falta por cobrar?
                </dt>
                <dd id="remaining">$70</dd>
              </div>
            </dl>
          </figure>
        </div>
      </div>
    </section>
  );
}
function Reports() {
  return (
    <section id="reportes" aria-labelledby="reportTitle">
      <div className="wrap">
        <div className="rHead">
          <h2 id="reportTitle">KÓRTEX por dentro.</h2>
          <p>
            Explora seis reportes del sistema. Las capturas muestran la cuenta de demostración de Grupo
            Horizonte con datos ficticios.
          </p>
        </div>
        <div className="rTabs" role="group" aria-label="Elegir reporte">
          <button data-report="0" aria-controls="reportStory" aria-pressed="true">
            Pulso ejecutivo
          </button>
          <button data-report="1" aria-controls="reportStory" aria-pressed="false">
            Ventas
          </button>
          <button data-report="2" aria-controls="reportStory" aria-pressed="false">
            Inventario
          </button>
          <button data-report="3" aria-controls="reportStory" aria-pressed="false">
            Clientes
          </button>
          <button data-report="4" aria-controls="reportStory" aria-pressed="false">
            Finanzas
          </button>
          <button data-report="5" aria-controls="reportStory" aria-pressed="false">
            Proyección de caja
          </button>
        </div>
        <div className="rBody">
          <div className="rFrame">
            <button id="openShot" aria-label="Ampliar captura de Pulso ejecutivo" aria-haspopup="dialog">
              <img
                loading="lazy"
                decoding="async"
                data-pic="0"
                alt="Panel de Pulso Ejecutivo con cuatro indicadores, evolución de ingresos y costos y distribución por categoría."
                src="/images/landing/pulso.png"
              />
              <img
                loading="lazy"
                decoding="async"
                data-pic="1"
                alt="Reporte de Ventas y Rentabilidad con resultados por canal, vendedores y volumen frente a margen por línea."
                src="/images/landing/ventas.png"
                hidden
              />
              <img
                loading="lazy"
                decoding="async"
                data-pic="2"
                alt="Inventario y Rotación con cobertura, capital inmovilizado, antigüedad y sugerencias de compra."
                src="/images/landing/inventario.png"
                hidden
              />
              <img
                loading="lazy"
                decoding="async"
                data-pic="3"
                alt="Cartera de clientes con filtros, volumen de compras, margen, saldo pendiente y última compra."
                src="/images/landing/clientes.png"
                hidden
              />
              <img
                loading="lazy"
                decoding="async"
                data-pic="4"
                alt="Finanzas y Cartera con liquidez, saldo por cobrar, ciclo de caja, antigüedad y próximos vencimientos."
                src="/images/landing/finanzas.png"
                hidden
              />
              <img
                loading="lazy"
                decoding="async"
                data-pic="5"
                alt="Proyección semanal de caja de Suministros Horizonte a 30 días con saldo inicial, cierre previsto y curva de saldo."
                src="/images/landing/proyeccion.png"
                hidden
              />
            </button>
            <div className="rToolbar">
              <button id="expandShot">
                <svg className="ic" aria-hidden="true" viewBox="0 0 24 24">
                  <path d="M3 9V3h6M15 3h6v6M3 15v6h6m6 0h6v-6" />
                </svg>
                Ampliar captura
              </button>
              <div className="stepShots">
                <button className="previous" aria-label="Reporte anterior">
                  <svg className="ic" aria-hidden="true" viewBox="0 0 24 24">
                    <path d="M20 12H4m7-7-7 7 7 7" />
                  </svg>
                </button>
                <span className="index">1 / 6</span>
                <button className="next" aria-label="Reporte siguiente">
                  <svg className="ic" aria-hidden="true" viewBox="0 0 24 24">
                    <path d="M4 12h16m-7-7 7 7-7 7" />
                  </svg>
                </button>
              </div>
            </div>
          </div>
          <div id="reportStory" aria-live="polite" aria-atomic="true">
            <h3>{reports[0][2]}</h3>
            <p>{reports[0][3]}</p>
            <div>
              <strong>En la pantalla</strong>
              <p>{reports[0][4]}</p>
            </div>
            <div>
              <strong>Para decidir</strong>
              <p>{reports[0][5]}</p>
            </div>
          </div>
        </div>
        <div className="takeHome">
          <div>
            <h3>Descarga un reporte de ejemplo</h3>
            <p>Archivos exportados desde KÓRTEX con datos del 1 al 17 de diciembre de 2026.</p>
          </div>
          <div className="files">
            <div>
              <b>Inventario y rotación</b>
              <a
                href="/images/landing/Inventario-KORTEX-demo.pdf"
                download="Inventario-KORTEX-demo.pdf"
                aria-label="Descargar Inventario y rotación en PDF"
              >
                <svg className="ic" aria-hidden="true" viewBox="0 0 24 24">
                  <path d="M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5" />
                </svg>
                PDF
              </a>
              <a
                href="/images/landing/Inventario-KORTEX-demo.xlsx"
                download="Inventario-KORTEX-demo.xlsx"
                aria-label="Descargar Inventario y rotación en Excel"
              >
                <svg className="ic" aria-hidden="true" viewBox="0 0 24 24">
                  <path d="M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5" />
                </svg>
                Excel
              </a>
            </div>
            <div>
              <b>Pulso ejecutivo</b>
              <a
                href="/images/landing/Pulso-KORTEX-demo.xlsx"
                download="Pulso-KORTEX-demo.xlsx"
                aria-label="Descargar Pulso ejecutivo en Excel"
              >
                <svg className="ic" aria-hidden="true" viewBox="0 0 24 24">
                  <path d="M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5" />
                </svg>
                Excel
              </a>
            </div>
          </div>
        </div>
        <details className="reportInfo">
          <summary>¿Qué puedo filtrar y compartir con mi equipo?</summary>
          <p>
            En Pulso, Ventas, Inventario y Finanzas puedes filtrar por período, razón social y almacén. Si
            tienes mayor y detal, también puedes separar los canales. Exporta el informe en PDF para una
            reunión o abre el Excel para trabajar con las cifras.
          </p>
          <p>
            El Excel de Pulso incluye cinco hojas con ingresos, categorías, productos, cartera vencida y
            existencias críticas. Los reportes y el acceso a los márgenes dependen del plan y los permisos de
            cada usuario. <a href="#planes">Comparar planes</a>
          </p>
        </details>
      </div>
    </section>
  );
}
function Operations() {
  return (
    <section id="operacion" className="dark" aria-labelledby="opTitle">
      <div className="opIntro">
        <img
          loading="lazy"
          decoding="async"
          alt="Revisión del despacho de mercancía"
          src="/images/landing/despacho.jpg"
        />
        <div className="wrap">
          <h2 id="opTitle">La operación diaria de tu negocio.</h2>
          <p>Mira cómo registrar ventas, compras y pagos en KÓRTEX con datos de ejemplo.</p>
        </div>
      </div>
      <div className="wrap opMain">
        <div className="opMenu" role="group" aria-label="Elegir operación">
          <button data-op="0" aria-controls="opStory" aria-pressed="true">
            <span>01</span>
            <b>Venta rápida</b>
            <small>Venta</small>
            <svg className="ic" aria-hidden="true" viewBox="0 0 24 24">
              <path d="M4 12h16m-7-7 7 7-7 7" />
            </svg>
          </button>
          <button data-op="1" aria-controls="opStory" aria-pressed="false">
            <span>02</span>
            <b>Compra a crédito</b>
            <small>Compra</small>
            <svg className="ic" aria-hidden="true" viewBox="0 0 24 24">
              <path d="M4 12h16m-7-7 7 7-7 7" />
            </svg>
          </button>
          <button data-op="2" aria-controls="opStory" aria-pressed="false">
            <span>03</span>
            <b>Pago a proveedor</b>
            <small>Pago</small>
            <svg className="ic" aria-hidden="true" viewBox="0 0 24 24">
              <path d="M4 12h16m-7-7 7 7-7 7" />
            </svg>
          </button>
        </div>
        <div className="rFrame">
          <button id="openOp" aria-haspopup="dialog" aria-label="Ampliar captura de venta rápida">
            <img
              loading="lazy"
              decoding="async"
              data-operation="0"
              alt="Venta por $116 con Pago Móvil seleccionado y el monto en bolívares calculado."
              src="/images/landing/venta.png"
            />
            <img
              loading="lazy"
              decoding="async"
              data-operation="1"
              alt="Nueva compra a crédito con dos productos, subtotal de $700, IVA de $112 y total de $812."
              src="/images/landing/compra.png"
              hidden
            />
            <img
              loading="lazy"
              decoding="async"
              data-operation="2"
              alt="Registro de una transferencia en bolívares y selección de la compra COM-00279 para abonar $406 de los $812 pendientes."
              src="/images/landing/pago.png"
              hidden
            />
            <span id="miniMarks" aria-hidden="true"></span>
          </button>
          <div className="rToolbar">
            <button id="expandOp">
              <svg className="ic" aria-hidden="true" viewBox="0 0 24 24">
                <path d="M3 9V3h6M15 3h6v6M3 15v6h6m6 0h6v-6" />
              </svg>
              Ver guía paso a paso
            </button>
            <div className="stepShots">
              <button className="previous" aria-label="Ejemplo anterior">
                <svg className="ic" aria-hidden="true" viewBox="0 0 24 24">
                  <path d="M20 12H4m7-7-7 7 7 7" />
                </svg>
              </button>
              <span className="index">1 / 3</span>
              <button className="next" aria-label="Ejemplo siguiente">
                <svg className="ic" aria-hidden="true" viewBox="0 0 24 24">
                  <path d="M4 12h16m-7-7 7 7-7 7" />
                </svg>
              </button>
            </div>
          </div>
        </div>

        <div id="opStory" aria-live="polite" aria-atomic="true">
          <h3>{ops[0][3]}</h3>
          <p>{ops[0][4]}</p>
          <button id="focusOp" aria-haspopup="dialog">
            <svg className="ic" aria-hidden="true" viewBox="0 0 24 24">
              <path d="M3 10a7 7 0 1 0 14 0 7 7 0 1 0-14 0Zm12 5 6 6M7 10h6m-3-3v6" />
            </svg>
            <span>{ops[0][5]}</span>
          </button>
        </div>
      </div>
    </section>
  );
}

function About() {
  return (
    <section className="about" id="nosotros">
      <div className="wrap split">
        <div>
          <h2>¿Quiénes somos?</h2>
          <p>
            Somos el equipo que desarrolla e implementa <strong>KÓRTEX</strong> para empresas en Venezuela.
          </p>
          <p>
            Una empresa puede registrar cada operación a tiempo y aun así enterarse tarde de lo que está
            pasando. Cuando detectar una caída en el margen exige recorrer varios módulos y cruzar reportes,
            es fácil seguir vendiendo al mismo precio durante semanas.
          </p>
          <p>
            Por eso creamos un ERP que parte de las preguntas que necesitas responder cada día. Tu equipo
            registra las operaciones en pantallas sencillas y tú puedes comparar ventas, márgenes y
            existencias de un vistazo.
          </p>
          <blockquote className="principio">
            El valor de la información está en recibirla <em>cuando todavía puedes actuar.</em>
          </blockquote>
          <a className="link" href="#arranque">
            Conoce el proceso de implementación{" "}
            <svg className="ic" aria-hidden="true" viewBox="0 0 24 24">
              <path d="M12 3v17m-7-7 7 7 7-7" />
            </svg>
          </a>
        </div>
        <svg viewBox="0 0 600 435" className="signature" aria-hidden="true" fill="none">
          <defs>
            <pattern id="mesh" width="16" height="16" patternUnits="userSpaceOnUse">
              <circle cx="2" cy="2" r="1" fill="#7bdcca" opacity=".3" />
            </pattern>
            <radialGradient id="fade">
              <stop offset=".54" stopColor="white" />
              <stop offset="1" stopColor="black" />
            </radialGradient>
            <mask id="fadeGrid">
              <ellipse cx="300" cy="220" rx="324" ry="216" fill="url(#fade)" />
            </mask>
            <pattern
              id="hatch"
              width="6"
              height="6"
              patternUnits="userSpaceOnUse"
              patternTransform="rotate(30)"
            >
              <path d="M0 0V6" stroke="#b1efe0" strokeWidth="1.5" />
            </pattern>
            <path id="side" d="M164 295V139L300 60 436 139 262 239V151L226 172V259Z" />
            <path id="base" d="M164 295 226 259 262 280V239L357 294 300 327V374Z" />
            <path id="wedge" d="M436 139V313L307 239 361 208 383 220V170Z" />
          </defs>
          <path d="M0 0H600V435H0Z" fill="url(#mesh)" mask="url(#fadeGrid)" />
          <g stroke="#52968f" strokeWidth=".8" opacity=".62">
            <path
              d="M164 32V377M436 32V377M300 12V421M50 229H558M97 99H504M97 347H504"
              strokeDasharray="4 6"
            />
            <path d="m80 101 437 252M80 353 517 101M76 189 379 14M76 262l303 175M221 14l303 175M221 437l303-175" />
            <circle cx="300" cy="226" r="157" />
            <circle cx="300" cy="226" r="192" strokeDasharray="2 8" />
          </g>
          <g strokeLinejoin="round" strokeWidth="1.6">
            <g transform="translate(-9 -19)">
              <use href="#side" y="12" fill="#164858" stroke="#508c9c" />
              <use href="#side" fill="#22709b" stroke="#82c5eb" />
              <path d="M164 295V307M226 259V271M262 239V251M436 139V151" stroke="#8bd4f8" />
            </g>
            <g transform="translate(-9 5)">
              <use href="#base" y="12" fill="#13675f" stroke="#50cbaa" />
              <use href="#base" fill="#68e7c8" stroke="#b1ffe7" />
              <path d="M164 295V307M300 374V386M357 294V306" stroke="#b1ffe7" />
            </g>
            <g transform="translate(18 -7)">
              <use href="#wedge" y="12" stroke="#5b9593" fill="#16374d" />
              <use href="#wedge" fill="#0b2c40" stroke="#b0e9df" />
              <use href="#wedge" fill="url(#hatch)" />
            </g>
          </g>
          <g stroke="#99cfcc" strokeWidth="1.35">
            <path d="M230 127 179 75H60M408 238l46-46h113M241 320l-52 52H44" />
            <g fill="#0b2038">
              <circle cx="230" cy="127" r="5" />
              <circle cx="408" cy="238" r="5" />
              <circle cx="241" cy="320" r="5" />
            </g>
          </g>
          <g fill="#dbf5f0" fontFamily="'Inter Variable',sans-serif" fontSize="16" fontWeight="580">
            <text x="60" y="63">
              Desarrollo
            </text>
            <text x="566" textAnchor="end" y="180">
              Análisis
            </text>
            <text x="44" y="360">
              Implementación
            </text>
          </g>
        </svg>
      </div>
    </section>
  );
}
function Setup() {
  return (
    <section className="wrap start" id="arranque">
      <h2>Así ponemos en marcha tu sistema.</h2>
      <div>
        <div>
          <span>01</span>
          <h3>Configuramos contigo</h3>
          <p>Revisamos cómo vendes y preparamos tus almacenes, cuentas de caja, bancos y tasas.</p>
        </div>
        <div>
          <span>02</span>
          <h3>Migramos tus datos</h3>
          <p>
            Organizamos los productos, existencias, clientes y saldos en una plantilla de Excel para cargarlos
            en KÓRTEX.
          </p>
        </div>
        <div>
          <span>03</span>
          <h3>Capacitamos a tu equipo</h3>
          <p>
            Practicamos ventas, cobros y cierres. Según tu plan, tendrás de dos a seis sesiones y
            acompañamiento después del arranque.
          </p>
        </div>
      </div>
    </section>
  );
}

function Questions() {
  return (
    <section className="wrap pad split faq" id="preguntas">
      <div>
        <h2>Preguntas frecuentes</h2>
        <p>Resuelve tus dudas sobre la puesta en marcha, los planes y la demo.</p>
      </div>
      <div>
        <details>
          <summary>¿Puedo empezar si llevo mi negocio en Excel?</summary>
          <p>
            Sí. Durante la implementación organizamos productos, existencias, clientes y saldos con una
            plantilla de Excel. También configuramos tu empresa y capacitamos al equipo según el plan.
          </p>
        </details>
        <details>
          <summary>¿Puedo vender al mayor y al detal?</summary>
          <p>
            Sí. Estratega incluye los dos canales. En Pulso y Brújula puedes agregar el complemento Mayor y
            detal por $30 al mes, con listas de precios y comparación de márgenes.
          </p>
        </details>
        <details>
          <summary>¿Cómo se manejan las ventas con Cashea?</summary>
          <p>
            Puedes revisar cuotas, comisiones y depósitos. Brújula y Estratega incluyen el análisis de ventas
            financiadas. Pulso permite agregar el registro de cuotas y depósitos por $45 al mes, sin el
            análisis avanzado.
          </p>
        </details>
        <details>
          <summary>¿Qué pasa si crece mi equipo?</summary>
          <p>
            En Pulso y Brújula cada usuario adicional cuesta $8 al mes. Estratega se cobra por usuario desde
            ocho. Su implementación base cubre hasta diez usuarios y suma $50 por cada usuario adicional.
          </p>
        </details>
        <details>
          <summary>¿Qué veré en la demo?</summary>
          <p>
            Puedes pedir que recorramos una venta desde la factura hasta el cobro, comparar los canales de tu
            tienda o revisar cómo detectar inventario sin rotación. Coordinamos la fecha por WhatsApp.
          </p>
        </details>
      </div>
    </section>
  );
}
function Closing() {
  return (
    <section className="dark closing">
      <BrandArt />
      <div className="wrap">
        <h2>Trae una venta de tu negocio.</h2>
        <p>Te mostramos cuándo entra el dinero y cuánto te queda para reponer.</p>
        <button className="btn light" data-demo="">
          Pedir demo por WhatsApp{" "}
          <svg className="ic" aria-hidden="true" viewBox="0 0 24 24">
            <path d="M4 12h16m-7-7 7 7-7 7" />
          </svg>
        </button>
      </div>
    </section>
  );
}

function Footer() {
  return (
    <footer>
      <div className="wrap">
        <div className="between">
          <a className="brand" href="#inicio">
            <img src="/images/landing/marca.png" alt="" />
            KÓRTEX
          </a>
          <nav className="links">
            <a href="#que-es">Qué es KÓRTEX</a>
            <a href="#reportes">Reportes</a>
            <a href="#operacion">Operación</a>
            <a href="#analisis">Análisis con IA</a>
            <a href="#nosotros">Quiénes somos</a>
            <a href="#planes">Planes</a>
            <a href="#preguntas">Preguntas</a>
            <a href="/login" target="_blank" rel="noopener">
              Portal de clientes{" "}
              <svg className="ic" aria-hidden="true" viewBox="0 0 24 24">
                <path d="M5 19 19 5M6 5h13v13" />
              </svg>
            </a>
          </nav>
        </div>
        <div className="between fine">
          <small>
            © {new Date().getFullYear()} KÓRTEX ·{" "}
            <a
              href="https://www.pexels.com/photo/woman-checking-the-boxes-5025664/"
              target="_blank"
              rel="noopener"
            >
              Foto de Artem Podrez en Pexels
            </a>
          </small>
          <small className="row">
            <a href="/legal/privacidad" target="_blank" rel="noopener">
              Privacidad
            </a>
            <a href="/legal/terminos" target="_blank" rel="noopener">
              Términos de uso
            </a>
          </small>
        </div>
      </div>
    </footer>
  );
}

function ImageViewer() {
  return (
    <dialog id="viewer" aria-labelledby="shotTitle">
      <div className="vTools">
        <div>
          <h3 id="shotTitle"></h3>
          <small>Grupo Horizonte · Datos ficticios</small>
        </div>
        <div className="stepShots">
          <button className="previous" aria-label="Imagen anterior">
            <svg className="ic" aria-hidden="true" viewBox="0 0 24 24">
              <path d="M20 12H4m7-7-7 7 7 7" />
            </svg>
          </button>
          <span className="index">1 / 6</span>
          <button className="next" aria-label="Imagen siguiente">
            <svg className="ic" aria-hidden="true" viewBox="0 0 24 24">
              <path d="M4 12h16m-7-7 7 7-7 7" />
            </svg>
          </button>
        </div>
        <button id="guideSwitch" aria-controls="guide" aria-pressed="false" hidden>
          <svg className="ic" aria-hidden="true" viewBox="0 0 24 24">
            <path d="M4 4h6l2 2 2-2h6v15h-6l-2 1-2-1H4zM12 6v14" />
          </svg>
          Guía
        </button>
        <button id="zoomShot" aria-pressed="false">
          <svg className="ic" aria-hidden="true" viewBox="0 0 24 24">
            <path d="M3 10a7 7 0 1 0 14 0 7 7 0 1 0-14 0Zm12 5 6 6M7 10h6m-3-3v6" />
          </svg>
          <span>Acercar</span>
        </button>
        <button id="exitShot" aria-label="Cerrar captura">
          <svg className="ic" aria-hidden="true" viewBox="0 0 24 24">
            <path d="m5 5 14 14M5 19 19 5" />
          </svg>
        </button>
      </div>
      <div className="rCanvas" tabIndex={0} aria-label="Vista ampliada de la captura">
        <img alt="" />
      </div>
      <section id="guide" aria-label="Guía de la operación" hidden>
        <div className="gOverview">
          <div className="gScreen">
            <img alt="" />
            <div className="gMarks"></div>
          </div>
          <div id="gNotes"></div>
        </div>
        <div className="gDetail">
          <div className="gCopy" aria-live="polite" aria-atomic="true">
            <small></small>
            <h4></h4>
            <p></p>
          </div>
          <div className="gCrop">
            <img alt="" />
          </div>
          <div className="gActions">
            <button id="gBack" aria-label="Paso anterior">
              ←
            </button>
            <button id="gOverviewBtn">Ver todos los pasos</button>
            <button id="gNext">
              Siguiente <span aria-hidden="true">→</span>
            </button>
          </div>
        </div>
        <div className="gHint">
          <svg className="ic" aria-hidden="true" viewBox="0 0 24 24">
            <path d="M3 10a7 7 0 1 0 14 0 7 7 0 1 0-14 0Zm12 5 6 6M7 10h6m-3-3v6" />
          </svg>
          Selecciona un paso para verlo de cerca
        </div>
      </section>
    </dialog>
  );
}
export function LandingPage() {
  return (
    <LandingShell>
      <a className="skipLanding" href="#contenido">
        Saltar al contenido
      </a>
      <Header />
      <main id="contenido">
        <Hero />
        <Definition />
        <Reports />
        <Operations />
        <ChatDemo />
        <About />
        <Setup />
        <Plans />
        <Questions />
        <Closing />
      </main>
      <Footer />
      <ImageViewer />
    </LandingShell>
  );
}
