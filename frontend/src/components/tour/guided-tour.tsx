"use client";

import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Button } from "@/components/ui/button";
import { tours, type TourStep } from "./steps";

const SEEN = "kortex-tour-v1";
const PAD = 8;
// Dónde buscar el texto de un paso: lo que el usuario ve como botón, título, etiqueta o columna.
const CANDIDATES = "main button, main a, main h2, main h3, main h4, main label, main legend, main summary, main th, main [role=tab], main dt, main p, header h1";

const seenKey = (user: string, path: string) => `${SEEN}:${user}:${path}`;
function wasSeen(user: string, path: string) {
  try { return localStorage.getItem(seenKey(user, path)) === "1"; } catch { return false; }
}
function markSeen(user: string, path: string) {
  try { localStorage.setItem(seenKey(user, path), "1"); } catch { /* sin almacenamiento: se volverá a mostrar */ }
}

const visible = (element: Element) => {
  const box = element.getBoundingClientRect();
  return box.width > 0 && box.height > 0;
};
// Sin símbolos iniciales («＋ Nueva compra», íconos): el paso se escribe con el texto que se lee.
const normalize = (text: string) => text.replace(/\s+/g, " ").trim().replace(/^[^\p{L}\p{N}¿¡]+/u, "").toLocaleLowerCase("es");

/** El elemento que señala el paso: por selector CSS o por el texto con que empieza (sin distinguir mayúsculas). */
export function findTarget(step: TourStep): Element | null {
  let element: Element | null = null;
  if (step.selector) element = [...document.querySelectorAll(step.selector)].find(visible) ?? null;
  else if (step.text) {
    const wanted = normalize(step.text);
    element = [...document.querySelectorAll(CANDIDATES)].find((item) => visible(item) && normalize(item.textContent ?? "").startsWith(wanted)) ?? null;
  }
  if (element && step.area) element = element.closest("section, form, fieldset, .card, table") ?? element;
  return element;
}

type Box = { top: number; left: number; width: number; height: number };

/** Recorrido guiado de la pantalla actual: se abre solo la primera vez y luego desde el botón del encabezado. */
export function useGuidedTour(path: string, user: string) {
  const steps = tours[path];
  const [open, setOpen] = useState(false);
  const [index, setIndex] = useState(0);
  const [box, setBox] = useState<Box | null>(null);
  const titleId = useId();
  const next = useRef<HTMLButtonElement>(null);
  const card = useRef<HTMLDivElement>(null);
  const [cardHeight, setCardHeight] = useState(0);

  const start = useCallback(() => { setIndex(0); setOpen(true); }, []);
  const close = useCallback(() => { setOpen(false); markSeen(user, path); }, [user, path]);

  // Primera visita: espera a que la pantalla cargue (aparece el primer elemento o pasan 4 s) y abre el recorrido.
  useEffect(() => {
    setOpen(false);
    if (!steps?.length || wasSeen(user, path)) return;
    const began = Date.now();
    const timer = window.setInterval(() => {
      if (findTarget(steps[0]) || !steps[0].text && !steps[0].selector || Date.now() - began > 4000) {
        window.clearInterval(timer);
        setIndex(0);
        setOpen(true);
      }
    }, 300);
    return () => window.clearInterval(timer);
  }, [path, user, steps]);

  const step = open ? steps?.[index] : undefined;

  // Sigue al elemento señalado: lo trae a la vista y recalcula su caja al desplazar o cambiar el tamaño.
  useEffect(() => {
    if (!step) return;
    const target = findTarget(step);
    target?.scrollIntoView({ block: "center", inline: "nearest", behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
    // Medición directa (sin requestAnimationFrame: se pausa con la pestaña en segundo plano y deja el foco viejo).
    const measure = () => {
      const element = findTarget(step);
      if (!element) return setBox(null);
      const rect = element.getBoundingClientRect();
      setBox({ top: rect.top - PAD, left: rect.left - PAD, width: rect.width + PAD * 2, height: rect.height + PAD * 2 });
    };
    measure();
    const late = window.setTimeout(measure, 450);  // después del desplazamiento suave
    window.addEventListener("scroll", measure, true);
    window.addEventListener("resize", measure);
    return () => {
      window.clearTimeout(late);
      window.removeEventListener("scroll", measure, true);
      window.removeEventListener("resize", measure);
    };
  }, [step]);

  useLayoutEffect(() => { if (card.current) setCardHeight(card.current.offsetHeight); }, [step, box]);
  useEffect(() => { if (step) next.current?.focus(); }, [step]);

  useEffect(() => {
    if (!open || !steps) return;
    const keys = (event: KeyboardEvent) => {
      if (event.key === "Escape") { event.preventDefault(); close(); }
      else if (event.key === "ArrowRight") setIndex((value) => Math.min(value + 1, steps.length - 1));
      else if (event.key === "ArrowLeft") setIndex((value) => Math.max(value - 1, 0));
    };
    window.addEventListener("keydown", keys);
    return () => window.removeEventListener("keydown", keys);
  }, [open, steps, close]);

  let element = null;
  if (step && steps) {
    const last = index === steps.length - 1;
    const width = Math.min(360, window.innerWidth - 32);
    // La tarjeta va debajo del elemento si cabe; si no, encima; sin elemento, al centro.
    const below = box && box.top + box.height + 12 + cardHeight < window.innerHeight;
    const position = !box ? { top: Math.max(16, (window.innerHeight - cardHeight) / 2), left: (window.innerWidth - width) / 2 }
      : { top: below ? box.top + box.height + 12 : Math.max(16, box.top - cardHeight - 12),
          left: Math.min(Math.max(16, box.left), window.innerWidth - width - 16) };
    element = createPortal(<div className="fixed inset-0 z-[60]" role="presentation">
      {/* Capa que bloquea la pantalla mientras dura el recorrido; el foco recorta el elemento señalado. */}
      <div className="absolute inset-0" style={box ? undefined : { background: "rgb(15 23 42 / 55%)" }} onClick={close} />
      {box && <div aria-hidden className="pointer-events-none absolute rounded-xl ring-2 ring-primary motion-safe:transition-all motion-safe:duration-200"
        style={{ ...box, boxShadow: "0 0 0 9999px rgb(15 23 42 / 55%)" }} />}
      <div ref={card} role="dialog" aria-modal="true" aria-labelledby={titleId}
        className="absolute grid gap-3 rounded-2xl border border-line bg-white p-4 shadow-xl" style={{ ...position, width }}>
        <div className="flex items-start justify-between gap-3">
          <h2 id={titleId} className="text-base">{step.title}</h2>
          <span className="shrink-0 text-xs text-muted" aria-label={`Paso ${index + 1} de ${steps.length}`}>{index + 1} / {steps.length}</span>
        </div>
        <p className="text-[13px] leading-relaxed whitespace-pre-line text-ink">{step.body}</p>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <Button variant="ghost" onClick={close}>{last ? "Cerrar" : "Saltar recorrido"}</Button>
          <div className="flex gap-2">
            {index > 0 && <Button variant="outline" onClick={() => setIndex(index - 1)}>Anterior</Button>}
            <Button ref={next} onClick={() => (last ? close() : setIndex(index + 1))}>{last ? "Entendido" : "Siguiente"}</Button>
          </div>
        </div>
      </div>
    </div>, document.body);
  }
  return { available: !!steps?.length, start, element };
}
