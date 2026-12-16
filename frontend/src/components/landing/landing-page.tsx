"use client";

import Image from "next/image";
import Link from "next/link";
import { useRef, useState, type FormEvent, type ReactNode, type RefObject } from "react";
import { MotionConfig, motion } from "framer-motion";
import { SolarIcon } from "@/components/ui/solar-icon";
import { slogan } from "@/components/layout/kortex-logo";
import { priceUSD } from "@/lib/pricing";
import { comparisons, modules, navigation, plans, setup, whatsappBusiness } from "./landing-data";
import { AgentPreview, AnimatedNumber, DashboardPreview, ModulePreview, Segmented, reveal, stagger } from "./landing-previews";
import { CashDemo } from "./cash-demo";
import { PresentationVideo } from "./presentation-video";
import styles from "./landing.module.css";

const billingOptions = [
  { value: "monthly", label: "Facturación Mensual" },
  { value: "annual", label: <>Facturación Anual <span>Ahorra 2 meses</span></> },
] as const;
type Billing = (typeof billingOptions)[number]["value"];

function BrandMark() {
  return (
    <span className={styles.mark} aria-hidden="true">
      <Image src="/images/kortex-logo.png" alt="" width={72} height={72} />
    </span>
  );
}

function BrandLink() {
  return <a href="#inicio" className={styles.brand} aria-label="KÓRTEX, inicio"><BrandMark /><span>KÓRTEX</span></a>;
}

function DemoButton({ children, onClick, tone = "primary", calendar = false }: {
  children: ReactNode; onClick: () => void; tone?: "primary" | "outline" | "inverse"; calendar?: boolean;
}) {
  return (
    <motion.button
      type="button"
      className={`${styles.button} ${styles[tone]}`}
      onClick={onClick}
      whileHover={{ y: -2 }}
      whileTap={{ scale: 0.98 }}
    >
      {calendar && <SolarIcon name="calendar" size={17} />}
      {children}
      {!calendar && <SolarIcon name="arrow-right" size={18} />}
    </motion.button>
  );
}

function Header({ onDemo }: { onDemo: () => void }) {
  const [menuOpen, setMenuOpen] = useState(false);

  return (
    <header className={styles.header}>
      <div className={`${styles.navShell} backdrop-blur-md`}>
        <BrandLink />
        <nav aria-label="Navegación principal" className={styles.desktopNav}>
          {navigation.map(({ href, label }) => <a key={href} href={href}>{label}</a>)}
        </nav>
        <div className={styles.headerActions}>
          <a className={styles.loginLink} href="/login">Iniciar Sesión</a>
          <DemoButton onClick={onDemo} calendar>Agendar Demo</DemoButton>
          <button className={styles.menuToggle} type="button" aria-expanded={menuOpen} aria-controls="mobile-nav"
            aria-label={menuOpen ? "Cerrar menú" : "Abrir menú"} onClick={() => setMenuOpen(!menuOpen)}>
            <SolarIcon name={menuOpen ? "close-circle" : "hamburger-menu"} size={22} />
          </button>
        </div>
        {menuOpen && (
          <nav id="mobile-nav" className={styles.mobileNav} aria-label="Navegación móvil">
            {navigation.map(({ href, label }) => <a key={href} href={href} onClick={() => setMenuOpen(false)}>{label}<SolarIcon name="arrow-right" size={16} /></a>)}
            <a href="/login" onClick={() => setMenuOpen(false)}>Iniciar Sesión <SolarIcon name="arrow-right" size={16} /></a>
          </nav>
        )}
      </div>
    </header>
  );
}

