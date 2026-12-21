// Línea de tiempo única, en pausa: Hyperframes la recorre cuadro a cuadro.
// Los tiempos salen de tiempos.js (generado por tiempos.py): cada escena se anima relativa a su inicio.
const tl = gsap.timeline({ paused: true });
const E = "power3.out";
const S = (id) => T[id].start;
const up = (sel, at, opt = {}) => tl.from(sel, { y: 40, opacity: 0, duration: 0.7, ease: E, ...opt }, at);
const out = (sel, at) => tl.to(sel, { opacity: 0, duration: 0.35, ease: "power1.in" }, at);
const screenIn = (id, zoom = 1.05, origin = "30% 20%") => {
  const at = S(id), dur = T[id].dur, w = "#w-" + id;
  tl.fromTo(w, { x: 80, opacity: 0 }, { x: 0, opacity: 1, duration: 0.8, ease: E }, at + 0.1);
  tl.set(w, { opacity: 0 }, at + dur);
  if (zoom) tl.fromTo(`${w} video`, { scale: 1 }, { scale: zoom, duration: dur, ease: "none", transformOrigin: origin }, at);
  tl.from(`#s-${id} .side > *`, { y: 30, opacity: 0, duration: 0.6, stagger: 0.12, ease: E }, at + 0.2);
};
// Acerca la pantalla a un punto de la grabación (px del viewport 1440×900).
const focus = (id, at, x, y, scale, d = 1.2) =>
  tl.to(`#w-${id} video`, { scale, transformOrigin: `${(x / 1440 * 100).toFixed(1)}% ${(y / 900 * 100).toFixed(1)}%`, duration: d, ease: "power2.inOut" }, at);

// 1 · Gancho
const g = S("gancho");
up("#s-gancho .wordmark", g + 0.2);
up("#s-gancho .g1", g + 0.4);
tl.from("#s-gancho .g2", { scale: 0.7, opacity: 0, duration: 0.9, ease: "back.out(1.6)" }, g + 0.7);
up("#s-gancho .g3", g + 3.8);
out("#s-gancho .center", S("registrar") - 0.4);

// 2 · Registrar, paso a paso: zoom al campo que nombra la voz y el paso activo resaltado
const R = T.registrar, r0 = R.start;
screenIn("registrar", 0);
tl.set("#w-registrar video", { transformOrigin: "50% 50%" }, r0);
["a", "c", "e"].forEach((k, i) => {
  const at = r0 + R[k];
  tl.to(`#s-registrar .st${i + 1}`, { color: "#0f172a", fontWeight: 800, duration: 0.3 }, at);
  if (i) tl.to(`#s-registrar .st${i}`, { color: "#64748b", fontWeight: 600, duration: 0.3 }, at);
});
focus("registrar", r0 + R.a + 1.2, 1360, 470, 1.25);
focus("registrar", r0 + R.a + 4.2, 1360, 700, 1.25);
focus("registrar", r0 + R.c + 0.2, 1360, 434, 1.25);
focus("registrar", r0 + R.c + 2.8, 1360, 590, 1.25);
focus("registrar", r0 + R.e - 0.2, 720, 450, 1);
focus("registrar", r0 + R.e + 3.8, 1360, 250, 1.25);
// Tarjetas del lateral: entran cuando la voz nombra el dato y se quedan hasta el final de la escena.
tl.set("#s-registrar .stack .stat", { opacity: 0, x: -30 }, r0);
for (const [sel, at] of [[".c-margen", R.a + 5.4], [".c-inicial", R.c + 3.5], [".c-cuotas", R.c + 4.3]])
  tl.to(`#s-registrar ${sel}`, { opacity: 1, x: 0, duration: 0.5, ease: E }, r0 + at);

