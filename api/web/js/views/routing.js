// Routing tab: replay how the mesh's routes changed. A scrubber picks a moment; /topology?at= rebuilds the
// network as it was then. Route changes and blacklist policies of the range play out in feeds beside it.
//   scope  = which islands to look at (all, one, or a custom set); it filters the graph, the feeds and the CSVs
//   range  = the time window of the scrubber; the CSVs cover the same window
import { h, svg } from "../components/dom.js";
import { state, on, select } from "../core/store.js";
import { get } from "../core/api.js";
import { button, empty } from "../components/ui.js";
import { linkPairs } from "../core/links.js";
import { computeIslands } from "../core/islands.js";
import { currentPositions, setPosition, savePositions } from "./topology.js";
import { shortId } from "../core/format.js";
import { fmtDateTime, fmtShortDate, parseTs } from "../core/time.js";
import { downloadCsv, downloadJson, stamp } from "../core/export.js";
import { rangePicker } from "../components/rangePicker.js";

const SPEEDS = [["1", "1×"], ["4", "4×"], ["16", "16×"]];
const R = 17, ROW = 60, URL_IDS_MAX = 150, EVENT_CAP = 20000;

let root, graphHost, stripHost, sliderEl, clockEl, chipsEl, policyEl, feedTabs, feedBox, playBtn, noteEl, scopeSel, customBox, picker;
let cfg = { speed: "4", scope: "all", custom: new Set(), islandQuery: "", tab: "changes" };
const rangeState = { range: "24h" };
let from = 0, to = 0, t = 0;
let events = [], versions = [], snap = null, diff = null, focusNode = null, snapCache = new Map();
let playTimer = null, inflight = false, wantT = null, loadSeq = 0, view = null, viewKey = "", curIdx = { changes: -2, policies: -2 };
const rows = { changes: [], policies: [] };         // the feed rows currently on screen, same order as the data

const iso = ms => new Date(ms).toISOString();

// ---- scope: which nodes are in view
const islands = () => computeIslands();
function scopeIslands() {
  const all = islands();
  if (cfg.scope === "all") return all;
  if (cfg.scope === "custom") return all.filter(i => cfg.custom.has(i.id));
  return all.filter(i => i.id === cfg.scope);
}
const scopeNodes = () => (cfg.scope === "all" ? null : new Set(scopeIslands().flatMap(i => i.members)));
const inScope = (id, set = scopeNodes()) => !set || set.has(id);
const scopeLabel = () => (cfg.scope === "all" ? "all islands" : scopeIslands().map(i => i.label).join(" + ") || "nothing selected");
const slug = () => scopeLabel().replace(/\W+/g, "_");

// ---- loading
async function loadRange() {
  const mine = ++loadSeq;
  stop();
  [from, to] = picker.window();
  noteEl.textContent = "Loading…";
  const ids = scopeNodes();
  try {
    const [ev, bl] = await Promise.all([
      get("/route-changes", { from: iso(from), to: iso(to), kind: "change", order: "asc", limit: EVENT_CAP, fields: "node_id,timestamp,s,kind,added,removed,rerouted", ...(ids && ids.size <= URL_IDS_MAX ? { node_id: [...ids] } : {}) }),
      get("/blacklists", { from: iso(from), to: iso(to), order: "asc", limit: 5000 }),
    ]);
    if (mine !== loadSeq) return;
    events = ev.map(e => ({ ...e, ms: +parseTs(e.timestamp) })).filter(e => inScope(e.node_id, ids)).sort((a, b) => a.ms - b.ms);
    versions = relevantVersions(bl.map(b => ({ ...b, ms: +parseTs(b.timestamp) })).sort((a, b) => a.ms - b.ms), ids);
    snapCache.clear();
    noteEl.textContent = ev.length >= EVENT_CAP ? `Showing the first ${EVENT_CAP.toLocaleString()} route changes of this range.` : "";
    sliderEl.min = from; sliderEl.max = to; sliderEl.step = 1000;
    paintStrip(); paintFeeds();
    await seek(to);
  } catch {
    if (mine === loadSeq) noteEl.textContent = "Could not load routing history.";
  }
}

// A policy matters to the scope when it disables a link there, or when it lifted one that was there.
function relevantVersions(list, ids) {
  if (!ids) return list;
  const touches = edges => (edges || []).some(e => ids.has(e[0]) || ids.has(e[1]));
  const prev = new Map();
  return list.filter(v => {
    const keep = touches(v.edges) || touches(prev.get(v.network));
    prev.set(v.network, v.edges);
    return keep;
  });
}