function DemoDialog({ dialog, plan }: { dialog: RefObject<HTMLDialogElement | null>; plan: string | null }) {
  const [destination, setDestination] = useState("");

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const name = String(data.get("name")).trim();
    const company = String(data.get("company")).trim();
    const erp = String(data.get("erp"));
    const phone = String(data.get("phone")).trim();

    const requiredText = [
      ["name", name, "Escribe tu nombre."],
      ["company", company, "Escribe el nombre de tu empresa."],
      ["phone", phone.replace(/\D/g, ""), "Ingresa un teléfono con código de país (7 a 15 dígitos)."],
    ] as const;
    for (const [field, value, error] of requiredText) {
      const input = form.elements.namedItem(field) as HTMLInputElement;
      const isValid = field === "phone" ? /^[+\d\s().-]+$/.test(phone) && /^\d{7,15}$/.test(value) : value.length > 0;
      if (isValid) continue;
      input.setCustomValidity(error);
      input.reportValidity();
      return;
    }

    const message = [
      "Hola, KÓRTEX. Quiero agendar una demo en vivo.",
      "",
      `Nombre: ${name}`,
      `Empresa: ${company}`,
      `ERP actual: ${erp}`,
      `Teléfono WhatsApp: ${phone}`,
      ...(plan ? [`Plan de interés: ${plan}`] : []),
    ].join("\n");
    const url = `https://wa.me/${whatsappBusiness}?text=${encodeURIComponent(message)}`;
    setDestination(url);
    window.open(url, "_blank", "noopener,noreferrer");
  }

  return (
    <dialog ref={dialog} className={styles.dialog} aria-labelledby="demo-title" aria-describedby="demo-description"
      onClick={(event) => { if (event.target === event.currentTarget) dialog.current?.close(); }}
      onClose={() => setDestination("")}>
      <div className={styles.dialogInner}>
        <button type="button" className={styles.dialogClose} aria-label="Cerrar formulario" onClick={() => dialog.current?.close()}>
          <SolarIcon name="close-circle" size={25} />
        </button>
        <div className={styles.moduleIcon}><SolarIcon name="calendar" size={24} /></div>
        <h2 id="demo-title">Agenda tu demo en vivo</h2>
        <p id="demo-description">{plan ? `Conversemos sobre el Plan ${plan} y la conexión con tu ERP.` : "Cuéntanos qué ERP usas y coordinamos una demostración para tu empresa."}</p>
        <form onSubmit={submit} onChange={(event) => {
          if (event.target instanceof HTMLInputElement) event.target.setCustomValidity("");
          setDestination("");
        }}>
          <label>Nombre<input name="name" autoComplete="name" placeholder="Tu nombre" maxLength={80} required autoFocus /></label>
          <label>Empresa<input name="company" autoComplete="organization" placeholder="Nombre de la empresa" maxLength={100} required /></label>
          <div className={styles.dialogField}>
            <label htmlFor="demo-erp">ERP actual</label>
            <select id="demo-erp" name="erp" defaultValue="" required>
              <option value="" disabled>Selecciona tu ERP</option>
              <option>Odoo</option><option>Profit Plus</option><option>Saint</option><option>Otro</option>
            </select>
          </div>
          <label>Teléfono WhatsApp<input name="phone" type="tel" autoComplete="tel" placeholder="+58 412 123 4567" maxLength={25} required /></label>
          <button className={`${styles.button} ${styles.primary}`} type="submit"><SolarIcon name="chat-round-dots" size={20} /> Continuar a WhatsApp</button>
          <p>Confirma el envío del mensaje en WhatsApp. <Link href="/legal/privacidad">Privacidad</Link></p>
          {destination && <a className={styles.whatsappFallback} href={destination} target="_blank" rel="noreferrer">Volver a abrir el mensaje en WhatsApp <SolarIcon name="arrow-right-up" size={14} /></a>}
        </form>
      </div>
    </dialog>
  );
}

