"use client";

import { useEffect, useState, type FormEvent } from "react";
import { useSession } from "@/components/layout/session";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { KortexSpinner } from "@/components/ui/kortex-spinner";
import { SolarIcon } from "@/components/ui/solar-icon";
import { api } from "@/lib/api";

type Method = "average" | "fifo" | "lifo";
const options: { value: Method; title: string; description: string }[] = [
  { value: "average", title: "Promedio ponderado", description: "Cada compra actualiza el costo promedio de todo el inventario; las ventas usan ese promedio." },
  { value: "fifo", title: "FIFO (primera entrada, primera salida)", description: "Las ventas consumen primero las compras más antiguas, por capas de costo." },
  { value: "lifo", title: "LIFO (última entrada, primera salida)", description: "Las ventas consumen primero las compras más recientes, por capas de costo." },
];

export function InventorySettingsCard() {
  const pulso = useSession().tenant?.plan_tier === "pulso";
  const [method, setMethod] = useState<Method>();
  const [notice, setNotice] = useState<{ error: boolean; message: string }>();
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    api<{ valuation_method: Method }>("/settings/inventory", { signal: controller.signal })
      .then((result) => setMethod(result.valuation_method))
      .catch((error: Error) => { if (!controller.signal.aborted) setNotice({ error: true, message: error.message }); });
    return () => controller.abort();
  }, []);

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!method) return;
    setBusy(true);
    setNotice(undefined);
    try {
      const result = await api<{ valuation_method: Method }>("/settings/inventory", {
        method: "PUT", body: JSON.stringify({ valuation_method: method }),
      });
      setMethod(result.valuation_method);
      setNotice({ error: false, message: "Método de valuación guardado. Las existencias actuales arrancan con su costo vigente." });
    } catch (error) {
      setNotice({ error: true, message: (error as Error).message });
    } finally {
      setBusy(false);
    }
  }

  return <Card className="grid max-w-3xl gap-5">
    <div className="flex items-start gap-3">
      <span className="icon-tile bg-teal-soft text-teal"><SolarIcon name="archive" /></span>
      <div><h2>Valuación de inventario</h2><p className="mt-1 text-sm text-muted">Cómo se calcula el costo de las ventas de esta empresa.</p></div>
    </div>
    {!method && !notice && <KortexSpinner label="Cargando valuación…" />}
    {method && <form className="grid gap-4" onSubmit={save}>
      <fieldset className="grid gap-2" disabled={busy}>
        <legend className="sr-only">Método de valuación</legend>
        {options.map((option) => <label key={option.value} className="flex items-start gap-3 rounded-xl border border-line p-3 has-checked:border-primary/30 has-checked:bg-brand-soft">
          <input className="mt-1" type="radio" name="valuation_method" disabled={pulso && option.value !== "average"} checked={method === option.value} onChange={() => setMethod(option.value)} />
          <span><strong className="block text-sm">{option.title}</strong><small className="text-muted">{option.description}</small></span>
        </label>)}
      </fieldset>
      {pulso && <p className="text-sm text-muted">FIFO y LIFO están disponibles desde Brújula.</p>}
      <p className="text-xs text-muted">El cambio aplica desde ese momento: las ventas ya registradas conservan su costo y la existencia actual queda como capa base a su costo promedio.</p>
      <Button type="submit" className="justify-self-end" disabled={busy}>{busy ? "Guardando…" : "Guardar valuación"}</Button>
    </form>}
    {notice && <p role={notice.error ? "alert" : "status"} className={notice.error ? "notice-error" : "notice-ok"}>{notice.message}</p>}
  </Card>;
}