async function snapshotAt(ms) {
  const key = Math.round(ms / 1000);
  if (snapCache.has(key)) return snapCache.get(key);
  const data = await get("/topology", { at: iso(key * 1000) });
  snapCache.set(key, data);
  if (snapCache.size > 80) snapCache.delete(snapCache.keys().next().value);
  return data;
}

// Move to time `ms`. withDiff compares with the instant before, which shows what a single event changed.
async function seek(ms, withDiff = false) {
  t = Math.min(to, Math.max(from, ms));
  sliderEl.value = t;
  clockEl.textContent = fmtDateTime(new Date(t));
  paintCursor(); syncFeeds();
  if (inflight) { wantT = { ms: t, withDiff }; return; }       // coalesce: only the newest wanted moment is fetched
  inflight = true;
  try {
    const [now, before] = await Promise.all([snapshotAt(t), withDiff ? snapshotAt(t - 1000) : null]);
    snap = now;
    diff = before ? diffOf(before, now) : null;
    paintGraph(); paintSummary();
  } catch { chipsEl.replaceChildren(empty("Could not rebuild the network at this time.")); }
  finally {
    inflight = false;
    if (wantT) { const w = wantT; wantT = null; seek(w.ms, w.withDiff); }
  }
}

function diffOf(a, b) {
  const pa = linkPairs(a), pb = linkPairs(b);
  const ka = new Set(pa.map(p => p.key)), kb = new Set(pb.map(p => p.key));
  return { added: new Set([...kb].filter(k => !ka.has(k))), removed: new Set([...ka].filter(k => !kb.has(k))), removedPairs: pa.filter(p => !kb.has(p.key)) };
}

// ---- timeline strip
function paintStrip() {
  const W = 1000, H = 64, m = 4, B = 80, span = to - from || 1;
  const x = ms => m + ((ms - from) / span) * (W - 2 * m);
  const counts = new Array(B).fill(0);
  events.forEach(e => { counts[Math.min(B - 1, Math.floor(((e.ms - from) / span) * B))]++; });
  const top = Math.max(1, ...counts);
  const g = svg("svg", { viewBox: `0 0 ${W} ${H}`, class: "strip-svg", preserveAspectRatio: "none" });
  g.append(svg("rect", { x: 0, y: 0, width: W, height: H, class: "strip-bg" }));
  counts.forEach((c, i) => { if (c) g.append(svg("rect", { x: m + (i * (W - 2 * m)) / B + 1, width: (W - 2 * m) / B - 2, y: H - 14 - (c / top) * (H - 30), height: (c / top) * (H - 30), class: "strip-bar" })); });
  versions.forEach(v => g.append(svg("path", { d: `M${x(v.ms)},4 l6,7 l-6,7 l-6,-7 z`, class: "strip-version" }, svg("title", {}, `${v.network} policy #${v.sequence}`))));
  for (let i = 0; i <= 4; i++) {
    const ms = from + (span * i) / 4;
    g.append(svg("text", { x: x(ms), y: H - 3, class: "strip-tick", "text-anchor": i === 0 ? "start" : i === 4 ? "end" : "middle" }, fmtShortDate(new Date(ms))));
  }
  g.append(svg("line", { class: "strip-cursor", y1: 0, y2: H }));
  const pick = ev => { const r = g.getBoundingClientRect(); seek(from + Math.min(1, Math.max(0, (ev.clientX - r.left) / r.width)) * span); };
  g.addEventListener("pointerdown", ev => { stop(); pick(ev); g.setPointerCapture(ev.pointerId); g.onpointermove = pick; });
  g.addEventListener("pointerup", () => { g.onpointermove = null; });
  stripHost.replaceChildren(g, h("div", { class: "strip-legend" }, h("span", { class: "dot", style: { background: "var(--accent)" } }), `${events.length.toLocaleString()} route changes`, h("span", { class: "dot diamond", style: { background: "var(--lvl3)" } }), `${versions.length} blacklist policies`, h("span", { class: "muted" }, ` · scope: ${scopeLabel()}`)));
}
function paintCursor() {
  const c = stripHost.querySelector(".strip-cursor");
  if (!c) return;
  const X = 4 + ((t - from) / (to - from || 1)) * 992;
  c.setAttribute("x1", X); c.setAttribute("x2", X);
}

