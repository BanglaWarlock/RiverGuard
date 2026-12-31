// SVG line charts and sparklines. No libraries: handover-friendly and works offline.
import { h, svg } from "./dom.js";
import { fmtClock, fmtShortDate } from "../core/time.js";

function niceTicks(min, max, count = 4) {
  if (min === max) { min -= 1; max += 1; }
  const raw = (max - min) / count;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map(m => m * mag).find(s => s >= raw) || raw;
  const first = Math.ceil(min / step) * step;
  const ticks = [];
  for (let v = first; v <= max + step * 1e-6; v += step) ticks.push(+v.toFixed(10));
  return ticks;
}

function segments(points, gapFactor) {
  if (points.length < 3) return [points];
  const dts = points.slice(1).map((p, i) => p.t - points[i].t).sort((a, b) => a - b);
  const limit = dts[Math.floor(dts.length / 2)] * gapFactor;       // a gap bigger than this is a break in the line
  const out = [[points[0]]];
  for (let i = 1; i < points.length; i++) {
    if (points[i].t - points[i - 1].t > limit) out.push([]);
    out[out.length - 1].push(points[i]);
  }
  return out;
}

// Which lines the user switched off, remembered per chart key so a refresh does not bring them back.
const hiddenStore = new Map();
const MANY = 12;                    // above this many lines a name legend is unreadable: hover identifies lines instead

/**
 * series: [{ name, color, points: [{t: ms, v: number}], width? }]   (points sorted by t)
 * opts:   { height, width, unit, yMin, yMax, thresholds: [{v, color, label}], area, gapFactor, key,
 *           band: { lo: points, hi: points, color }   a shaded min-max envelope behind the lines
 *           onZoom(t0, t1)                            drag across the chart to select a time window
 *           emptyText }
 * Few lines: the legend lists them (click = hide or show, double-click = only that one).
 * Many lines: no legend; the line nearest to the pointer is highlighted and named in the tooltip.
 * The chart keeps the same size whether or not there is anything to draw, so switching views does not jump.
 */
export function lineChart(series, opts = {}) {
  const wrap = h("div", { class: "chart" });
  const hidden = opts.key ? (hiddenStore.get(opts.key) || hiddenStore.set(opts.key, new Set()).get(opts.key)) : new Set();
  const plot = h("div", { class: "chart-plot" });
  const many = series.length > MANY;
  const legend = !many && (series.length > 1 || series[0]?.name) ? h("div", { class: "legend" }) : null;
  let focus = -1;                                   // legend item under the mouse
  wrap.append(plot);
  if (legend) wrap.append(legend);
  else if (many) wrap.append(h("div", { class: "legend muted" }, `${series.length} lines · point at a line to see which node it is`));

  const redraw = () => { plot.replaceChildren(draw(series, hidden, opts, focus)); if (legend) paintLegend(); };
  const paintLegend = () => {
    legend.replaceChildren(...series.map((s, i) => h("button", {
      type: "button", class: "legend-item" + (hidden.has(i) ? " off" : ""), title: "Click: hide or show · double-click: only this one",
      onclick: () => { hidden.has(i) ? hidden.delete(i) : hidden.add(i); redraw(); },
      ondblclick: () => { series.forEach((_, j) => (j === i ? hidden.delete(j) : hidden.add(j))); redraw(); },
      onmouseenter: () => { focus = i; plot.replaceChildren(draw(series, hidden, opts, focus)); },
      onmouseleave: () => { focus = -1; plot.replaceChildren(draw(series, hidden, opts, focus)); },
    }, h("span", { class: "dot", style: { background: s.color } }), s.name || "series")),
      ...(series.length > 2 ? [h("button", { type: "button", class: "legend-all", onclick: () => { hidden.size ? hidden.clear() : series.forEach((_, j) => hidden.add(j)); redraw(); } }, hidden.size ? "show all" : "hide all")] : []));
  };
  redraw();
  return wrap;
}

// A same-sized placeholder, so an empty chart does not collapse and the page does not jump.
function placeholder(opts, text) {
  const W = opts.width || 640, H = opts.height || 170;
  return h("div", { class: "chart-empty", style: { aspectRatio: `${W} / ${H}` } }, h("span", null, text));
}

