"use strict";
// Small charts without a library. Each is drawn at its element's real pixel width, so the text stays
// readable on a phone, and drawn again when that width changes. Every value a chart shows on hover,
// touch or keyboard focus is also in a table next to it.

const chartOf = new WeakMap();
const chartSize = new ResizeObserver((entries) => entries.forEach(({ target, contentRect }) => {
  const c = chartOf.get(target), width = Math.round(contentRect.width);
  if (c && width > 0 && width !== c.width) { c.width = width; target.replaceChildren(c.draw(width)); }
}));

function drawChart(target, draw) {
  if (!target) return;
  chartOf.set(target, { draw, width: 0 });
  chartSize.observe(target);
}

function svgNode(name, attrs, text) {
  const n = document.createElementNS("http://www.w3.org/2000/svg", name);
  Object.entries(attrs || {}).forEach(([k, v]) => n.setAttribute(k, v));
  if (text != null) n.textContent = text;
  return n;
}

const svgRoot = (W, H, label) => svgNode("svg", { width: W, height: H, viewBox: `0 0 ${W} ${H}`, class: "viz", role: "img", "aria-label": label });
const pc1 = (v) => `${(v * 100).toFixed(1)}%`;

// ---- tooltip: rows = [{color, value, label}]
function showTip(x, y, title, rows) {
  let t = document.getElementById("tip");
  if (!t) { t = document.createElement("div"); t.id = "tip"; document.body.append(t); }
  const head = document.createElement("div");
  head.className = "muted";
  head.textContent = title;
  t.replaceChildren(head, ...rows.map(({ color, value, label }) => {
    const r = document.createElement("div"), b = document.createElement("b");
    if (color) { const k = document.createElement("i"); k.style.background = `var(${color})`; r.append(k); }
    b.textContent = value;
    r.append(b, ` ${label}`);
    return r;
  }));
  t.style.display = "block";
  t.style.left = `${Math.max(8, Math.min(x + 12, window.innerWidth - t.offsetWidth - 8))}px`;
  t.style.top = `${y - t.offsetHeight - 12 > 8 ? y - t.offsetHeight - 12 : y + 18}px`;
}

function hideTip() {
  const t = document.getElementById("tip");
  if (t) t.style.display = "none";
}

function withTip(mark, title, rows) {
  const at = () => { const b = mark.getBoundingClientRect(); return [b.left + b.width / 2, b.top]; };
  mark.addEventListener("pointermove", (e) => showTip(e.clientX, e.clientY, title, rows));
  mark.addEventListener("pointerdown", (e) => showTip(e.clientX, e.clientY, title, rows));
  mark.addEventListener("pointerleave", hideTip);
  mark.addEventListener("focus", () => showTip(...at(), title, rows));
  mark.addEventListener("blur", hideTip);
}

// ---- horizontal bars against one reference line. rows = [{label, value, color, tip}]
function barChart(target, rows, { label, max, ref, refLabel }) {
  drawChart(target, (W) => {
    const rowH = 34, top = 24, H = top + rows.length * rowH + 4, L = Math.min(190, Math.round(W * 0.42)), R = 50;
    const x = (v) => L + (v / max) * (W - L - R);
    const root = svgRoot(W, H, label);
    rows.forEach((r, i) => {
      const y = top + i * rowH, w = Math.max(4, x(r.value) - L);
      const g = svgNode("g", { class: "mark", tabindex: 0, "aria-label": `${r.label}: ${pc1(r.value)}` });
      g.append(svgNode("rect", { x: 0, y, width: W, height: rowH, fill: "transparent" }),
        svgNode("text", { x: 0, y: y + rowH / 2 + 4, class: "ink" }, r.label),
        svgNode("path", { d: `M${L},${y + 8}h${w - 4}a4,4 0 0 1 4,4v${rowH - 24}a4,4 0 0 1 -4,4h${4 - w}z`, fill: `var(${r.color})` }),
        svgNode("text", { x: L + w + 6, y: y + rowH / 2 + 4, class: "ink strong" }, pc1(r.value)));
      withTip(g, r.label, r.tip || [{ color: r.color, value: pc1(r.value), label: "" }]);
      root.append(g);
    });
    root.append(svgNode("line", { x1: L, x2: L, y1: top, y2: H - 4, class: "axis" }),
      svgNode("line", { x1: x(ref), x2: x(ref), y1: top - 6, y2: H - 4, class: "ref" }),
      svgNode("text", { x: x(ref), y: 12, "text-anchor": "middle" }, refLabel));
    return root;
  });
}

function yGrid(root, W, L, R, y, max, step) {
  for (let v = 0; v <= max + 1e-9; v += step) {
    root.append(svgNode("line", { x1: L, x2: W - R, y1: y(v), y2: y(v), class: v ? "gridline" : "axis" }),
      svgNode("text", { x: L - 6, y: y(v) + 4, "text-anchor": "end" }, `${Math.round(v * 100)}%`));
  }
}

// `left`: put the label at the start, for lines that begin later and end on the right
function refLine(root, W, L, R, y, ref, refLabel, left) {
  root.append(svgNode("line", { x1: L, x2: W - R, y1: y(ref), y2: y(ref), class: "ref" }),
    svgNode("text", { x: left ? L + 4 : W - R, y: y(ref) - 6, "text-anchor": left ? "start" : "end", class: "halo" }, refLabel));
}

