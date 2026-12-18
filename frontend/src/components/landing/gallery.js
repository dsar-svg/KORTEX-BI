import { reports, ops, instructions } from "./gallery-data";
export function attachGalleries({ $, all, play, accent, signal }) {
  const viewer = $("#viewer"),
    canvas = $(".rCanvas"),
    zoom = $("#zoomShot"),
    bigPhoto = $(".rCanvas img");
  let active;
  const guide = $("#guide"),
    switchGuide = $("#guideSwitch"),
    screenOp = $(".gScreen"),
    crop = $(".gCrop");
  let guideStep = 0,
    guided = false,
    reading = false;
  const group = () => instructions[active().index];
  function marks(index, mini = false) {
    const height = index === 0 ? 535 : 519;
    return instructions[index]
      .map(([title, info, x, y, w, h, side], i) => {
        const tag = mini ? "span" : "button";
        return (
          "<" +
          tag +
          ' class="gBox ' +
          (side === "R" ? "right" : "") +
          '" style="left:' +
          x / 8.3 +
          "%;width:" +
          w / 8.3 +
          "%;top:" +
          (100 * y) / height +
          "%;height:" +
          (100 * h) / height +
          '%" ' +
          (mini ? "" : 'aria-label="Paso ' + (i + 1) + ". " + title + '"') +
          "><em>" +
          (i + 1) +
          "</em></" +
          tag +
          ">"
        );
      })
      .join("");
  }
  function setMode(on) {
    guided = on;
    guide.hidden = !on;
    canvas.hidden = on;
    switchGuide.setAttribute("aria-pressed", String(on));
    if (on) {
      setZoom(false);
      drawGuide();
    }
  }
  function hot(n) {
    all("#guide .gBox").forEach((el, i) => el.classList.toggle("hot", i === n));
    all(".gNote").forEach((el, i) => el.classList.toggle("hot", i === n));
  }
  function explain(n, move = true) {
    const count = group().length;
    guideStep = (n + count) % count;
    const [title, body, , , , , , , , cut] = group()[guideStep];
    const [x, y, w, h] = cut;
    $(".gCopy small").textContent = "Paso " + (guideStep + 1) + " de " + count;
    $(".gCopy h4").textContent = title;
    $(".gCopy p").textContent = body;
    crop.style.aspectRatio = w + "/" + h;
    const maxW = Math.min(
      guide.classList.contains("compact") ? 510 : 680,
      w * 2.35,
      (Math.max(145, guide.clientHeight * 0.41) * w) / h,
    );
    crop.style.maxWidth = maxW + "px";
    const im = $(".gCrop img");
    im.src = active().photo.src;
    im.alt = "Detalle de " + title.toLowerCase();
    im.style.cssText =
      "width:" + 83000 / w + "%;left:" + (-100 * x) / w + "%;top:" + (-100 * y) / h + "%;height:auto";
    $("#gNext").innerHTML =
      (guideStep === count - 1 ? "Volver al inicio" : "Siguiente") + ' <span aria-hidden="true">→</span>';
    hot(guideStep);
    all("#guide .gBox").forEach((btn, n) =>
      btn.setAttribute("aria-current", n === guideStep ? "true" : "false"),
    );
    if (move) {
      accent($(".gCopy"));
      play(crop, [{ opacity: 0.35 }, { opacity: 1 }], 270);
    }
  }
  function readStep(i) {
    reading = true;
    guide.classList.add("reading");
    explain(i);
    if (!guide.classList.contains("compact")) $("#gOverviewBtn").focus({ preventScroll: true });
    guide.scrollTop = 0;
  }
  function buildGuide() {
    const { index, photo } = active();
    guideStep = 0;
    reading = false;
    guide.classList.remove("reading");
    $(".gScreen img").src = photo.src;
    $(".gScreen img").alt = photo.alt;
    $(".gMarks").innerHTML = marks(index);
    $("#gNotes").innerHTML = group()
      .map(
        ([title, body], i) =>
          '<button class="gNote" aria-label="Ampliar paso ' +
          (i + 1) +
          ". " +
          title +
          '"><span>' +
          (i + 1) +
          "</span><strong>" +
          title +
          "</strong><small>" +
          body +
          "</small></button>",
      )
      .join("");
    for (const list of [all("#guide .gBox"), all(".gNote")])
      list.forEach((btn, i) => {
        btn.onclick = () => readStep(i);
        btn.onmouseenter = btn.onfocus = () => {
          if (!guide.classList.contains("compact")) hot(i);
        };
        btn.onmouseleave = btn.onblur = () => {
          if (!guide.classList.contains("compact")) hot(-1);
        };
      });
  }
  function drawGuide() {
    if (!guided || !viewer.open) return;
    const W = guide.clientWidth,
      H = guide.clientHeight,
      ratio = 830 / (active().index === 0 ? 535 : 519),
      compact = W < 990 || H < 520;
    guide.classList.toggle("compact", compact);
    if (compact) {
      const box = $(".gOverview");
      box.style.width = Math.min(W - 36, 510, Math.max(170, H * 0.37) * ratio) + "px";
      box.style.aspectRatio = ratio;
      screenOp.style.cssText = "";
      explain(guideStep, false);
      return;
    }
    $(".gOverview").style.cssText = "";
    if (reading) {
      explain(guideStep, false);
      return;
    }
    const sw = Math.min(W * 0.639, (H - 75) * ratio),
      sh = sw / ratio,
      sx = (W - sw) / 2,
      sy = (H - sh) / 2 - 12;
    screenOp.style.cssText = "left:" + sx + "px;top:" + sy + "px;width:" + sw + "px;height:" + sh + "px";
    const gutter = Math.min(27, W * 0.019),
      noteWidth = Math.min(286, sx - 2 * gutter),
      left = sx - gutter - noteWidth,
      right = W - sx + gutter;
    const notes = all(".gNote");
    const col = group().map((row) => row[6]);
    const gap = Math.min(88, Math.max(20, H * 0.088));
    for (const side of ["L", "R"]) {
      const list = notes.filter((_, i) => col[i] === side);
      for (const note of list) {
        note.style.width = noteWidth + "px";
        note.style.left = (side === "L" ? left : right) + "px";
      }
    }
    const rowHeight = Math.max(...notes.map((note) => note.offsetHeight));
    const dy = Math.max(0, Math.min(gap, H - 2 * rowHeight - 62));
    const first = (H - 2 * rowHeight - dy) / 2 - 11;
    for (const side of ["L", "R"]) {
      const list = notes.filter((_, i) => col[i] === side);
      list.forEach((note, n) => {
        const pos = list.length > 1 ? n : active().index === 1 ? 1 : 0;
        note.style.top = first + pos * (rowHeight + dy) + "px";
      });
    }
    all("#guide .gBox").forEach((btn) => (btn.tabIndex = -1));
    hot(-1);
  }
  function layoutGuide() {
    if (!guided || !viewer.open) return;
    drawGuide();
    all("#guide .gBox").forEach((btn) => (btn.tabIndex = guide.classList.contains("compact") ? 0 : -1));
  }
  const observer = new ResizeObserver(layoutGuide);
  observer.observe(guide);
  signal.addEventListener("abort", () => {
    observer.disconnect();
    viewer.close();
  });
  function startGuide(on) {
    if (!on) {
      setMode(false);
      return;
    }
    buildGuide();
    setMode(true);
    guide.scrollTop = 0;
    if (!guide.classList.contains("compact"))
      all("#guide .gBox em").forEach((badge, i) => {
        play(
          badge,
          [
            { opacity: 0, scale: ".8" },
            { opacity: 1, scale: "1" },
          ],
          230,
          45 * i,
        );
      });
  }
  switchGuide.onclick = () => {
    reading = false;
    guide.classList.remove("reading");
    setMode(!guided);
    layoutGuide();
  };
  $("#gNext").onclick = () => explain(guideStep + 1);
  $("#gBack").onclick = () => explain(guideStep - 1);
  $("#gOverviewBtn").onclick = () => {
    reading = false;
    guide.classList.remove("reading");
    drawGuide();
    all(".gNote")[guideStep].focus();
  };

  $("#openOp").addEventListener(
    "click",
    (event) => {
      const dot = event.target.closest("#miniMarks em");
      if (!dot) return;
      const i = Number(dot.textContent) - 1;
      requestAnimationFrame(() => {
        if (viewer.open && guided && active().isOp) readStep(i);
      });
    },
    { signal },
  );
  function setZoom(enabled, fx = 0.5, fy = 0.45) {
    if (!enabled) bigPhoto.style.removeProperty("width");
    canvas.classList.toggle("zoomed", enabled);
    zoom.setAttribute("aria-pressed", enabled);
    $("#zoomShot span").textContent = enabled ? "Ajustar" : "Acercar";
    canvas.scrollLeft = enabled ? fx * canvas.scrollWidth - canvas.clientWidth / 2 : 0;
    canvas.scrollTop = enabled ? fy * canvas.scrollHeight - canvas.clientHeight / 2 : 0;
  }
  function loadZoom(focus = false) {
    const { photo, row, index, total } = active();
    bigPhoto.src = photo.src;
    bigPhoto.alt = photo.alt;
    $("#shotTitle").textContent = row[1];
    $("#viewer .index").textContent = index + 1 + " / " + total;
    setZoom(false);
    viewer.classList.toggle("opView", active().isOp);
    switchGuide.hidden = !active().isOp;
    startGuide(active().isOp && !focus);
    if (focus)
      bigPhoto
        .decode()
        .then(() => {
          if (viewer.open && photo === active().photo) {
            bigPhoto.style.width =
              Math.max(
                canvas.clientWidth * 1.5,
                Math.min(1600, canvas.clientWidth * (index === 2 ? 3.65 : index === 1 ? 2.73 : 2.95)),
              ) + "px";
            setZoom(true, row[7], row[8]);
            canvas.focus({ preventScroll: true });
          }
        })
        .catch(() => {});
  }
  function gallery(isOp) {
    const root = isOp ? "#operacion " : "#reportes ",
      tabs = all(isOp ? "[data-op]" : "[data-report]"),
      photos = all(isOp ? "[data-operation]" : "[data-pic]");
    const rows = isOp ? ops : reports,
      total = rows.length,
      open = $(isOp ? "#openOp" : "#openShot"),
      story = $(isOp ? "#opStory" : "#reportStory");
    let index = 0;
    const current = () => ({ index, total, isOp, photo: photos[index], row: rows[index], show });
    function show(i, move = true) {
      index = (i + total) % total;
      const row = rows[index];
      tabs.forEach((t, n) => t.setAttribute("aria-pressed", n === index));
      photos.forEach((el, n) => (el.hidden = n !== index));
      if (isOp) {
        $("#openOp").style.aspectRatio = index === 0 ? "830/535" : "830/519";
        $("#miniMarks").innerHTML = marks(index, true);
        $("#opStory h3").textContent = row[3];
        $("#opStory p").textContent = row[4];
        $("#focusOp span").textContent = row[5];
      } else {
        $("#reportStory h3").textContent = row[2];
        all("#reportStory p").forEach((p, n) => (p.textContent = row[n + 3]));
      }
      open.setAttribute("aria-label", (isOp ? "Ver guía de " : "Ampliar captura de ") + row[1]);
      $(root + ".index").textContent = index + 1 + " / " + total;
      if (viewer.open && active === current) loadZoom();
      if (move) {
        play(viewer.open ? bigPhoto : photos[index], [{ opacity: 0.54 }, { opacity: 1 }], 220);
        if (!viewer.open) accent(story);
      }
    }
    tabs.forEach((el, n) => {
      el.onclick = () => show(n);
      el.onkeydown = (e) => {
        if (!["ArrowRight", "ArrowLeft", "Home", "End"].includes(e.key)) return;
        e.preventDefault();
        show(e.key === "Home" ? 0 : e.key === "End" ? total - 1 : n + (e.key === "ArrowRight" ? 1 : -1));
        tabs[index].focus();
      };
    });
    $(root + ".next").onclick = () => show(index + 1);
    $(root + ".previous").onclick = () => show(index - 1);
    function enlarge(detail) {
      active = current;
      viewer.showModal();
      loadZoom(detail);
      $("#exitShot").focus();
    }
    open.onclick = $(isOp ? "#expandOp" : "#expandShot").onclick = () => enlarge(false);
    if (isOp) $("#focusOp").onclick = () => enlarge(true);
    show(0, false);
  }
  gallery(false);
  gallery(true);
  $("#viewer .previous").onclick = () => active().show(active().index - 1);
  $("#viewer .next").onclick = () => active().show(active().index + 1);
  $("#exitShot").onclick = () => viewer.close();
  viewer.onclick = (e) => {
    if (e.target === viewer) viewer.close();
  };
  viewer.onkeydown = (e) => {
    if (
      guided &&
      (reading || guide.classList.contains("compact")) &&
      ["ArrowRight", "ArrowLeft"].includes(e.key)
    ) {
      e.preventDefault();
      explain(guideStep + (e.key === "ArrowRight" ? 1 : -1));
      return;
    }
    if (!canvas.classList.contains("zoomed") && ["ArrowRight", "ArrowLeft"].includes(e.key)) {
      e.preventDefault();
      active().show(active().index + (e.key === "ArrowRight" ? 1 : -1));
    }
  };
  zoom.onclick = () => {
    if (guided) setMode(false);
    setZoom(!canvas.classList.contains("zoomed"));
    canvas.focus({ preventScroll: true });
  };
  canvas.onclick = (e) => {
    if (canvas.classList.contains("zoomed")) return setZoom(false);
    const photo = active().photo,
      box = canvas.getBoundingClientRect(),
      ratio = photo.naturalWidth / photo.naturalHeight,
      w = Math.min(box.width, box.height * ratio),
      h = w / ratio;
    const x = (e.clientX - box.left - (box.width - w) / 2) / w,
      y = (e.clientY - box.top - (box.height - h) / 2) / h;
    setZoom(true, Math.min(1, Math.max(0, x)), Math.min(1, Math.max(0, y)));
  };
}