function draw(allSeries, hidden, opts, focus) {
  const series = allSeries.map((s, i) => ({ ...s, i })).filter(s => !hidden.has(s.i));
  const W = opts.width || 640;                       // viewBox width: pick it close to the real pixel width so text stays readable
  const H = opts.height || 170;
  const m = { l: 44, r: 12, t: 10, b: 22 };
  const band = opts.band && opts.band.hi?.length ? opts.band : null;
  const all = [...series.flatMap(s => s.points), ...(band ? [...band.hi, ...band.lo] : [])].filter(p => isFinite(p.v));
  if (!allSeries.length || !all.length) {
    return placeholder(opts, !allSeries.length || !allSeries.some(s => s.points.length) ? (opts.emptyText || "No data in this range.") : "Every line is hidden. Click a name below to show it.");
  }
  const wrap = h("div", { class: "chart-inner" });

  const tMin = Math.min(...all.map(p => p.t)), tMax = Math.max(...all.map(p => p.t));
  let lo = opts.yMin ?? Math.min(...all.map(p => p.v)), hi = opts.yMax ?? Math.max(...all.map(p => p.v));
  if (opts.yMin == null && opts.thresholds) lo = Math.min(lo, 0);
  const pad = (hi - lo || 1) * 0.08;
  if (opts.yMax == null) hi += pad;
  if (opts.yMin == null && lo !== 0) lo -= pad;
  const x = t => m.l + (tMax === tMin ? (W - m.l - m.r) / 2 : ((t - tMin) / (tMax - tMin)) * (W - m.l - m.r));
  const y = v => m.t + (H - m.t - m.b) * (1 - (v - lo) / (hi - lo || 1));
  const path = seg => seg.map((p, i) => `${i ? "L" : "M"}${x(p.t).toFixed(1)},${y(p.v).toFixed(1)}`).join("");

  const g = svg("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart-svg", role: "img" });
  for (const v of niceTicks(lo, hi)) {
    g.append(svg("line", { x1: m.l, x2: W - m.r, y1: y(v), y2: y(v), class: "grid" }),
             svg("text", { x: m.l - 6, y: y(v) + 3, "text-anchor": "end", class: "tick" }, String(v)));
  }
  const spanH = (tMax - tMin) / 3600000;
  for (let i = 0; i <= 4; i++) {
    const t = tMin + ((tMax - tMin) * i) / 4;
    const label = spanH > 36 ? fmtShortDate(new Date(t)) : fmtClock(new Date(t));
    g.append(svg("text", { x: x(t), y: H - 6, "text-anchor": i === 0 ? "start" : i === 4 ? "end" : "middle", class: "tick" }, label));
  }
  for (const th of opts.thresholds || []) {
    if (th.v < lo || th.v > hi) continue;
    g.append(svg("line", { x1: m.l, x2: W - m.r, y1: y(th.v), y2: y(th.v), class: "threshold", stroke: th.color }),
             svg("text", { x: W - m.r - 2, y: y(th.v) - 3, "text-anchor": "end", class: "tick", fill: th.color }, th.label));
  }
  if (band) {                                         // envelope: top edge forwards, bottom edge backwards
    const top = band.hi.filter(p => isFinite(p.v)), bottom = band.lo.filter(p => isFinite(p.v)).reverse();
    if (top.length && bottom.length) g.append(svg("path", { d: `${path(top)}L${path(bottom).slice(1)}Z`, fill: band.color || "var(--accent)", "fill-opacity": 0.16 }));
  }
  const many = series.length > MANY;
  const lineEls = [];
  for (const s of series) {
    const faded = focus >= 0 && focus !== s.i;
    const els = [];
    for (const seg of segments(s.points.filter(p => isFinite(p.v)), opts.gapFactor || 4)) {
      if (!seg.length) continue;
      const d = path(seg);
      if (opts.area && series.length === 1 && !band)
        g.append(svg("path", { d: `${d}L${x(seg.at(-1).t).toFixed(1)},${y(lo)}L${x(seg[0].t).toFixed(1)},${y(lo)}Z`, fill: s.color, "fill-opacity": 0.12 }));
      const el = svg("path", { d, fill: "none", stroke: s.color, "stroke-width": focus === s.i ? 2.6 : (s.width || (many ? 1.1 : 1.8)), "stroke-linejoin": "round", opacity: faded ? 0.12 : (many && focus < 0 ? 0.75 : 1) });
      g.append(el); els.push(el);
    }
    lineEls.push(els);
  }
  const cursor = svg("line", { y1: m.t, y2: H - m.b, class: "cursor", style: { display: "none" } });
  const dots = series.map(s => svg("circle", { r: 3.5, fill: s.color, style: { display: "none" } }));
  const sel = svg("rect", { y: m.t, height: H - m.t - m.b, class: "zoom-sel", style: { display: "none" } });
  const catcher = svg("rect", { x: m.l, y: m.t, width: W - m.l - m.r, height: H - m.t - m.b, fill: "transparent", style: opts.onZoom ? { cursor: "crosshair" } : {} });
  g.append(sel, cursor, ...dots, catcher);

  const tip = h("div", { class: "chart-tip", style: { display: "none" } });
  const nearest = (pts, t) => {
    let a = 0, b = pts.length - 1;
    while (b - a > 1) { const mid = (a + b) >> 1; (pts[mid].t < t ? (a = mid) : (b = mid)); }
    return Math.abs(pts[a].t - t) <= Math.abs(pts[b].t - t) ? pts[a] : pts[b];
  };
  const toSvg = ev => { const box = g.getBoundingClientRect(); return { px: ((ev.clientX - box.left) / box.width) * W, py: ((ev.clientY - box.top) / box.height) * H, box }; };
  let dragFrom = null;

  catcher.addEventListener("pointerdown", ev => {
    if (!opts.onZoom) return;
    dragFrom = toSvg(ev).px; catcher.setPointerCapture(ev.pointerId);
  });
  catcher.addEventListener("pointermove", ev => {
    const { px, py, box } = toSvg(ev);
    if (dragFrom != null) {                          // selecting a window to zoom into
      const a = Math.max(m.l, Math.min(dragFrom, px)), b = Math.min(W - m.r, Math.max(dragFrom, px));
      sel.setAttribute("x", a); sel.setAttribute("width", Math.max(0, b - a)); sel.style.display = "";
      tip.style.display = "none";
      return;
    }
    const t = tMin + ((px - m.l) / (W - m.l - m.r)) * (tMax - tMin);
    let rows = [], refT = null;
    series.forEach((s, i) => {
      const pts = s.points.filter(p => isFinite(p.v));
      if (!pts.length) { dots[i].style.display = "none"; return; }
      const p = nearest(pts, t);
      rows.push({ i, s, p, dist: Math.abs(y(p.v) - py) });
    });
    if (!rows.length) return;
    refT = rows[0].p.t;
    rows.sort((a, b) => a.dist - b.dist);
    const shown = many || rows.length > 8 ? rows.slice(0, 5) : rows;      // with many lines show only those nearest the pointer
    dots.forEach(d => (d.style.display = "none"));
    shown.forEach(r => { dots[r.i].setAttribute("cx", x(r.p.t)); dots[r.i].setAttribute("cy", y(r.p.v)); dots[r.i].style.display = ""; });
    if (many) {                                     // highlight the nearest line
      const best = rows[0].s.i;
      series.forEach((s, i) => lineEls[i].forEach(el => { el.setAttribute("opacity", s.i === best ? 1 : 0.12); el.setAttribute("stroke-width", s.i === best ? 2.6 : 1.1); }));
    }
    cursor.setAttribute("x1", x(refT)); cursor.setAttribute("x2", x(refT)); cursor.style.display = "";
    tip.replaceChildren(...[h("div", { class: "tip-time" }, fmtShortDate(new Date(refT))),
      ...shown.map(r => h("div", null, h("span", { class: "dot", style: { background: r.s.color } }), `${r.s.name ? r.s.name + " " : ""}${r.p.v}${opts.unit || ""}`)),
      shown.length < rows.length ? h("div", { class: "tip-more" }, `+${rows.length - shown.length} more lines`) : null].filter(Boolean));
    tip.style.display = "";
    tip.style.left = Math.min((x(refT) / W) * box.width + 10, box.width - 160) + "px";
  });
  const leave = () => {
    cursor.style.display = "none"; tip.style.display = "none"; dots.forEach(d => (d.style.display = "none"));
    if (many) series.forEach((s, i) => lineEls[i].forEach(el => { el.setAttribute("opacity", 0.75); el.setAttribute("stroke-width", s.width || 1.1); }));
  };
  catcher.addEventListener("pointerleave", () => { if (dragFrom == null) leave(); });
  catcher.addEventListener("pointerup", ev => {
    if (dragFrom == null) return;
    const { px } = toSvg(ev), a = Math.min(dragFrom, px), b = Math.max(dragFrom, px);
    dragFrom = null; sel.style.display = "none";
    if (b - a > 10 && opts.onZoom) {                // ignore tiny drags (they are clicks)
      const toT = v => tMin + ((Math.max(m.l, Math.min(W - m.r, v)) - m.l) / (W - m.l - m.r)) * (tMax - tMin);
      opts.onZoom(Math.round(toT(a)), Math.round(toT(b)));
    }
  });
  wrap.append(g, tip);
  return wrap;
}

export function sparkline(points, color, w = 96, hgt = 24) {
  const pts = points.filter(p => isFinite(p.v));
  if (pts.length < 2) return h("span", { class: "muted" }, "—");
  const tMin = pts[0].t, tMax = pts.at(-1).t;
  const lo = Math.min(...pts.map(p => p.v)), hi = Math.max(...pts.map(p => p.v));
  const x = t => 1 + ((t - tMin) / (tMax - tMin || 1)) * (w - 2);
  const y = v => hgt - 2 - ((v - lo) / (hi - lo || 1)) * (hgt - 4);
  const d = pts.map((p, i) => `${i ? "L" : "M"}${x(p.t).toFixed(1)},${y(p.v).toFixed(1)}`).join("");
  return svg("svg", { viewBox: `0 0 ${w} ${hgt}`, width: w, height: hgt, class: "spark" },
    svg("path", { d, fill: "none", stroke: color, "stroke-width": 1.5, "stroke-linejoin": "round" }));
}

// n clearly different colours for charts with many lines (golden-angle hues).
export const palette = n => Array.from({ length: n }, (_, i) => `hsl(${Math.round((i * 137.508) % 360)} 62% ${i % 2 ? 42 : 50}%)`);
