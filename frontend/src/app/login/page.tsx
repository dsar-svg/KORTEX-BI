"use client";

import { useEffect, useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import { SolarIcon } from "@/components/ui/solar-icon";
import { KortexLogo, slogan } from "@/components/layout/kortex-logo";
import { KortexIntroSplash } from "@/components/layout/kortex-intro-splash";
import { Button } from "@/components/ui/button";
import { api, landing, type Session } from "@/lib/api";
import styles from "./login.module.css";

const demos = [
  { label: "Dirección · Empresa A", email: "dueno@ferreteria.kortex.com", password: "Demo1234!", color: "bg-primary" },
  { label: "Dirección · Empresa B", email: "dueno@techcore.kortex.com", password: "Demo1234!", color: "bg-teal" },
  { label: "Ejecutivo comercial", email: "ventas@ferreteria.kortex.com", password: "Demo1234!", color: "bg-amber" },
  { label: "Soporte KÓRTEX", email: "admin@kortex.com", password: "Admin1234!" },
];

export default function Login() {
  return <KortexIntroSplash><LoginScreen /></KortexIntroSplash>;
}

function LoginScreen() {
  const router = useRouter();
  const [demo, setDemo] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [showPassword, setShowPassword] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    api<{ enabled: boolean }>("/auth/demo", { signal: controller.signal })
      .then((data) => setDemo(data.enabled)).catch(() => {});
    return () => controller.abort();
  }, []);
  async function signIn(email: string, password: string) {
    setBusy(true);
    setError("");
    try {
      await api("/auth/login", { method: "POST", body: JSON.stringify({ email, password }) });
      router.replace(landing(await api<Session>("/auth/me")));
    } catch (issue) {
      setError(issue instanceof Error ? issue.message : "No se pudo iniciar sesión.");
      setBusy(false);
    }
  }
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    void signIn(String(form.get("email")), String(form.get("password")));
  }
  return <main className="grid min-h-dvh grid-rows-[auto_1fr] bg-white min-[900px]:grid-cols-[1fr_1fr] min-[900px]:grid-rows-1">
    <div className={`${styles.brandPanel} relative grid gap-5 overflow-hidden bg-ink px-6 py-6 text-white selection:bg-teal-soft selection:text-navy sm:px-9 min-[900px]:grid-rows-[auto_1fr_auto] min-[900px]:py-7`}>
      <div className={styles.facets} aria-hidden="true" />
      <div className="text-[11px] font-bold tracking-[0.09em] text-sky-300 uppercase">Inteligencia empresarial</div>
      <div className="relative self-center">
        <p className="text-[clamp(1.55rem,2.7vw,2.65rem)] leading-[1.12] font-bold tracking-[-0.035em] text-balance">{slogan}</p>
        <p className="mt-3 max-w-[44ch] text-sm leading-relaxed text-slate-200">Control financiero, rotación de inventario y análisis comercial conectado a tu ERP.</p>
      </div>
      <p className="hidden items-center gap-2 text-xs font-medium text-slate-200 min-[900px]:flex"><SolarIcon name="shield-check" size={15} className="text-sky-300" /> Conexión ERP de solo lectura</p>
    </div>
    <div className={`${styles.formPanel} grid place-items-center px-6 py-8 selection:bg-teal-soft selection:text-navy sm:px-10 min-[900px]:px-12 min-[900px]:py-12`}>
      <section aria-labelledby="login-title" className="w-full max-w-[480px] text-navy">
        <div className="mb-3"><KortexLogo /></div>
        <h1 id="login-title" className="text-[28px] leading-tight tracking-[-0.03em]">Iniciar sesión</h1>
        <p className="mt-1.5 text-[13px] leading-relaxed text-muted">Accede al espacio de trabajo de tu empresa.</p>
        <form onSubmit={submit} className="mt-6 grid gap-3.5" aria-busy={busy}>
          <div className="grid gap-1.5">
            <label htmlFor="login-email" className="field-label">Correo electrónico</label>
            <div className="relative">
              <SolarIcon name="letter" size={17} className="pointer-events-none absolute top-1/2 left-3.5 -translate-y-1/2 text-muted" />
              <input id="login-email" name="email" type="email" autoComplete="username" placeholder="nombre@empresa.com" required className="field min-h-11 rounded-xl border-muted/70 bg-canvas pl-10 caret-primary placeholder:text-muted" />
            </div>
          </div>
          <div className="grid gap-1.5">
            <label htmlFor="login-password" className="field-label">Contraseña</label>
            <div className="relative">
              <SolarIcon name="lock-keyhole" size={17} className="pointer-events-none absolute top-1/2 left-3.5 -translate-y-1/2 text-muted" />
              <input id="login-password" name="password" type={showPassword ? "text" : "password"} autoComplete="current-password" required className="field min-h-11 rounded-xl border-muted/70 bg-canvas pr-12 pl-10 caret-primary" />
              <Button variant="ghost" className="absolute top-1/2 right-1 grid size-10 -translate-y-1/2 place-items-center p-0"
                aria-label={showPassword ? "Ocultar contraseña" : "Mostrar contraseña"} aria-controls="login-password" onClick={() => setShowPassword(!showPassword)}>
                {showPassword ? <SolarIcon name="eye-closed" /> : <SolarIcon name="eye" />}
              </Button>
            </div>
          </div>
          {error && <p className="notice-error" role="alert">{error}</p>}
          <Button type="submit" className="mt-1 min-h-11 rounded-xl px-4 text-sm" disabled={busy}>
            {busy ? "Ingresando…" : "Ingresar"} <SolarIcon name="arrow-right" />
          </Button>
        </form>
        {demo && <div className="mt-6 border-t border-line pt-4.5">
          <h2 className="mb-2.5 text-[12px] leading-5 text-muted">Acceso rápido de demostración</h2>
          <div className="grid w-fit grid-cols-1 gap-2 min-[340px]:grid-cols-2">{demos.map((account) =>
            <Button key={account.email} variant="outline" disabled={busy} className="min-h-9 justify-start gap-1.5 rounded-full border-line bg-slate-100 px-2.5 text-left text-xs font-medium leading-snug text-navy hover:border-teal hover:bg-teal-soft [&_svg]:size-3" onClick={() => void signIn(account.email, account.password)}>
              {account.color ? <span aria-hidden="true" className={`size-1.5 shrink-0 rounded-full ${account.color}`} /> : <SolarIcon name="headphones-round" className="text-primary" />}
              <span>{account.label}</span>
            </Button>)}</div>
        </div>}
      </section>
    </div>
  </main>;
}
