// Loadline: line charts with a hover readout, drawn as SVG from the data the build embeds.
// No libraries. Each chart: a legend, gridlines, direct labels at the line ends, and a
// crosshair + tooltip that follows the pointer.
(function () {
  "use strict";
  const DATA = JSON.parse(document.getElementById("site-data").textContent);
  const NS = "http://www.w3.org/2000/svg";

  function fmt(value, digits) {
    return value == null || Number.isNaN(value) ? "–" : value.toFixed(digits);
  }

  function node(tag, attrs, parent) {
    const el = document.createElementNS(NS, tag);
    for (const key in attrs) el.setAttribute(key, attrs[key]);
    if (parent) parent.appendChild(el);
    return el;
  }

  function ticks(lo, hi, count) {
    const raw = (hi - lo) / count;
    const mag = Math.pow(10, Math.floor(Math.log10(raw)));
    const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw);
    const out = [];
    for (let v = Math.floor(lo / step) * step; v <= Math.ceil(hi / step) * step + 1e-9; v += step) {
      out.push(Math.round(v * 1e6) / 1e6);
    }
    return out;
  }

  function legendHTML(spec) {
    return spec.series
      .map((s) => `<span class="legend-item"><i class="${s.dash ? "dash" : ""}" style="--c:${s.color}"></i>${s.name}</span>`)
      .join("");
  }

  function lineChart(host, spec) {
    if (!spec || !spec.series.length) return;
    const legend = document.createElement("div");
    legend.className = "legend";
    legend.innerHTML = legendHTML(spec);
    const box = document.createElement("div");
    box.className = "chart-box";
    const tip = document.createElement("div");
    tip.className = "tip";
    tip.hidden = true;
    box.appendChild(tip);
    host.append(legend, box);
    let lastWidth = 0;

    function draw() {
      const W = box.clientWidth;
      if (!W || W === lastWidth) return;
      lastWidth = W;
      box.querySelectorAll("svg").forEach((s) => s.remove());
      const H = spec.height || (W < 520 ? 240 : 300);
      const m = { t: 14, r: W < 520 ? 58 : 74, b: 28, l: 40 };
      const iw = W - m.l - m.r;
      const ih = H - m.t - m.b;
      const values = spec.series.flatMap((s) => s.values.filter((v) => v != null));
      let lo = Math.min(...values);
      let hi = Math.max(...values);
      const pad = (hi - lo) * 0.08 || 1;
      lo = spec.zero ? 0 : lo - pad;
      hi += pad;
      const marks = ticks(lo, hi, 4);
      lo = marks[0];
      hi = marks[marks.length - 1];
      const n = spec.tips.length;
      const x = (i) => m.l + (n === 1 ? iw / 2 : (i / (n - 1)) * iw);
      const y = (v) => m.t + ih - ((v - lo) / (hi - lo)) * ih;

      const svg = node("svg", { width: W, height: H, viewBox: `0 0 ${W} ${H}`, role: "img",
        "aria-label": spec.series.map((s) => s.name).join(", ") });
      box.insertBefore(svg, tip);
      const grid = node("g", { class: "grid" }, svg);
      marks.forEach((t, k) => {
        node("line", { x1: m.l, x2: m.l + iw, y1: y(t), y2: y(t) }, grid);
        const label = node("text", { x: m.l - 8, y: y(t) + 4, "text-anchor": "end", class: "axis" }, grid);
        label.textContent = fmt(t, spec.tickDigits || 0) + (k === marks.length - 1 ? " " + spec.unit : "");
      });
      spec.labels.forEach((text, i) => {
        if (!text) return;
        const label = node("text", { x: x(i), y: H - 6, "text-anchor": "middle", class: "axis" }, svg);
        label.textContent = text;
      });

      const ends = [];
      spec.series.forEach((s) => {
        let d = "";
        let pen = false;
        s.values.forEach((v, i) => {
          if (v == null) { pen = false; return; }
          d += (pen ? "L" : "M") + x(i).toFixed(1) + "," + y(v).toFixed(1);
          pen = true;
        });
        node("path", { d, fill: "none", stroke: s.color, "stroke-width": s.width || 2,
          "stroke-linejoin": "round", "stroke-linecap": "round",
          "stroke-dasharray": s.dash ? "5 5" : "none" }, svg);
        let last = s.values.length - 1;
        while (last >= 0 && s.values[last] == null) last--;
        if (last >= 0) ends.push({ y: y(s.values[last]), x: x(last), text: s.short || s.name });
      });
      // Direct labels at the line ends, nudged apart so they never overlap.
      ends.sort((a, b) => a.y - b.y);
      for (let i = 1; i < ends.length; i++) ends[i].y = Math.max(ends[i].y, ends[i - 1].y + 15);
      ends.forEach((e) => {
        const label = node("text", { x: e.x + 8, y: e.y + 4, class: "direct" }, svg);
        label.textContent = e.text;
      });

      const hover = node("g", { class: "hover", visibility: "hidden" }, svg);
      const rule = node("line", { y1: m.t, y2: m.t + ih }, hover);
      const dots = spec.series.map((s) => node("circle", { r: 4, fill: s.color, stroke: "#0b0f0e", "stroke-width": 2 }, hover));
      const hit = node("rect", { x: m.l - 10, y: 0, width: iw + 20, height: H, fill: "transparent" }, svg);

      function show(clientX) {
        const box2 = svg.getBoundingClientRect();
        const i = Math.max(0, Math.min(n - 1, Math.round(((clientX - box2.left - m.l) / iw) * (n - 1))));
        hover.setAttribute("visibility", "visible");
        rule.setAttribute("x1", x(i));
        rule.setAttribute("x2", x(i));
        spec.series.forEach((s, k) => {
          const v = s.values[i];
          dots[k].setAttribute("visibility", v == null ? "hidden" : "visible");
          if (v != null) { dots[k].setAttribute("cx", x(i)); dots[k].setAttribute("cy", y(v)); }
        });
        tip.innerHTML = `<b>${spec.tips[i]}</b>` + spec.series
          .filter((s) => s.values[i] != null)
          .map((s) => `<span><i class="${s.dash ? "dash" : ""}" style="--c:${s.color}"></i>${s.name}<em>${fmt(s.values[i], spec.digits)} ${spec.unit}</em></span>`)
          .join("");
        tip.hidden = false;
        const width = tip.offsetWidth;
        tip.style.left = (x(i) + 16 + width > W ? x(i) - 16 - width : x(i) + 16) + "px";
        tip.style.top = m.t + "px";
      }
      function hide() { hover.setAttribute("visibility", "hidden"); tip.hidden = true; }
      hit.addEventListener("pointermove", (e) => show(e.clientX));
      hit.addEventListener("pointerdown", (e) => show(e.clientX));
      hit.addEventListener("pointerleave", hide);
    }

    draw();
    new ResizeObserver(draw).observe(box);
  }

  window.loadlineChart = lineChart;  // the 3D year draws a clicked day's chart with it (js/year.js)

  function render(el) {
    if (el.dataset.drawn) return;
    el.dataset.drawn = "1";
    lineChart(el, DATA[el.dataset.chart]);
  }

  document.querySelectorAll(".chart[data-chart]").forEach((el) => {
    const card = el.closest("details");
    if (!card) { render(el); return; }
    card.addEventListener("toggle", () => { if (card.open) render(el); });
  });
})();