// ---- snapshot graph (nodes can be dragged; positions are shared with the Topology tab)
function paintGraph() {
  const pos = currentPositions();
  const scope = scopeIslands(), ids = new Set(scope.flatMap(i => i.members).filter(id => pos.has(id)));
  if (!ids.size) { graphHost.replaceChildren(empty(state.nodes.length ? "No island selected." : "Waiting for the node list…")); return; }
  // The frame only changes when the scope changes (or a dragged node leaves it), so dragging never makes the picture jump.
  const key = [...ids].sort().join(",");
  if (!view || key !== viewKey) { view = frameOf(ids, pos); viewKey = key; }
  const bounds = view;
  const g = svg("svg", { viewBox: `${bounds.x0} ${bounds.y0} ${bounds.x1 - bounds.x0} ${bounds.y1 - bounds.y0}`, class: "hist-svg" });
  const pairs = linkPairs(snap).filter(p => ids.has(p.a) && ids.has(p.b));
  const present = new Set((snap?.nodes || []).map(n => n.node_id));

  scope.forEach(isl => {                            // island outlines
    const mp = isl.members.map(id => pos.get(id)).filter(Boolean);
    if (!mp.length) return;
    const q = 46, x0 = Math.min(...mp.map(p => p.x)) - q, y0 = Math.min(...mp.map(p => p.y)) - q;
    g.append(svg("rect", { x: x0, y: y0, width: Math.max(...mp.map(p => p.x)) + q - x0, height: Math.max(...mp.map(p => p.y)) + q - y0, rx: 22, class: "g-hull" + (isl.loose ? " loose" : "") }),
      svg("text", { x: x0 + 12, y: y0 + 18, class: "g-hull-label" }, `${isl.label.toUpperCase()} · ${isl.members.length}`));
  });
  (diff?.removedPairs || []).filter(p => ids.has(p.a) && ids.has(p.b)).forEach(p => { const a = pos.get(p.a), b = pos.get(p.b); g.append(svg("line", { x1: a.x, y1: a.y, x2: b.x, y2: b.y, class: "h-edge removed" })); });
  pairs.forEach(p => {
    const a = pos.get(p.a), b = pos.get(p.b);
    const via = Math.max(...Object.values(p.dirs).map(d => d.routes_via || 1), 1);
    const line = svg("line", { x1: a.x, y1: a.y, x2: b.x, y2: b.y, class: "h-edge" + (p.blocked ? " blocked" : "") + (diff?.added.has(p.key) ? " added" : ""), "stroke-width": p.blocked ? 3 : Math.min(8, 2.5 + Math.log2(via)) });
    line.append(svg("title", {}, `${p.a} ⇄ ${p.b}${p.blocked ? " (disabled)" : ` · carries routes to ${via} destination${via === 1 ? "" : "s"}`}`));
    g.append(line);
    if (p.blocked) g.append(svg("g", { transform: `translate(${(a.x + b.x) / 2},${(a.y + b.y) / 2})` }, svg("circle", { r: 8, class: "g-x-bg" }), svg("text", { y: 3, "text-anchor": "middle", class: "g-x" }, "✕")));
  });
  const recent = new Set(events.filter(e => e.ms <= t && e.ms > t - 120000).map(e => e.node_id));
  ids.forEach(id => {
    const p = pos.get(id), connected = pairs.some(q => q.a === id || q.b === id);
    const node = svg("g", { class: "h-node" + (present.has(id) && connected ? "" : " absent") + (focusNode === id ? " focus" : "") + (recent.has(id) ? " recent" : ""), transform: `translate(${p.x},${p.y})` },
      svg("circle", { r: R, class: "h-node-c" }), svg("text", { y: 4, "text-anchor": "middle", class: "h-node-t" }, shortId(id)),
      svg("title", {}, id + (connected ? "" : " (no links at this time)") + " · drag to move, click to inspect"));
    node.addEventListener("pointerdown", ev => startDrag(ev, id, g));
    g.append(node);
  });
  graphHost.replaceChildren(g);
}

function frameOf(ids, pos, base = null) {
  const pts = [...ids].map(id => pos.get(id)).filter(Boolean), pad = 70;
  const f = { x0: Math.min(...pts.map(p => p.x)) - pad, x1: Math.max(...pts.map(p => p.x)) + pad, y0: Math.min(...pts.map(p => p.y)) - pad, y1: Math.max(...pts.map(p => p.y)) + pad };
  return base ? { x0: Math.min(base.x0, f.x0), x1: Math.max(base.x1, f.x1), y0: Math.min(base.y0, f.y0), y1: Math.max(base.y1, f.y1) } : f;
}

