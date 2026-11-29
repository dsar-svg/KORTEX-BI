"use client";

import { useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import { KortexLogo } from "@/components/layout/kortex-logo";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { api, landing, type Session } from "@/lib/api";

export default function ChangePassword() {
  const router = useRouter();
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const password = data.get("new_password");
    if (password !== data.get("confirmation")) {
      setError("Las contraseñas no coinciden.");
      return;
    }
    setPending(true);
    setError("");
    try {
      await api("/auth/change-password", { method: "POST", body: JSON.stringify({
        current_password: data.get("current_password"), new_password: password,
      }) });
      router.replace(landing(await api<Session>("/auth/me")));
    } catch (issue) {
      setError(issue instanceof Error ? issue.message : "No se pudo actualizar la contraseña.");
    } finally {
      setPending(false);
    }
  }

  return <main className="grid min-h-dvh place-items-center bg-canvas p-4">
    <Card className="grid w-full max-w-md gap-5 p-6">
      <KortexLogo />
      <div><h1>Cambia tu contraseña</h1><p className="mt-1 text-sm text-muted">Usa una contraseña nueva de al menos 16 caracteres.</p></div>
      <form className="grid gap-4" onSubmit={submit}>
        <label className="field-label">Contraseña temporal<input className="field" type="password" name="current_password" autoComplete="current-password" required /></label>
        <label className="field-label">Nueva contraseña<input className="field" type="password" name="new_password" autoComplete="new-password" minLength={16} maxLength={256} required /></label>
        <label className="field-label">Confirma la contraseña<input className="field" type="password" name="confirmation" autoComplete="new-password" required /></label>
        {error && <p className="notice-error" role="alert">{error}</p>}
        <Button type="submit" disabled={pending}>{pending ? "Guardando…" : "Guardar y continuar"}</Button>
      </form>
    </Card>
  </main>;
}
