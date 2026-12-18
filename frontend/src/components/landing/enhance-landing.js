import { attachGalleries } from "./gallery";
export function enhanceLanding(root) {
  const $ = (s) => root.querySelector(s),
    all = (s) => Array.from(root.querySelectorAll(s));
  const controller = new AbortController();
  const { signal } = controller;
  const money = (v) => "$" + String(v).replace(/(\d)(?=(\d{3})+$)/g, "$1.");
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  const easing = "cubic-bezier(.16,1,.3,1)";
  const motions = new WeakMap();
  function play(el, frames, duration = 300, delay = 0) {
    if (!el?.animate || reduced.matches) return;
    motions.get(el)?.cancel();
    let a = el.animate(frames, { duration, delay, easing, fill: "backwards" });
    motions.set(el, a);
  }
  function accent(el) {
    play(
      el,
      [
        { opacity: 0.36, transform: "translateY(5px)" },
        { opacity: 1, transform: "translateY(0)" },
      ],
      260,
    );
  }
  const paid = $("#paid");
  function payment() {
    let n = Number(paid.value);
    paid.style.setProperty("--pos", n / 1.2 + "%");
    paid.setAttribute("aria-valuetext", n + " dólares");
    $("#paidLabel").textContent = $("#received").textContent = money(n);
    $("#remaining").textContent = money(120 - n);
  }
  paid.oninput = payment;
  paid.onchange = () => {
    accent($("#received"));
    accent($("#remaining"));
  };
  payment();
  const menu = $(".menu"),
    nav = $("#nav");
  function showMenu(open) {
    menu.setAttribute("aria-expanded", open);
    menu.setAttribute("aria-label", open ? "Cerrar menú" : "Abrir menú");
    nav.classList.toggle("open", open);
  }
  menu.onclick = () => showMenu(!nav.classList.contains("open"));
  document.addEventListener(
    "click",
    (e) => {
      if (!menu.contains(e.target)) showMenu(false);
    },
    { signal },
  );
  document.addEventListener(
    "keydown",
    (e) => {
      if (e.key === "Escape" && nav.classList.contains("open")) {
        showMenu(false);
        menu.focus();
      }
    },
    { signal },
  );
  // El contenido permanece disponible aunque el navegador no soporte animaciones.
  function onceVisible(el, fn) {
    if (!window.IntersectionObserver || !el) return;
    const observer = new IntersectionObserver(
      (entries) => {
        if (!entries.some((e) => e.isIntersecting)) return;
        observer.disconnect();
        if (!reduced.matches) fn(el);
      },
      { rootMargin: "0px 0px -8% 0px", threshold: 0.2 },
    );
    observer.observe(el);
    signal.addEventListener("abort", () => observer.disconnect());
  }
  onceVisible($(".signature"), (svg) => {
    const pieces = svg.querySelectorAll('g[stroke-linejoin="round"]>g');
    pieces.forEach((piece, n) => {
      const distance = [
        [-26, -38],
        [-26, 40],
        [47, 8],
      ][n];
      const wrapper = document.createElementNS("http://www.w3.org/2000/svg", "g");
      piece.parentElement.insertBefore(wrapper, piece);
      wrapper.appendChild(piece);
      play(
        wrapper,
        [
          { transform: "translate(" + distance[0] + "px," + distance[1] + "px)", opacity: 0.28 },
          { transform: "translate(0,0)", opacity: 1 },
        ],
        630,
        n * 65,
      );
    });
    svg.querySelectorAll('g[stroke-width="1.35"] path').forEach((path) => {
      play(path, [{ strokeDasharray: "0 600" }, { strokeDasharray: "600 0" }], 650, 330);
    });
    svg.querySelectorAll("text").forEach((t) => play(t, [{ opacity: 0 }, { opacity: 1 }], 260, 570));
  });
  onceVisible($("#arranque"), (node) => node.classList.add("running"));
  onceVisible($(".chat"), () => {
    const log = $("#transcript");
    if (log.classList.contains("live")) return;
    [...log.children].forEach((m, j) =>
      play(
        m,
        [
          { opacity: 0, transform: "translateY(9px)" },
          { opacity: 1, transform: "translateY(0)" },
        ],
        300,
        180 * j,
      ),
    );
    all(".chatBar i").forEach((bar, j) =>
      play(bar, [{ transform: "scaleX(.03)" }, { transform: "scaleX(1)" }], 470, 270 + j * 85),
    );
  });
  const sections = all("main>section[id]");
  const linkFor = (id) => (id === "arranque" ? "nosotros" : id === "preguntas" ? "planes" : id);
  let frame,
    now = "";
  function updateNav() {
    frame = 0;
    const threshold = Math.min(innerHeight * 0.38, 320);
    let current = "";
    for (let s of sections) {
      if (s.getBoundingClientRect().top > threshold) break;
      current = linkFor(s.id);
    }
    if (current === now) return;
    now = current;
    for (let a of all("#nav a")) {
      if (a.hash === "#" + current) a.setAttribute("aria-current", "location");
      else a.removeAttribute("aria-current");
    }
  }
  function syncNav() {
    if (!frame) frame = requestAnimationFrame(updateNav);
  }
  window.addEventListener("scroll", syncNav, { passive: true, signal });
  window.addEventListener("resize", syncNav, { signal });
  syncNav();
  reduced.addEventListener?.(
    "change",
    () => {
      if (reduced.matches) root.getAnimations({ subtree: true }).forEach((a) => a.cancel());
    },
    { signal },
  );
  attachGalleries({ $, all, play, accent, signal });
  const legacy = {
    "#como-funciona": "que-es",
    "#modulos": "reportes",
    "#agente-ia": "analisis",
    "#ventas-financiadas": "operacion",
  };
  const destination = legacy[location.hash];
  if (destination) $("#" + destination).scrollIntoView();
  return () => {
    controller.abort();
    cancelAnimationFrame(frame);
  };
}