function startDrag(ev, id, g) {
  ev.preventDefault(); ev.stopPropagation();
  const origin = { x: ev.clientX, y: ev.clientY };
  const vb = g.viewBox.baseVal;
  const rect = g.getBoundingClientRect(), start = currentPositions().get(id);
  const scale = Math.max(vb.width / rect.width, vb.height / rect.height);        // units per pixel (the picture is letterboxed, so the tighter side decides)
  let moved = false, raf = 0;
  const move = e => {
    if (!moved && Math.hypot(e.clientX - origin.x, e.clientY - origin.y) < 4) return;
    moved = true;
    setPosition(id, { x: start.x + (e.clientX - origin.x) * scale, y: start.y + (e.clientY - origin.y) * scale });
    if (!raf) raf = requestAnimationFrame(() => { raf = 0; paintGraph(); });
  };
  const up = () => {
    window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up);
    if (moved) { savePositions(); view = frameOf([...scopeIslands().flatMap(i => i.members)].filter(m => currentPositions().has(m)), currentPositions(), view); paintGraph(); } else select(id);
  };
  window.addEventListener("pointermove", move); window.addEventListener("pointerup", up);
}

function paintSummary() {
  if (!snap) return;
  const ids = new Set(scopeIslands().flatMap(i => i.members));
  const pairs = linkPairs(snap).filter(p => ids.has(p.a) && ids.has(p.b));
  const blocked = pairs.filter(p => p.blocked).length;
  const linked = new Set(pairs.flatMap(p => [p.a, p.b]));
  chipsEl.replaceChildren(
    h("span", { class: "chip" }, h("b", null, linked.size), " nodes linked"),
    h("span", { class: "chip" }, h("b", null, pairs.length - blocked), " links in use"),
    h("span", { class: "chip" + (blocked ? " warn" : "") }, h("b", null, blocked), " disabled"),
    diff ? h("span", { class: "chip accent" }, `This change: ${diff.added.size} new link${diff.added.size === 1 ? "" : "s"} (green) · ${diff.removed.size} gone (red dashed)`) : null);
  const policies = snap.blacklists || [];
  policyEl.replaceChildren(...(policies.length
    ? policies.map(b => h("span", { class: "policy" }, h("b", null, b.network), ` #${b.sequence}: `, (b.edges || []).length ? b.edges.map(e => e.join("–")).join(", ") : "nothing disabled"))
    : [h("span", { class: "muted" }, "No blacklist policy yet at this time.")]));
}

// ---- feeds: every event of the range, in time order, scrolled to follow the playhead
const nameOf = r => (r?.n ? `${r.n}${r.h != null ? ` (${r.h} hop${r.h === 1 ? "" : "s"})` : ""}` : "—");
function describe(e) {
  const parts = [];
  if (e.added?.length) parts.push("new routes: " + e.added.join(", "));
  if (e.removed?.length) parts.push("lost: " + e.removed.join(", "));
  if (e.rerouted?.length) parts.push("rerouted: " + e.rerouted.map(r => `${r.d} via ${nameOf(r.from)} → ${nameOf(r.to)}`).join("; "));
  return parts.join(" · ") || "—";
}
const policyText = v => ((v.edges || []).length ? "disabled: " + v.edges.map(e => e.join("–")).join(", ") : "nothing disabled");

function paintFeeds() {
  feedTabs.replaceChildren(
    h("button", { type: "button", class: cfg.tab === "changes" ? "active" : "", onclick: () => setTab("changes") }, `Route changes · ${events.length.toLocaleString()}`),
    h("button", { type: "button", class: cfg.tab === "policies" ? "active" : "", onclick: () => setTab("policies") }, `Blacklist policies · ${versions.length}`));
  const list = cfg.tab === "changes" ? events : versions;
  const spacer = () => h("div", { class: "feed-spacer" });
  rows[cfg.tab] = list.map(item => cfg.tab === "changes"
    ? h("div", { class: "feed-row future", onclick: () => { stop(); focusNode = item.node_id; seek(item.ms, true); } },
        h("div", { class: "feed-head" }, h("b", null, item.node_id), h("span", null, fmtDateTime(new Date(item.ms)))), h("div", { class: "feed-text" }, describe(item)))
    : h("div", { class: "feed-row future", onclick: () => { stop(); seek(item.ms); } },
        h("div", { class: "feed-head" }, h("b", null, `${item.network} #${item.sequence}`), h("span", null, fmtDateTime(new Date(item.ms)))), h("div", { class: "feed-text" }, policyText(item))));
  feedBox.replaceChildren(spacer(), ...(rows[cfg.tab].length ? rows[cfg.tab] : [empty(cfg.tab === "changes" ? "No route changes in this range for this scope." : "No blacklist policy changes in this range for this scope.")]), spacer());
  curIdx[cfg.tab] = -2;
  syncFeeds();
}
function setTab(tab) { cfg.tab = tab; paintFeeds(); }