// 3 · Ventas anteriores desde Excel: zoom a la tarjeta de importación
const I = T.importar, i0 = I.start;
screenIn("importar", 0);
focus("importar", i0 + I.a + 0.6, 880, 900, 1.45, 1.6);
tl.set("#s-importar .c-importadas", { opacity: 0, x: -30 }, i0);
tl.to("#s-importar .c-importadas", { opacity: 1, x: 0, duration: 0.5, ease: E }, i0 + I.vista + 0.4);

// 4 · BCV contra Binance (la voz empieza 0,5 s después de la escena)
const p = S("problema") + 0.5;
up("#s-problema .wordmark", p - 0.3);
up("#s-problema .chart-head > *", p - 0.2, { stagger: 0.15 });
for (const [id, at, d] of [["#line-bcv", p + 0.3, 2.4], ["#line-bin", p + 3.7, 1.8]]) {
  const len = document.querySelector(id).getTotalLength();
  tl.fromTo(id, { strokeDasharray: len, strokeDashoffset: len }, { strokeDashoffset: 0, duration: d, ease: "power2.inOut" }, at);
}
up("#s-problema .t-bcv", p + 2.6, { y: 20 });
up("#s-problema .t-bin", p + 4.9, { y: 20 });
tl.from("#gap", { opacity: 0, scaleY: 0, transformOrigin: "50% 100%", duration: 0.6, ease: E }, p + 5.4);
up("#s-problema .note", p + 1);

// 5 · Venta saldada: margen esperado, BCV y Binance (desfases según las pausas de la voz)
const d0 = S("devaluacion") + 0.4;
screenIn("devaluacion", 0);
focus("devaluacion", d0 + 0.4, 890, 200, 1.32, 2.0);
focus("devaluacion", d0 + 6.8, 720, 450, 1, 1.8);
tl.set("#s-devaluacion .stack .stat", { opacity: 0, x: -30 }, S("devaluacion"));
tl.to("#s-devaluacion .k1", { opacity: 1, x: 0, duration: 0.5, ease: E }, d0 + 2.3);
tl.to("#s-devaluacion .k3", { opacity: 1, x: 0, duration: 0.5, ease: E }, d0 + 6.2);
tl.from("#s-devaluacion .c-perdido", { scale: 0.6, opacity: 0, duration: 0.7, ease: "back.out(1.7)" }, d0 + 7.4);

// 6 · Cascada
const c = S("cascada");
up("#s-cascada .wordmark", c + 0.1);
tl.from("#s-cascada .b-esp i", { scaleY: 0, transformOrigin: "50% 100%", duration: 0.8, ease: E }, c + 0.2);
tl.from("#s-cascada .b-lost i", { scaleY: 0, transformOrigin: "50% 0%", duration: 0.8, ease: E }, c + 0.9);
tl.from("#s-cascada .b-real i", { scaleY: 0, transformOrigin: "50% 100%", duration: 0.8, ease: E }, c + 1.6);
up("#s-cascada .bar strong, #s-cascada .bar span", c + 0.6, { stagger: 0.2, y: 20 });
up("#s-cascada .cascade-title", c + 2.4);

// 7 · Cartera
const k = S("cartera");
screenIn("cartera");
tl.set("#w-cartera", { opacity: 0 }, k + 2.2);
tl.from("#s-cartera .panel", { opacity: 0, scale: 0.96, duration: 0.6, ease: E }, k + 2.0);
tl.from("#s-cartera .panel > *", { y: 30, opacity: 0, duration: 0.6, stagger: 0.18, ease: E }, k + 2.2);

// 8 · Cierre
const z = S("cierre");
tl.from("#s-cierre .e1", { scale: 0.8, opacity: 0, duration: 0.9, ease: "back.out(1.5)" }, z + 0.2);
up("#s-cierre .e2", z + 1.3);
up("#s-cierre .e3", z + 3.2);

tl.from("#demo-tag", { opacity: 0, duration: 0.4 }, S("registrar") + 0.2);

window.__timelines = window.__timelines || {};
window.__timelines["financiadas"] = tl;