// "How a forecast gets made": as the section scrolls past, the photo behind and the step in front
// change together. Without this script the steps and photos simply stack.
(function () {
  "use strict";
  const how = document.getElementById("how");
  if (!how) return;
  const groups = [how.querySelectorAll(".how-photos img"), how.querySelectorAll(".how-steps li"),
    how.querySelectorAll(".how-dots span")];
  const count = groups[1].length;
  let current = 0;
  function update() {
    const span = how.offsetHeight - window.innerHeight;
    const progress = Math.min(1, Math.max(0, -how.getBoundingClientRect().top / Math.max(span, 1)));
    const step = Math.min(count - 1, Math.floor(progress * count));
    if (step === current) return;
    current = step;
    groups.forEach((list) => list.forEach((el, i) => el.classList.toggle("on", i === step)));
  }
  window.addEventListener("scroll", update, { passive: true });
  window.addEventListener("resize", update);
  update();
})();

// The analyst's steps light up one after another the first time they come into view. Each step with a
// result opens it below the row (one at a time); long forecast-discussion passages open in full on request.
(function () {
  "use strict";
  const trace = document.querySelector(".trace");
  if (!trace) return;
  new IntersectionObserver(([entry], observer) => {
    if (!entry.isIntersecting) return;
    trace.classList.add("go");
    observer.disconnect();
  }, { threshold: 0.35 }).observe(trace);

  const buttons = [...trace.querySelectorAll("button.step")];
  buttons.forEach((button) => button.addEventListener("click", () => {
    const opening = button.getAttribute("aria-expanded") !== "true";
    buttons.forEach((other) => {
      const show = other === button && opening;
      other.setAttribute("aria-expanded", String(show));
      document.getElementById(other.getAttribute("aria-controls")).hidden = !show;
    });
    // On a phone the steps stack, so bring the result that just opened into view.
    if (opening && window.matchMedia("(max-width: 900px)").matches) {
      document.getElementById(button.getAttribute("aria-controls")).scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
  }));
  trace.querySelectorAll(".quote").forEach((quote) => {
    const text = quote.querySelector(".q-text");
    const more = quote.querySelector(".q-more");
    const fits = () => { more.hidden = quote.classList.contains("open") || text.scrollHeight <= text.clientHeight + 2; };
    more.addEventListener("click", () => { quote.classList.add("open"); more.hidden = true; });
    new ResizeObserver(fits).observe(text);
  });
})();