// Mark rows as happened / upcoming and scroll the current one to the middle of the box.
function syncFeeds() {
  const list = cfg.tab === "changes" ? events : versions, els = rows[cfg.tab];
  if (!els?.length) return;
  let idx = -1;
  { let lo = 0, hi = list.length - 1; while (lo <= hi) { const mid = (lo + hi) >> 1; if (list[mid].ms <= t + 500) { idx = mid; lo = mid + 1; } else hi = mid - 1; } }
  const prev = curIdx[cfg.tab];
  if (prev === -2) els.forEach((el, i) => { el.classList.toggle("future", i > idx); el.classList.toggle("current", i === idx); });
  else if (idx !== prev) {
    const a = Math.min(idx, prev), b = Math.max(idx, prev);
    for (let i = Math.max(0, a); i <= Math.min(els.length - 1, b); i++) { els[i].classList.toggle("future", i > idx); els[i].classList.toggle("current", i === idx); }
  }
  curIdx[cfg.tab] = idx;
  const half = feedBox.clientHeight / 2;
  feedBox.querySelectorAll(".feed-spacer").forEach(s => (s.style.height = Math.max(0, half - ROW / 2) + "px"));
  feedBox.scrollTop = Math.max(0, idx) * ROW;        // the spacer above puts row `idx` in the middle
}

// ---- stepping, playing, exporting
function step(dir) {
  stop();
  const target = dir > 0 ? events.find(e => e.ms > t + 500) : [...events].reverse().find(e => e.ms < t - 500);
  if (target) { focusNode = target.node_id; seek(target.ms, true); }
}
function stop() { clearInterval(playTimer); playTimer = null; if (playBtn) playBtn.textContent = "▶ Play"; }
function play() {
  if (playTimer) return stop();
  focusNode = null; diff = null;
  if (t >= to - 1000) t = from;
  playBtn.textContent = "❚❚ Pause";
  const perTick = ((to - from) / (40000 / 150)) * Number(cfg.speed);     // whole range in ~40 s at 1x
  playTimer = setInterval(() => { if (t >= to) return stop(); seek(t + perTick); }, 150);
}
const islandOf = id => islands().find(i => i.members.includes(id))?.label || "";
function exportChanges() {
  downloadCsv(`route_changes_${slug()}_${picker.label()}_${stamp()}.csv`, events.map(e => ({ time: e.timestamp, island: islandOf(e.node_id), node_id: e.node_id, sequence: e.s, added: (e.added || []).join(" "), removed: (e.removed || []).join(" "), rerouted: (e.rerouted || []).map(r => `${r.d}: ${nameOf(r.from)} -> ${nameOf(r.to)}`).join("; ") })));
}
function exportPolicies() {
  downloadCsv(`blacklist_policies_${slug()}_${picker.label()}_${stamp()}.csv`, versions.map(v => ({ time: v.timestamp, network: v.network, sequence: v.sequence, edges_disabled: (v.edges || []).map(e => e.join("-")).join(" "), scope: scopeLabel() })));
}

function exportJson() {
  const strip = ({ ms, ...rest }) => rest;
  downloadJson(`routing_${slug()}_${picker.label()}_${stamp()}.json`, {
    scope: scopeLabel(),
    islands: scopeIslands().map(i => ({ id: i.id, label: i.label, nodes: i.members })),
    range: { from: iso(from), to: iso(to) },
    route_changes: events.map(strip), blacklist_policies: versions.map(strip),
  });
}

// ---- controls
const sel = (value, options, onchange) => h("select", { onchange: e => onchange(e.target.value) }, options.map(([v, l]) => h("option", { value: v, selected: v === value }, l)));
function syncScopeOptions() {
  const list = islands();
  const want = list.map(i => i.id).join("|");
  if (scopeSel.dataset.opts === want) return;
  scopeSel.dataset.opts = want;
  scopeSel.replaceChildren(h("option", { value: "all" }, `All islands (${list.length})`), ...list.map(i => h("option", { value: i.id }, `${i.label} (${i.members.length})`)), h("option", { value: "custom" }, "Custom selection…"));
  scopeSel.value = cfg.scope;
  buildCustomPicker();
}

