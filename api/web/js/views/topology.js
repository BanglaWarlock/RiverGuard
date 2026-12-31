// Network graph: nodes and radio links drawn as a diagram. Each island is laid out on its own.
// Drag nodes to tidy (remembered), scroll to zoom, drag the background to pan, click a node to inspect it,
// shift-click another node to trace the route from the selected node to it.
import { h, svg } from "../components/dom.js";
import { state, on, select } from "../core/store.js";
import { floodById, nodeById } from "../core/data.js";
import { computeIslands } from "../core/islands.js";
import { linkPairs, linkColour } from "../core/links.js";
import { layoutGraph } from "../core/layout.js";
import { setTrace, clearTrace, traceHasEdge, packetAt } from "../core/trace.js";
import { floodLevel, gpsState, nodeStatus, num, shortId } from "../core/format.js";
import { ago } from "../core/time.js";
import { ageNow } from "../core/data.js";

const POS_KEY = "rg_graph_positions";
const R = 20;                                         // node radius
let root, host, tip, gHull, gEdge, gNode, gPacket, toolbar, banner, islandSel;
let view = { x: 0, y: 0, k: 1 };
let layout = { sig: "", positions: new Map(), boxes: [] };
let overrides = (() => { try { return JSON.parse(localStorage.getItem(POS_KEY) || "{}"); } catch { return {}; } })();
let islandFilter = "all", fitted = false, scheduled = false, anim = null, traceStart = 0, dragging = false;

const positions = () => {
  const out = new Map();
  layout.positions.forEach((p, id) => out.set(id, overrides[id] ? { ...overrides[id] } : { ...p }));
  return out;
};

function relayout(force = false) {
  const islands = computeIslands(), pairs = linkPairs();
  const sig = islands.map(i => i.members.join(",")).join("|") + "#" + pairs.map(p => p.key).join(",");
  if (!force && sig === layout.sig) return { islands, pairs };
  layout = { sig, ...layoutGraph(islands, pairs) };
  return { islands, pairs };
}

// Node positions as this tab draws them (so the History tab can use the same picture).
export function currentPositions() { relayout(); return positions(); }

function fit(ids) {
  const pos = positions();
  const pts = (ids || [...pos.keys()]).map(id => pos.get(id)).filter(Boolean);
  if (!pts.length || !host) return;
  const pad = 70, top = 60, w = host.clientWidth || 900, hh = host.clientHeight || 600;
  const minX = Math.min(...pts.map(p => p.x)) - pad, maxX = Math.max(...pts.map(p => p.x)) + pad;
  const minY = Math.min(...pts.map(p => p.y)) - pad - top, maxY = Math.max(...pts.map(p => p.y)) + pad;
  view.k = Math.min(1.6, Math.max(0.04, Math.min(w / (maxX - minX), hh / (maxY - minY))));
  view.x = w / 2 - ((minX + maxX) / 2) * view.k;
  view.y = hh / 2 - ((minY + maxY) / 2) * view.k;
  applyView();
}
const applyView = () => gWorld.setAttribute("transform", `translate(${view.x},${view.y}) scale(${view.k})`);
let gWorld;

function schedule() { if (!scheduled) { scheduled = true; requestAnimationFrame(() => { scheduled = false; render(); }); } }

function showTip(ev, html) {
  const box = host.getBoundingClientRect();
  tip.innerHTML = html;                               // html is built below from escaped values only
  tip.style.display = "block";
  tip.style.left = Math.min(box.width - 270, ev.clientX - box.left + 14) + "px";
  tip.style.top = Math.min(box.height - 110, ev.clientY - box.top + 12) + "px";
}
const hideTip = () => { tip.style.display = "none"; };
const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

