(() => {
  const root = document.getElementById("kortex");
  const at = (id) => Number(document.getElementById(id).dataset.start);
  const total = Number(root.dataset.duration);
  const tl = gsap.timeline({ paused: true, defaults: { ease: "power3.out" } });

  gsap.set(".wipe", { xPercent: -102 });
  gsap.set(".click-ring", { autoAlpha: 0 });
  gsap.set(".files-copy", { autoAlpha: 0 });

  const wipe = (start) => {
    tl.fromTo(".soft-wipe", { xPercent: -102 }, { xPercent: 0, duration: 0.22, ease: "power3.in", immediateRender: false }, start - 0.25);
    tl.fromTo(".main-wipe", { xPercent: -102 }, { xPercent: 0, duration: 0.21, ease: "power3.in", immediateRender: false }, start - 0.21);
    tl.to(".soft-wipe", { xPercent: 102, duration: 0.25 }, start + 0.03);
    tl.to(".main-wipe", { xPercent: 102, duration: 0.24 }, start + 0.01);
  };

  for (const id of ["inicio", "conexion", "pulso", "canales", "capital", "financiadas", "agente", "cierre"]) {
    const start = at(id);
    tl.from(`#${id} .wordmark`, { y: 8, opacity: 0, duration: 0.32 }, start + 0.11);
    tl.from(`#${id} .reveal`, { y: 23, opacity: 0, duration: 0.55, stagger: 0.095 }, start + 0.12);
    if (start > 0) wipe(start);
  }

  const connect = at("conexion");
  tl.from(".source-node", { opacity: 0, x: -14, duration: 0.42 }, connect + 0.42);
  tl.from(".flow-link:nth-child(2) i", { scaleX: 0, duration: 0.54, ease: "power2.inOut" }, connect + 0.82);
  tl.from(".read-node", { opacity: 0, y: 12, duration: 0.48 }, connect + 1.23);
  tl.from(".flow-link:nth-child(4) i", { scaleX: 0, duration: 0.55, ease: "power2.inOut" }, connect + 1.72);
  tl.from(".target-node", { opacity: 0, x: 16, duration: 0.52 }, connect + 2.12);
  const files = connect + 5.75; // «Y si trabajas con Excel o punto de venta…»
  tl.to(".erp-copy", { autoAlpha: 0, y: -10, duration: 0.3, stagger: 0.25 }, files);
  tl.fromTo(".files-copy", { autoAlpha: 0, y: 10 }, { autoAlpha: 1, y: 0, duration: 0.35, stagger: 0.25 }, files + 0.15);
  tl.fromTo(".flow-link i", { scaleX: 0 }, { scaleX: 1, duration: 0.5, ease: "power2.inOut", stagger: 0.3, immediateRender: false }, files + 0.2);

  const pulse = at("pulso");
  tl.from(".pulse .screen-frame, #pulso-video", { x: 34, opacity: 0, duration: 0.67 }, pulse + 0.2);
  tl.from(".pulse .metrics li", { opacity: 0, x: -12, duration: 0.35, stagger: 0.3 }, pulse + 0.65);

  const channels = at("canales");
  tl.from(".margin-item", { x: -16, opacity: 0, duration: 0.39, stagger: 0.15 }, channels + 0.54);
  for (const [offset, left, item] of [[1.0, 1083, ".wholesale"], [2.9, 1155, ".retail"]]) {
    const selected = channels + offset;
    tl.fromTo(".click-ring", { x: left, y: 182, scale: 0.42, autoAlpha: 0.9 }, {
      scale: 1.65, autoAlpha: 0, duration: 0.34, immediateRender: false,
    }, selected);
    tl.to(item, { color: "#003732", backgroundColor: "#9be9dd", duration: 0.21 }, selected);
  }
  tl.to(".wholesale", { color: "#e2f7f3", backgroundColor: "#133a46", duration: 0.21 }, channels + 2.9);

  const capital = at("capital");
  tl.from(".capital .screen-frame, #capital-video", { x: 34, opacity: 0, duration: 0.6 }, capital + 0.15);
  tl.from(".formula > *", { opacity: 0, y: 8, duration: 0.3, stagger: 0.12 }, capital + 1.0);

  const financed = at("financiadas");
  const screen = financed + 2.7;
  tl.to("#pago-video", { opacity: 0, duration: 0.3 }, screen - 0.3);
  tl.from(".financed .late", { y: 23, opacity: 0, duration: 0.55, stagger: 0.1 }, screen - 0.1);
  tl.from(".financed .screen-frame, #financiadas-video", { x: 34, opacity: 0, duration: 0.6 }, screen - 0.15);

  const agent = at("agente");
  tl.from(".agent-frame", { x: 28, opacity: 0, duration: 0.57 }, agent + 0.15);
  tl.from(".agent-prompt", { y: 11, opacity: 0, duration: 0.41 }, agent + 0.6);
  tl.from(".agent-result", { clipPath: "inset(0 0 100% 0)", y: 7, opacity: 0, duration: 0.82 }, agent + 1.67);
  tl.from(".end-glow", { opacity: 0, scale: 0.86, duration: 1.25 }, at("cierre") + 0.11);
  tl.to({}, { duration: 0.001 }, total - 0.001);

  window.__timelines = window.__timelines || {};
  window.__timelines.kortex = tl;
})();