// "Custom selection": tick any islands. The search matches an island's name or any node inside it.
function buildCustomPicker() {
  const list = islands();
  const summary = h("summary", null, "");
  const checks = h("div", { class: "island-checks-list" });
  const shown = () => { const q = cfg.islandQuery.trim().toLowerCase(); return list.filter(i => !q || i.label.toLowerCase().includes(q) || i.members.some(m => m.toLowerCase().includes(q))); };
  const refreshSummary = () => { summary.textContent = `${cfg.custom.size} of ${list.length} island${list.length === 1 ? "" : "s"} chosen`; };
  const paintChecks = () => {
    const rows = shown();
    checks.replaceChildren(...(rows.length ? rows.map(i => h("label", { class: "check" }, h("input", { type: "checkbox", checked: cfg.custom.has(i.id), onchange: e => { e.target.checked ? cfg.custom.add(i.id) : cfg.custom.delete(i.id); refreshSummary(); changeScope(); } }), ` ${i.label} (${i.members.length})`)) : [h("span", { class: "muted" }, "No island matches.")]));
  };
  const search = h("input", { type: "search", class: "search", placeholder: "Search island or node…", value: cfg.islandQuery, oninput: e => { cfg.islandQuery = e.target.value; paintChecks(); } });
  const bulk = h("div", { class: "island-bulk" },
    button("Select shown", () => { shown().forEach(i => cfg.custom.add(i.id)); paintChecks(); refreshSummary(); changeScope(); }, "small"),
    button("Clear", () => { cfg.custom.clear(); paintChecks(); refreshSummary(); changeScope(); }, "small"));
  customBox.replaceChildren(summary, h("div", { class: "island-checks" }, search, bulk, checks));
  refreshSummary(); paintChecks();
}
let scopeTimer = null;
function changeScope() { clearTimeout(scopeTimer); scopeTimer = setTimeout(() => loadRange(), 250); }

export default {
  mount(el) {
    root = el;
    sliderEl = h("input", { type: "range", class: "scrub", oninput: e => { stop(); seek(Number(e.target.value)); } });
    clockEl = h("span", { class: "hist-clock" }, "—");
    playBtn = button("▶ Play", play, "");
    noteEl = h("span", { class: "muted small-note" });
    scopeSel = h("select", { title: "Which islands to show. The graph, the feeds and the CSV files all follow this.", onchange: e => { cfg.scope = e.target.value; customBox.hidden = cfg.scope !== "custom"; loadRange(); } });
    customBox = h("details", { class: "island-picker", hidden: true });
    picker = rangePicker({ presets: ["6h", "24h", "3d", "7d", "30d"], state: rangeState, onChange: () => loadRange() });
    const bar = h("div", { class: "toolbar-row wrap" },
      h("label", { class: "check" }, "Show", scopeSel), customBox,
      picker.el,
      button("◀ Previous change", () => step(-1), "small"), playBtn, button("Next change ▶", () => step(1), "small"),
      h("label", { class: "check" }, "Speed", sel(cfg.speed, SPEEDS, v => { cfg.speed = v; if (playTimer) { stop(); play(); } })),
      button("Now", () => { stop(); focusNode = null; seek(to); }, "small"),
      h("span", { class: "spacer" }), clockEl,
      button("Changes CSV", exportChanges, "small"), button("Policies CSV", exportPolicies, "small"), button("JSON", exportJson, "small"));
    graphHost = h("div", { class: "hist-graph" });
    stripHost = h("div", { class: "strip" });
    chipsEl = h("div", { class: "chips" });
    policyEl = h("div", { class: "hist-policies" });
    feedTabs = h("div", { class: "feed-tabs seg-mini" });
    feedBox = h("div", { class: "feed" });
    root.append(bar, noteEl,
      h("div", { class: "card hist-main" }, stripHost, sliderEl,
        h("div", { class: "hist-body" },
          h("div", { class: "hist-left" }, chipsEl, graphHost, policyEl),
          h("div", { class: "hist-feed" }, feedTabs, h("div", { class: "feed-wrap" }, feedBox, h("div", { class: "feed-focus" }))))));
    on("topology", () => { syncScopeOptions(); snap && paintGraph(); });
    on("nodes", syncScopeOptions);
  },
  show() { syncScopeOptions(); loadRange(); },
  hide() { stop(); },
};
