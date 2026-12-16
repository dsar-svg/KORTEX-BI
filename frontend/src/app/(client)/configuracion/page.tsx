"use client";

import Link from "next/link";
import { useEffect, useState, type FormEvent } from "react";
import { useSession } from "@/components/layout/session";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { KortexSpinner } from "@/components/ui/kortex-spinner";
import { SolarIcon } from "@/components/ui/solar-icon";
import { api } from "@/lib/api";
import { InventorySettingsCard } from "./inventory-settings";

type Frequency = "none" | "weekly" | "daily";
type Preferences = {
  email_digest_frequency: Frequency; email_alerts_enabled: boolean;
  allowed_frequencies: Frequency[]; alerts_available: boolean; anomaly_alerts_available: boolean;
};
const endpoint = "/settings/notifications";

export default function SettingsPage() {
  const session = useSession();
  const [preferences, setPreferences] = useState<Preferences>();
  const [notice, setNotice] = useState<{ error: boolean; message: string }>();
  const [pending, setPending] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    api<Preferences>(endpoint, { signal: controller.signal }).then(setPreferences).catch((error: Error) => {
      if (!controller.signal.aborted) setNotice({ error: true, message: error.message });
    });
    return () => controller.abort();
  }, []);

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!preferences) return;
    setPending(true);
    setNotice(undefined);
    try {
      const { email_digest_frequency, email_alerts_enabled } = preferences;
      setPreferences(await api<Preferences>(endpoint, { method: "PUT",
        body: JSON.stringify({ email_digest_frequency, email_alerts_enabled }) }));
      setNotice({ error: false, message: "Preferencias guardadas." });
    } catch (error) { setNotice({ error: true, message: (error as Error).message }); }
    finally { setPending(false); }
  }

  return <main className="workspace grid gap-5">
    {session.role === "owner_admin" && session.modules.includes("almacen") && <InventorySettingsCard />}
    <Card className="grid max-w-3xl gap-5">
      <div className="flex items-start gap-3">
        <span className="icon-tile bg-teal-soft text-teal"><SolarIcon name="letter" /></span>
        <div><h2>Notificaciones por correo</h2><p className="mt-1 text-sm text-muted">Destinatario · {session.email}</p></div>
      </div>
      {!preferences && !notice && <KortexSpinner label="Cargando preferencias…" />}
      {preferences && <>
        {!preferences.alerts_available && <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl bg-brand-soft p-3">
          <span className="inline-flex items-center gap-2 text-xs font-semibold text-primary"><SolarIcon name="lock-keyhole" size={17} />{session.tenant?.is_demo ? "No disponible en la cuenta de demostración" : "Disponible desde Plan Brújula"}</span>
          {!session.tenant?.is_demo && <Link href="/suscripcion" className="text-sm font-semibold text-primary underline">Ver planes</Link>}
        </div>}
        <form className="grid gap-4" onSubmit={save}>
          <fieldset className="grid gap-2 rounded-xl border border-line p-4" disabled={!preferences.alerts_available || pending}>
            <legend className="px-2 font-semibold">Resumen ejecutivo</legend>
            {([
              ["none", "Desactivado", ""], ["weekly", "Semanal", "Lunes, 7:30 a. m. · Caracas"],
              ["daily", "Diario inteligente con IA", "Disponible en Estratega"],
            ] as const).map(([value, title, description]) => <label key={value} className="flex items-center gap-3 rounded-lg border border-line p-3 has-checked:border-primary/30 has-checked:bg-brand-soft has-disabled:opacity-60">
              <input type="radio" name="digest_frequency" checked={preferences.email_digest_frequency === value}
                disabled={value !== "none" && !preferences.allowed_frequencies.includes(value)}
                onChange={() => setPreferences({ ...preferences, email_digest_frequency: value })} />
              <span className="text-sm"><strong className="block">{title}</strong>{description && <small className="text-muted">{description}</small>}</span>
            </label>)}
          </fieldset>
          <label className="flex items-start gap-3 rounded-xl border border-line p-4 has-disabled:opacity-60">
            <input className="mt-1" type="checkbox" role="switch" checked={preferences.email_alerts_enabled}
              disabled={!preferences.alerts_available || pending}
              onChange={(event) => setPreferences({ ...preferences, email_alerts_enabled: event.target.checked })} />
            <span><strong className="block text-sm">Alertas operativas</strong>
              <small className="text-muted">Stock crítico y cartera vencida (+30 días).
                {preferences.anomaly_alerts_available && " Incluye caídas de margen y clientes recurrentes inactivos."}</small></span>
          </label>
          {preferences.alerts_available && <Button type="submit" className="justify-self-end" disabled={pending}>
            {pending ? "Guardando…" : "Guardar preferencias"}
          </Button>}
        </form>
      </>}
      {notice && <p role={notice.error ? "alert" : "status"} className={notice.error ? "notice-error" : "notice-ok"}>{notice.message}</p>}
    </Card>
  </main>;
}