function render() {
  if (!root || root.hidden) return;
  const { islands, pairs } = relayout();
  const pos = positions();
  if (!fitted && pos.size && host.clientWidth) { fitted = true; fit(); }   // first time there is something to show
  const sel = state.selected, trace = state.trace;
  const focusIsland = islands.find(i => i.id === islandFilter);
  const inFocus = id => !focusIsland || focusIsland.members.includes(id);

  syncToolbar(islands);
  [gHull, gEdge, gNode].forEach(g => g.replaceChildren());

  // island outlines
  islands.forEach(isl => {
    const pts = isl.members.map(id => pos.get(id)).filter(Boolean);
    if (!pts.length) return;
    const pad = 52, x0 = Math.min(...pts.map(p => p.x)) - pad, x1 = Math.max(...pts.map(p => p.x)) + pad;
    const y0 = Math.min(...pts.map(p => p.y)) - pad, y1 = Math.max(...pts.map(p => p.y)) + pad;
    gHull.append(svg("rect", { x: x0, y: y0, width: x1 - x0, height: y1 - y0, rx: 24, class: "g-hull" + (isl.loose ? " loose" : ""), opacity: inFocus(isl.members[0]) ? 1 : 0.3 }),
      svg("text", { x: x0 + 14, y: y0 + 20, class: "g-hull-label" }, `${isl.label.toUpperCase()} · ${isl.members.length}`));
  });

  // links, each half coloured by what its own end measured
  pairs.forEach(({ a, b, dirs, blocked, key }) => {
    const pa = pos.get(a), pb = pos.get(b);
    if (!pa || !pb) return;
    const onTrace = trace && traceHasEdge(a, b);
    const touches = sel && (a === sel || b === sel);
    const dim = (trace && !onTrace) || (!trace && sel && !touches) || (focusIsland && !(inFocus(a) && inFocus(b)));
    const dx = pb.x - pa.x, dy = pb.y - pa.y, len = Math.hypot(dx, dy) || 1, ux = dx / len, uy = dy / len;
    const mx = (pa.x + pb.x) / 2, my = (pa.y + pb.y) / 2, gap = Math.min(3, len * 0.05);
    const tipHtml = () => {
      const side = (x, y) => `${esc(x)} hears ${esc(y)}: ${dirs[x] ? `${num(dirs[x].ri, 0)} dBm · SNR ${num(dirs[x].sn, 1)} dB` : "<i>no report</i>"}`;
      return `<b>${esc(a)} ⇄ ${esc(b)}</b><br>${side(a, b)}<br>${side(b, a)}` + (blocked ? "<br><b style='color:#dc2626'>✕ disabled by the blacklist policy</b>" : "");
    };
    [[pa, a, mx - ux * gap, my - uy * gap], [pb, b, mx + ux * gap, my + uy * gap]].forEach(([p, id, ex, ey]) => {
      const line = svg("line", {
        x1: p.x, y1: p.y, x2: ex, y2: ey, class: "g-edge" + (onTrace ? " trace" : ""),
        stroke: blocked ? "#94a3b8" : linkColour(dirs[id]?.ri), opacity: dim ? 0.14 : blocked ? 0.5 : 1,
      });
      line.addEventListener("mousemove", ev => showTip(ev, tipHtml()));
      line.addEventListener("mouseleave", hideTip);
      gEdge.append(line);
    });
    if (blocked) {
      gEdge.append(svg("line", { x1: pa.x, y1: pa.y, x2: pb.x, y2: pb.y, class: "g-blocked", opacity: dim ? 0.2 : 1 }),
        svg("g", { transform: `translate(${mx},${my})`, opacity: dim ? 0.3 : 1 }, svg("circle", { r: 8, class: "g-x-bg" }), svg("text", { y: 3, "text-anchor": "middle", class: "g-x" }, "✕")));
    }
  });

  // nodes: fill = flood level, ring = radio status
  state.nodes.forEach(n => {
    const id = n.node_id, p = pos.get(id);
    if (!p) return;
    const lvl = floodLevel(floodById(id)?.wl_mm), st = nodeStatus(n);
    const onTrace = trace?.path.includes(id);
    const g = svg("g", { class: "g-node" + (sel === id ? " selected" : "") + (onTrace ? " on-trace" : "") + (trace?.dest === id ? " dest" : ""), transform: `translate(${p.x},${p.y})`, opacity: inFocus(id) ? (st === "quiet" ? 0.6 : 1) : 0.25 });
    g.append(svg("circle", { r: R, fill: lvl ? lvl.color : "var(--muted)", class: "g-node-c" + (st === "quiet" ? " quiet" : "") }),
      svg("text", { y: 4, "text-anchor": "middle", class: "g-node-t" }, shortId(id)));
    if (gpsState(floodById(id)) === "last-known") g.append(svg("circle", { r: R + 5, class: "g-lastknown" }));
    g.addEventListener("mousemove", ev => { if (!dragging) showTip(ev, `<b>${esc(id)}</b> · ${lvl ? lvl.label : "no flood data"}<br>Water ${num(floodById(id)?.wl_mm, 0, " mm")} · rain ${num(floodById(id)?.rain_mmph, 1, " mm/h")}<br>Heard ${ago(ageNow(n.last_seen_age_s, "nodes"))}<br><span style="opacity:.7">Click: inspect · Shift-click: trace route here</span>`); });
    g.addEventListener("mouseleave", hideTip);
    g.addEventListener("mousedown", ev => startDrag(ev, id));
    gNode.append(g);
  });

  // trace banner
  banner.hidden = !trace;
  if (trace) {
    banner.replaceChildren(h("b", null, `${trace.src} → ${trace.dest}`), ` ${trace.hops.length} hop${trace.hops.length === 1 ? "" : "s"}${trace.complete ? "" : " (incomplete: a routing table is missing)"}${trace.loop ? " (loop!)" : ""} `,
      h("button", { type: "button", class: "btn small", onclick: clearTrace }, "Clear"));
  }
  startAnim();
}