// ---- columns with a natural order. cols = [{name, value, tip}]; only the first and last carry their number
function columnChart(target, cols, { label, max, step, ref, refLabel, color, xTitle }) {
  drawChart(target, (W) => {
    const H = 230, L = 36, R = 14, T = 16, B = 40, band = (W - L - R) / cols.length, bar = Math.min(24, band - 2);
    const y = (v) => T + (1 - v / max) * (H - T - B);
    const root = svgRoot(W, H, label);
    yGrid(root, W, L, R, y, max, step);
    cols.forEach((c, i) => {
      const x0 = L + i * band, left = x0 + (band - bar) / 2, h = Math.max(4, y(0) - y(c.value));
      const g = svgNode("g", { class: "mark", tabindex: 0, "aria-label": `${c.name}: ${pc1(c.value)}` });
      g.append(svgNode("rect", { x: x0, y: T, width: band, height: H - T - B, fill: "transparent" }),
        svgNode("path", { d: `M${left},${y(0)}v${4 - h}a4,4 0 0 1 4,-4h${bar - 8}a4,4 0 0 1 4,4v${h - 4}z`, fill: `var(${color})` }));
      if (i === 0 || i === cols.length - 1) g.append(svgNode("text", { x: i ? left : x0 + band / 2, y: y(c.value) - 6, "text-anchor": i ? "start" : "middle", class: "ink strong" }, pc1(c.value)));
      withTip(g, c.name, c.tip);
      root.append(g, svgNode("text", { x: x0 + band / 2, y: H - B + 16, "text-anchor": "middle" }, c.tick));
    });
    refLine(root, W, L, R, y, ref, refLabel);
    root.append(svgNode("text", { x: L + (W - L - R) / 2, y: H - 6, "text-anchor": "middle" }, xTitle));
    return root;
  });
}

const dayName = (iso) => new Date(`${iso}T12:00:00Z`).toLocaleDateString("en-IN", { day: "numeric", month: "short", timeZone: "UTC" });

// ---- lines over dates with a crosshair. series = [{name, color, values}] (null = nothing yet)
function trendChart(target, { label, dates, series, max, step, ref, refLabel }) {
  drawChart(target, (W) => {
    const H = 250, L = 36, R = 10, T = 14, B = 26, n = dates.length;
    const x = (i) => L + (i * (W - L - R)) / Math.max(1, n - 1), y = (v) => T + (1 - Math.min(v, max) / max) * (H - T - B);
    const root = svgRoot(W, H, label);
    root.setAttribute("tabindex", 0);
    yGrid(root, W, L, R, y, max, step);
    const ticks = Math.max(2, Math.min(6, Math.floor(W / 90)));
    for (let k = 0; k < ticks; k++) {
      const i = Math.round((k * (n - 1)) / (ticks - 1));
      root.append(svgNode("text", { x: x(i), y: H - 8, "text-anchor": k === 0 ? "start" : k === ticks - 1 ? "end" : "middle" }, dayName(dates[i])));
    }
    refLine(root, W, L, R, y, ref, W < 500 ? refLabel.split(" ")[0] : refLabel, true);   // the axis has the number
    series.forEach((s) => {
      const pts = s.values.map((v, i) => (v == null ? null : `${x(i).toFixed(1)},${y(v).toFixed(1)}`)).filter(Boolean);
      root.append(svgNode("polyline", { points: pts.join(" "), class: "line", stroke: `var(${s.color})` }));
      const last = s.values.reduce((a, v, i) => (v == null ? a : i), -1);
      if (last >= 0) root.append(svgNode("circle", { cx: x(last), cy: y(s.values[last]), r: 4, class: "dot", fill: `var(${s.color})` }));
    });
    const cross = svgNode("g", { class: "cross" });
    root.append(cross);
    let at = n - 1;
    const show = (i, px, py) => {
      at = Math.max(0, Math.min(n - 1, i));
      const live = series.filter((s) => s.values[at] != null);
      cross.replaceChildren(svgNode("line", { x1: x(at), x2: x(at), y1: T, y2: H - B, class: "axis" }),
        ...live.map((s) => svgNode("circle", { cx: x(at), cy: y(s.values[at]), r: 4, class: "dot", fill: `var(${s.color})` })));
      showTip(px, py, dayName(dates[at]), live.map((s) => ({ color: s.color, value: pc1(s.values[at]), label: s.name })).concat({ value: pc1(ref), label: refLabel.replace(/ ?[\d.]+%/, "") }));
    };
    const point = (e) => { const b = root.getBoundingClientRect(); show(Math.round(((e.clientX - b.left - L) / (W - L - R)) * (n - 1)), e.clientX, e.clientY); };
    const key = () => { const b = root.getBoundingClientRect(); show(at, b.left + x(at), b.top + T); };
    const off = () => { cross.replaceChildren(); hideTip(); };
    root.addEventListener("pointermove", point);
    root.addEventListener("pointerdown", point);
    root.addEventListener("pointerleave", off);
    root.addEventListener("focus", key);
    root.addEventListener("blur", off);
    root.addEventListener("keydown", (e) => {
      if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
      e.preventDefault();
      at = Math.max(0, Math.min(n - 1, at + (e.key === "ArrowLeft" ? -1 : 1)));
      key();
    });
    return root;
  });
}
