"use client";

import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { api, type Role } from "@/lib/api";

type Account = { id: string; email: string; full_name: string; role: Role };

export function TenantUsers({ tenantId }: { tenantId: string }) {
  const [users, setUsers] = useState<Account[]>([]);
  const [selected, setSelected] = useState<Account>();
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);
  const path = `/superadmin/tenants/${tenantId}/users`;

  useEffect(() => {
    const controller = new AbortController();
    api<Account[]>(path, { signal: controller.signal }).then(setUsers).catch((issue: Error) => {
      if (!controller.signal.aborted) setError(issue.message);
    });
    return () => controller.abort();
  }, [path]);

  async function reset() {
    if (!selected) return;
    setError("");
    setPending(true);
    try {
      const result = await api<{ temporary_password: string }>(`${path}/${selected.id}/reset-password`, { method: "POST" });
      setPassword(result.temporary_password);
    } catch (issue) { setError((issue as Error).message); }
    finally { setPending(false); }
  }

  return <Card className="grid gap-3">
    <h2>Usuarios de la empresa</h2>
    <ul className="grid gap-2">{users.map((user) => <li key={user.id} className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line p-3">
      <span><strong className="block text-sm">{user.full_name}</strong><small className="text-muted">{user.email}</small></span>
      <Button variant="outline" disabled={pending} onClick={() => { setSelected(user); setPassword(""); setError(""); }}>Restablecer contraseña</Button>
    </li>)}</ul>
    {selected && <div className="grid gap-3 rounded-xl bg-brand-soft p-4">
      <strong className="text-sm">{selected.email}</strong>
      {password ? <label className="field-label">Contraseña temporal
        <input className="field font-mono" readOnly value={password} onFocus={(event) => event.target.select()} />
      </label> : <p className="text-sm">Genera una clave temporal y cierra las sesiones activas del usuario.</p>}
      <div className="flex flex-wrap gap-2">
        {!password && <Button disabled={pending} onClick={() => void reset()}>{pending ? "Restableciendo…" : "Confirmar restablecimiento"}</Button>}
        <Button variant="outline" disabled={pending} onClick={() => { setSelected(undefined); setPassword(""); }}>{password ? "Cerrar" : "Cancelar"}</Button>
      </div>
    </div>}
    {error && <p className="notice-error" role="alert">{error}</p>}
  </Card>;
}