function startAnim() {
  if (anim) cancelAnimationFrame(anim), (anim = null);
  gPacket.replaceChildren();
  const trace = state.trace;
  if (!trace || trace.path.length < 2 || root.hidden) return;
  const dot = svg("circle", { r: 6, class: "g-packet" });
  gPacket.append(dot);
  const tick = now => {
    if (!state.trace || root.hidden) return;
    const pos = positions(), pts = state.trace.path.map(id => pos.get(id)).filter(Boolean);
    const at = packetAt(pts, Math.max(0, now - traceStart));
    if (at) { dot.setAttribute("cx", at.x); dot.setAttribute("cy", at.y); }
    anim = requestAnimationFrame(tick);
  };
  anim = requestAnimationFrame(tick);
}

function startDrag(ev, id) {
  ev.preventDefault(); ev.stopPropagation();
  const start = { x: ev.clientX, y: ev.clientY }, base = positions().get(id);
  let moved = false;
  const move = e => {
    if (!moved && Math.hypot(e.clientX - start.x, e.clientY - start.y) < 4) return;
    moved = dragging = true;
    overrides[id] = { x: base.x + (e.clientX - start.x) / view.k, y: base.y + (e.clientY - start.y) / view.k };
    hideTip(); schedule();
  };
  const up = e => {
    window.removeEventListener("mousemove", move); window.removeEventListener("mouseup", up);
    dragging = false;
    if (moved) { try { localStorage.setItem(POS_KEY, JSON.stringify(overrides)); } catch { /* storage full or blocked: positions just are not remembered */ } schedule(); return; }
    if (e.shiftKey && state.selected && state.selected !== id) setTrace(state.selected, id);   // shift-click: trace selected -> this
    else select(id);
  };
  window.addEventListener("mousemove", move); window.addEventListener("mouseup", up);
}

function syncToolbar(islands) {
  const want = ["all", ...islands.map(i => i.id)].join("|");
  if (islandSel.dataset.opts !== want) {
    islandSel.dataset.opts = want;
    islandSel.replaceChildren(h("option", { value: "all" }, `All islands (${islands.length})`), ...islands.map(i => h("option", { value: i.id }, `${i.label} (${i.members.length})`)));
  }
  if (!islands.some(i => i.id === islandFilter)) islandFilter = "all";
  islandSel.value = islandFilter;
}