export function LandingPage() {
  const dialog = useRef<HTMLDialogElement>(null);
  const [plan, setPlan] = useState<string | null>(null);
  const [billing, setBilling] = useState<Billing>("monthly");
  const annual = billing === "annual";

  function openDemo(selectedPlan: string | null = null) {
    setPlan(selectedPlan);
    dialog.current?.showModal();
  }

  return (
    <MotionConfig reducedMotion="user">
      <div id="inicio" className={styles.landing}>
        <a className={styles.skip} href="#contenido">Ir al contenido</a>
        <Header onDemo={() => openDemo()} />
        <main id="contenido">
          <section className={styles.hero} aria-labelledby="hero-title">
            <div className={`${styles.container} ${styles.heroLayout}`}>
              <motion.div className={styles.heroCopy} variants={stagger} initial="initial" animate="shown">
                <motion.p className={styles.compatibilityBadge} variants={reveal}><SolarIcon name="database" size={17} /> Compatible con Odoo 17, Profit Plus y ERPs SQL</motion.p>
                <motion.h1 id="hero-title" variants={reveal}>El centro de mando financiero y operativo <span>de tu ERP.</span></motion.h1>
                <motion.p className={styles.heroDescription} variants={reveal}>Desde una pyme de una sola sede hasta una empresa con varias sucursales. Consulta ventas, márgenes por canal, inventario parado y cobranza con una conexión de solo lectura a tu ERP.</motion.p>
                <motion.div className={styles.heroActions} variants={reveal}>
                  <DemoButton onClick={() => openDemo()}>Solicitar Demo en Vivo</DemoButton>
                  <PresentationVideo />
                  <a className={styles.textLink} href="#ventas-financiadas">Ver cuándo cobras <SolarIcon name="alt-arrow-down" size={18} /></a>
                </motion.div>
              </motion.div>
              <motion.div className={styles.heroPreview} variants={reveal} initial="initial" animate="shown">
                <DashboardPreview mark={<BrandMark />} />
              </motion.div>
            </div>
          </section>

          <section className={styles.trust} aria-label="Compatibilidad y seguridad">
            <div className={`${styles.container} ${styles.trustInner}`}>
              <div className={styles.erpList} aria-label="Ecosistema compatible">
                <span className={styles.erpLabel}>Ecosistema compatible</span>
                <ul>
                  <li><strong>odoo</strong><small>17 / 18</small></li>
                  <li><strong>Profit <span>Plus</span></strong></li>
                  <li><strong>Saint</strong></li>
                  <li><strong>Galac</strong></li>
                  <li><SolarIcon name="database" size={22} /><strong>Bases SQL</strong></li>
                </ul>
              </div>
              <div className={styles.trustSecurity}><SolarIcon name="shield-check" size={19} /> <span>Conexión 100% de solo lectura</span><span>Cifrado AES-256</span><span>Sin alterar tu operación actual</span></div>
            </div>
          </section>

          <section id="como-funciona" className={styles.section} aria-labelledby="compare-title">
            <div className={styles.container}>
              <div className={styles.sectionHeading}>
                <h2 id="compare-title">Antes y después de KÓRTEX</h2>
                <p>Tu ERP ya tiene los datos. Así cambia tu forma de consultarlos y actuar sobre ellos.</p>
              </div>
              <motion.div className={styles.comparisons} variants={stagger} initial="initial" whileInView="shown" viewport={{ once: true }}>
                {([{ title: "El caos del Excel", icon: "archive" }, { title: "Claridad con KÓRTEX", icon: "stars" }] as const).map(({ title, icon }, index) => (
                  <motion.div key={title} className={styles.comparison} variants={reveal}>
                    <h3><SolarIcon name={icon} size={25} />{title}</h3>
                    <ul>{comparisons.map((pair) => <li key={pair[index]}><SolarIcon name={index === 0 ? "close-circle" : "check-circle"} size={19} />{pair[index]}</li>)}</ul>
                  </motion.div>
                ))}
              </motion.div>
            </div>
          </section>

          <section id="modulos" className={`${styles.section} ${styles.modulesSection}`} aria-labelledby="modules-title">
            <div className={styles.container}>
              <div className={styles.sectionHeading}>
                <h2 id="modules-title">Cinco módulos para dirigir tu operación</h2>
                <p>Revisa qué vende, cuánto deja y dónde se está quedando tu capital.</p>
              </div>
              <motion.div className={styles.modules} variants={stagger} initial="initial" whileInView="shown" viewport={{ once: true, amount: "some" }}>
                {modules.map(({ id, icon, name, text }) => (
                  <motion.article key={id} className={styles.module} data-module={id} variants={reveal} whileHover={{ y: -4 }}>
                    <span className={styles.moduleIcon}><SolarIcon name={icon} size={24} /></span>
                    <h3>{name}</h3><p>{text}</p>
                    <ModulePreview id={id} />
                  </motion.article>
                ))}
              </motion.div>
            </div>
          </section>

          <CashDemo onDemo={() => openDemo("Piloto de ventas financiadas")} />

          <section id="agente-ia" className={`${styles.section} ${styles.agentSection}`} aria-labelledby="agent-title">
            <div className={`${styles.container} ${styles.agentLayout}`}>
              <motion.div variants={stagger} initial="initial" whileInView="shown" viewport={{ once: true }} className={styles.agentCopy}>
                <motion.h2 id="agent-title" variants={reveal}>Agente Estratega</motion.h2>
                <motion.p variants={reveal}>Con el Plan Estratega puedes conversar con los datos de tu ERP en español natural. Pregunta por inventario, márgenes o cobranza y recibe análisis con tablas y reportes listos para Excel.</motion.p>
                <motion.a className={styles.textLink} href="#plan-estratega" variants={reveal}>Ver Plan Estratega <SolarIcon name="arrow-right" size={19} /></motion.a>
              </motion.div>
              <AgentPreview />
            </div>
          </section>

          <section id="planes" className={styles.section} aria-labelledby="plans-title">
            <div className={styles.container}>
              <div className={`${styles.sectionHeading} ${styles.pricingHeading}`}>
                <h2 id="plans-title">Planes de KÓRTEX ERP</h2>
                <p>Empieza con una razón social y suma módulos, usuarios y sedes según crezca tu operación.</p>
                <Segmented<Billing> label="Frecuencia de facturación" items={[...billingOptions]} value={billing} onChange={setBilling} layoutId="billing" />
              </div>
              <motion.div className={styles.plans} variants={stagger} initial="initial" whileInView="shown" viewport={{ once: true }}>
                {plans.map(({ name, monthly, annual: yearly, description, icon, features, featured }) => {
                  const amount = annual ? yearly : monthly;
                  return (
                    <motion.article key={name} id={name === "Estratega" ? "plan-estratega" : undefined}
                      className={styles.plan} data-featured={featured || undefined} variants={reveal} whileHover={{ y: -4 }}>
                      <div className={styles.planTop}>
                        <span className={styles.moduleIcon}><SolarIcon name={icon} size={23} /></span>
                        {featured && <span className={styles.planBadge}>Más Popular</span>}
                      </div>
                      <h3>Plan {name}</h3><p>{description}</p>
                      <div className={styles.planPrice} aria-live="polite">
                        <strong><span className="sr-only">{priceUSD(amount)}</span><AnimatedNumber value={amount} /></strong>
                        <span>USD / {annual ? "año" : "mes"}</span>
                      </div>
                      {name === "Estratega" && <p>{annual ? "$550 al año" : "$55 al mes"} por usuario · mínimo 8 usuarios</p>}
                      <DemoButton onClick={() => openDemo(name)} tone={featured ? "primary" : "outline"}>Consultar {name}</DemoButton>
                      <ul>{features.map((feature) => (
                        <li key={feature}>
                          <SolarIcon name="check-circle" size={17} />
                          <span>{feature}</span>
                        </li>
                      ))}</ul>
                      {name === "Estratega" && <a className={styles.textLink} href="#ventas-financiadas">
                        Ver el piloto de ventas financiadas <SolarIcon name="arrow-right" size={16} />
                      </a>}
                    </motion.article>
                  );
                })}
              </motion.div>
              <div className={styles.setup}>
                <div className={styles.setupTitle}><SolarIcon name="add-circle" size={26} /><div>
                  <h3>Complementos mensuales</h3>
                  <p>Brújula y Estratega incluyen ventas financiadas con análisis. Estratega también incluye mayor y detal y se cobra por usuario.</p>
                </div></div>
                <dl>
                  <div><dt>Usuario extra en Pulso o Brújula</dt><dd>$8</dd></div>
                  <div><dt>Razón social adicional</dt><dd>$25</dd></div>
                  <div><dt>Mayor y detal</dt><dd>$30</dd></div>
                  <div><dt>Cuotas y depósitos en Pulso</dt><dd>$45</dd></div>
                </dl>
              </div>
              <div className={styles.setup}>
                <div className={styles.setupTitle}><SolarIcon name="settings" size={26} /><div><h3>Implementación</h3><p>Pago único con 50 % de descuento al contratar el año. Estratega incluye 10 usuarios y suma $50 por cada usuario adicional.</p></div></div>
                <dl>{setup.map(([plan, price]) => <div key={plan}><dt>{plan}</dt><dd>Desde {price}</dd></div>)}</dl>
              </div>
            </div>
          </section>

          <section className={styles.closing} aria-labelledby="closing-title">
            <div className={styles.container}>
              <div className={styles.closingBanner}>
                <div className={styles.closingCopy}>
                  <h2 id="closing-title">Deja de dirigir tu empresa a ciegas. Conecta tu ERP hoy.</h2>
                  <DemoButton onClick={() => openDemo()} tone="inverse">Agendar Demo</DemoButton>
                </div>
                <div className={styles.closingPhoto}>
                  <Image src="/images/executive-context.png" sizes="(max-width: 640px) 90vw, 560px" fill alt="" />
                </div>
              </div>
            </div>
          </section>
        </main>

        <footer className={styles.footer}>
          <div className={`${styles.container} ${styles.footerInner}`}>
            <div><BrandLink /><p>{slogan}</p></div>
            <nav aria-label="Enlaces legales y acceso">
              <Link href="/legal/privacidad">Privacidad</Link><Link href="/legal/terminos">Términos de uso</Link>
              <a href="/login" className={styles.textLink}>Portal de clientes <SolarIcon name="arrow-right-up" size={17} /></a>
            </nav>
          </div>
        </footer>
        <DemoDialog dialog={dialog} plan={plan} />
      </div>
    </MotionConfig>
  );
}