export default {
  mount(el) {
    root = el;
    host = h("div", { class: "graph" });
    const s = svg("svg", { class: "graph-svg" });
    gWorld = svg("g", {}); gHull = svg("g", {}); gEdge = svg("g", {}); gNode = svg("g", {}); gPacket = svg("g", {});
    gWorld.append(gHull, gEdge, gNode, gPacket); s.append(gWorld);
    tip = h("div", { class: "graph-tip", style: { display: "none" } });
    islandSel = h("select", { onchange: e => { islandFilter = e.target.value; const isl = computeIslands().find(i => i.id === islandFilter); fit(isl?.members); render(); } });
    banner = h("div", { class: "trace-banner", hidden: true });
    toolbar = h("div", { class: "toolbar" },
      h("label", { class: "check" }, "Island", islandSel),
      h("button", { type: "button", class: "btn small", title: "Fit everything in view", onclick: () => { islandFilter = "all"; fit(); render(); } }, "Fit"),
      h("button", { type: "button", class: "btn small", title: "Forget dragged positions and lay the graph out again", onclick: () => { overrides = {}; localStorage.removeItem(POS_KEY); relayout(true); fit(); render(); } }, "Re-layout"));
    host.append(s, toolbar, banner, tip, h("div", { class: "legend-box" },
      h("div", null, h("b", null, "Node colour = flood")), ...[["lvl0", "Dry"], ["lvl1", "Watch"], ["lvl2", "Warning"], ["lvl3", "Flood"]].map(([c, t]) => h("div", null, h("span", { class: "dot", style: { background: `var(--${c})` } }), t)),
      h("div", { class: "lg-head" }, h("b", null, "Link halves = signal at that end")),
      ...[["#16a34a", "strong"], ["#f59e0b", "fair"], ["#ef4444", "weak"], ["#94a3b8", "no report / disabled"]].map(([c, t]) => h("div", null, h("span", { class: "dot", style: { background: c } }), t)),
      h("div", { class: "lg-head muted" }, "Drag nodes · scroll to zoom · shift-click to trace")));
    root.append(host);

    // pan and zoom
    s.addEventListener("mousedown", ev => {
      if (ev.target.closest(".g-node")) return;
      const start = { x: ev.clientX, y: ev.clientY, vx: view.x, vy: view.y };
      host.classList.add("panning");
      const move = e => { view.x = start.vx + e.clientX - start.x; view.y = start.vy + e.clientY - start.y; applyView(); };
      const up = e => { window.removeEventListener("mousemove", move); window.removeEventListener("mouseup", up); host.classList.remove("panning"); if (Math.hypot(e.clientX - start.x, e.clientY - start.y) < 4 && !state.trace) select(null); };
      window.addEventListener("mousemove", move); window.addEventListener("mouseup", up);
    });
    s.addEventListener("wheel", ev => {
      ev.preventDefault();
      const box = s.getBoundingClientRect(), mx = ev.clientX - box.left, my = ev.clientY - box.top;
      const k = Math.min(3, Math.max(0.04, view.k * (ev.deltaY < 0 ? 1.15 : 1 / 1.15)));
      view.x = mx - (mx - view.x) * (k / view.k); view.y = my - (my - view.y) * (k / view.k); view.k = k; applyView();
    }, { passive: false });

    ["nodes", "flood", "topology", "blacklists", "selected", "trace", "layout"].forEach(t => on(t, schedule));
    on("trace", () => { traceStart = performance.now(); });
    window.addEventListener("resize", schedule);
  },
  show() {
    render();
  },
  hide() { if (anim) cancelAnimationFrame(anim), (anim = null); },
};

// Shared with the Routing tab, so a node dragged there stays put here too.
export function setPosition(id, pos) { overrides[id] = { x: pos.x, y: pos.y }; }
export function savePositions() { try { localStorage.setItem(POS_KEY, JSON.stringify(overrides)); } catch { /* blocked or full: positions just are not remembered */ } }
