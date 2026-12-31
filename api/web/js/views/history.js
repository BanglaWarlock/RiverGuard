// History tab: replay the mesh over time. A scrubber picks a moment; /topology?at= rebuilds the network as it
// was then. Route changes and blacklist versions in the range are shown on a timeline and as lists.
import { h, svg } from "../components/dom.js";
import { state, on, select } from "../core/store.js";
import { get } from "../core/api.js";
import { section, button, empty } from "../components/ui.js";
import { linkPairs } from "../core/links.js";
import { currentPositions } from "./network.js";
import { shortId } from "../core/format.js";
import { fmtDateTime, fmtShortDate, parseTs } from "../core/time.js";
import { downloadCsv, stamp } from "../core/export.js";

const RANGES = { "6h": 6, "24h": 24, "3d": 72, "7d": 168, "30d": 720 };
const SPEEDS = [["1", "1×"], ["4", "4×"], ["16", "16×"]];
const R = 17;
const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

let root, graphHost, stripHost, sliderEl, clockEl, summaryHost, eventsHost, versionsHost, playBtn, noteEl;
let cfg = { range: "24h", speed: "4" };
let from = 0, to = 0, t = 0;
let events = [], versions = [], snap = null, diff = null, focusNode = null, snapCache = new Map();
let playTimer = null, inflight = false, wantT = null, loadSeq = 0, lastEventIdx = -2;

const iso = ms => new Date(ms).toISOString();

async function loadRange() {
  const mine = ++loadSeq;
  stop();
  to = Date.now(); from = to - RANGES[cfg.range] * 3600000;
  noteEl.textContent = "Loading…";
  try {
    const [ev, bl] = await Promise.all([
      get("/route-changes", { from: iso(from), to: iso(to), kind: "change", order: "asc", limit: 20000, fields: "node_id,timestamp,s,kind,added,removed,rerouted" }),
      get("/blacklists", { from: iso(from), to: iso(to), order: "asc", limit: 5000 }),
    ]);
    if (mine !== loadSeq) return;
    events = ev.map(e => ({ ...e, ms: +parseTs(e.timestamp) })).sort((a, b) => a.ms - b.ms);
    versions = bl.map(b => ({ ...b, ms: +parseTs(b.timestamp) })).sort((a, b) => a.ms - b.ms);
    snapCache.clear();
    noteEl.textContent = events.length >= 20000 ? "Showing the first 20,000 route changes of this range." : "";
    sliderEl.min = from; sliderEl.max = to; sliderEl.step = 1000;
    paintStrip(); paintLists();
    await seek(to);
  } catch {
    if (mine === loadSeq) noteEl.textContent = "Could not load history.";
  }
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
  paintCursor();
  if (inflight) { wantT = { ms: t, withDiff }; return; }       // coalesce: only the newest wanted moment is fetched
  inflight = true;
  try {
    const [now, before] = await Promise.all([snapshotAt(t), withDiff ? snapshotAt(t - 1000) : null]);
    snap = now;
    diff = before ? diffOf(before, now) : null;
    paintGraph(); paintSummary(); markEvents();
  } catch { summaryHost.replaceChildren(empty("Could not rebuild the network at this time.")); }
  finally {
    inflight = false;
    if (wantT) { const w = wantT; wantT = null; seek(w.ms, w.withDiff); }
  }
}

function diffOf(a, b) {
  const ka = new Set(linkPairs(a).map(p => p.key)), kb = new Set(linkPairs(b).map(p => p.key));
  return { added: new Set([...kb].filter(k => !ka.has(k))), removed: new Set([...ka].filter(k => !kb.has(k))), removedPairs: linkPairs(a).filter(p => !kb.has(p.key)) };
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
  stripHost.replaceChildren(g, h("div", { class: "strip-legend" }, h("span", { class: "dot", style: { background: "var(--accent)" } }), "route changes", h("span", { class: "dot diamond", style: { background: "var(--lvl3)" } }), "new blacklist policy"));
}
function paintCursor() {
  const c = stripHost.querySelector(".strip-cursor");
  if (!c) return;
  const X = 4 + ((t - from) / (to - from || 1)) * 992;
  c.setAttribute("x1", X); c.setAttribute("x2", X);
}

// ---- snapshot graph
function paintGraph() {
  const pos = currentPositions();
  const nodes = snap?.nodes || [], pairs = linkPairs(snap);
  const all = [...pos.values()];
  if (!all.length) { graphHost.replaceChildren(empty("Waiting for the node list…")); return; }
  const pad = 60, minX = Math.min(...all.map(p => p.x)) - pad, maxX = Math.max(...all.map(p => p.x)) + pad;
  const minY = Math.min(...all.map(p => p.y)) - pad, maxY = Math.max(...all.map(p => p.y)) + pad;
  const g = svg("svg", { viewBox: `${minX} ${minY} ${maxX - minX} ${maxY - minY}`, class: "hist-svg" });
  const present = new Set(nodes.map(n => n.node_id));
  // links removed by this event, drawn first so live ones sit on top
  (diff?.removedPairs || []).forEach(p => { const a = pos.get(p.a), b = pos.get(p.b); if (a && b) g.append(svg("line", { x1: a.x, y1: a.y, x2: b.x, y2: b.y, class: "h-edge removed" })); });
  pairs.forEach(p => {
    const a = pos.get(p.a), b = pos.get(p.b);
    if (!a || !b) return;
    const via = Math.max(...Object.values(p.dirs).map(d => d.routes_via || 1), 1);
    const cls = "h-edge" + (p.blocked ? " blocked" : "") + (diff?.added.has(p.key) ? " added" : "");
    const line = svg("line", { x1: a.x, y1: a.y, x2: b.x, y2: b.y, class: cls, "stroke-width": p.blocked ? 3 : Math.min(8, 2.5 + Math.log2(via)) });
    line.append(svg("title", {}, `${p.a} ⇄ ${p.b}${p.blocked ? " (disabled)" : ` · carries routes to ${via} destination${via === 1 ? "" : "s"}`}`));
    g.append(line);
    if (p.blocked) g.append(svg("g", { transform: `translate(${(a.x + b.x) / 2},${(a.y + b.y) / 2})` }, svg("circle", { r: 8, class: "g-x-bg" }), svg("text", { y: 3, "text-anchor": "middle", class: "g-x" }, "✕")));
  });
  pos.forEach((p, id) => {
    const there = present.has(id), connected = pairs.some(q => q.a === id || q.b === id);
    const node = svg("g", { class: "h-node" + (there && connected ? "" : " absent") + (focusNode === id ? " focus" : ""), transform: `translate(${p.x},${p.y})` },
      svg("circle", { r: R, class: "h-node-c" }), svg("text", { y: 4, "text-anchor": "middle", class: "h-node-t" }, shortId(id)), svg("title", {}, id + (connected ? "" : " (no links at this time)")));
    node.addEventListener("click", () => select(id));
    g.append(node);
  });
  graphHost.replaceChildren(g);
}

function paintSummary() {
  if (!snap) return;
  const pairs = linkPairs(snap), blocked = pairs.filter(p => p.blocked), live = pairs.length - blocked.length;
  const connected = new Set(pairs.flatMap(p => [p.a, p.b]));
  const policies = snap.blacklists || [];
  summaryHost.replaceChildren(...[
    h("div", { class: "hist-facts" },
      h("div", null, h("b", null, connected.size), " nodes linked"), h("div", null, h("b", null, live), " links in use"),
      h("div", null, h("b", null, blocked.length), " links disabled")),
    diff ? h("div", { class: "hist-diff" }, `This event: ${diff.added.size} link${diff.added.size === 1 ? "" : "s"} appeared (green), ${diff.removed.size} disappeared (red dashed).`) : null,
    policies.length ? h("div", { class: "hist-policies" }, policies.map(b => h("div", null, h("b", null, b.network), ` policy #${b.sequence}: `, (b.edges || []).length ? (b.edges).map(e => e.join("–")).join(", ") : "nothing disabled"))) : h("div", { class: "muted" }, "No blacklist policy yet at this time.")].filter(Boolean));
}

// ---- event lists
const nameOf = r => r?.n ? `${r.n}${r.h != null ? ` (${r.h} hop${r.h === 1 ? "" : "s"})` : ""}` : "—";
function describe(e) {
  const parts = [];
  if (e.added?.length) parts.push("new routes: " + e.added.join(", "));
  if (e.removed?.length) parts.push("lost: " + e.removed.join(", "));
  if (e.rerouted?.length) parts.push("rerouted: " + e.rerouted.map(r => `${r.d}: via ${nameOf(r.from)} → via ${nameOf(r.to)}`).join("; "));
  return parts.join(" · ") || "—";
}
function paintLists() {
  const rows = [...events].reverse().slice(0, 500);
  eventsHost.replaceChildren(rows.length ? h("div", { class: "table-wrap events" }, h("table", { class: "data compact" },
    h("thead", null, h("tr", null, ["Time", "Node", "What changed"].map(x => h("th", null, x)))),
    h("tbody", null, rows.map(e => h("tr", { class: "clickable", "data-ms": e.ms, onclick: () => { stop(); focusNode = e.node_id; seek(e.ms, true); } },
      h("td", null, fmtDateTime(new Date(e.ms))), h("td", null, e.node_id), h("td", null, describe(e))))))) : empty("No route changes in this range."));
  if (events.length > 500) eventsHost.append(h("p", { class: "muted small-note" }, `Showing the newest 500 of ${events.length}. Use CSV for all of them.`));
  versionsHost.replaceChildren(versions.length ? h("div", { class: "table-wrap" }, h("table", { class: "data compact" },
    h("thead", null, h("tr", null, ["Time", "Network", "Policy", "Disabled"].map(x => h("th", null, x)))),
    h("tbody", null, [...versions].reverse().map(v => h("tr", { class: "clickable", onclick: () => { stop(); seek(v.ms); } },
      h("td", null, fmtDateTime(new Date(v.ms))), h("td", null, v.network), h("td", null, "#" + v.sequence),
      h("td", null, (v.edges || []).length ? v.edges.map(e => e.join("–")).join(", ") : "none")))))) : empty("No new blacklist policy in this range."));
  lastEventIdx = -2;
}
function markEvents() {          // highlight the latest event at or before the scrubbed time
  let idx = -1;
  for (let i = 0; i < events.length; i++) { if (events[i].ms <= t + 500) idx = i; else break; }
  if (idx === lastEventIdx) return;
  lastEventIdx = idx;
  eventsHost.querySelectorAll("tr.current").forEach(r => r.classList.remove("current"));
  if (idx >= 0) { const row = eventsHost.querySelector(`tr[data-ms="${events[idx].ms}"]`); row?.classList.add("current"); }
}

// ---- stepping and playing
function step(dir) {
  stop();
  const target = dir > 0 ? events.find(e => e.ms > t + 500) : [...events].reverse().find(e => e.ms < t - 500);
  if (target) { focusNode = target.node_id; seek(target.ms, true); }
}
function stop() { clearInterval(playTimer); playTimer = null; playBtn.textContent = "▶ Play"; }
function play() {
  if (playTimer) return stop();
  focusNode = null; diff = null;
  if (t >= to - 1000) t = from;
  playBtn.textContent = "❚❚ Pause";
  const perTick = ((to - from) / (40000 / 150)) * Number(cfg.speed);     // whole range in ~40 s at 1x
  playTimer = setInterval(() => { if (t >= to) return stop(); seek(t + perTick); }, 150);
}

const sel = (value, options, onchange) => h("select", { onchange: e => onchange(e.target.value) }, options.map(([v, l]) => h("option", { value: v, selected: v === value }, l)));

export default {
  mount(el) {
    root = el;
    sliderEl = h("input", { type: "range", class: "scrub", oninput: e => { stop(); seek(Number(e.target.value)); } });
    clockEl = h("span", { class: "hist-clock" }, "—");
    playBtn = button("▶ Play", play, "");
    noteEl = h("span", { class: "muted small-note" });
    const bar = h("div", { class: "toolbar-row wrap" },
      h("label", { class: "check" }, "Range", sel(cfg.range, Object.keys(RANGES).map(k => [k, "Last " + k]), v => { cfg.range = v; loadRange(); })),
      button("◀ Previous change", () => step(-1), "small"), playBtn, button("Next change ▶", () => step(1), "small"),
      h("label", { class: "check" }, "Speed", sel(cfg.speed, SPEEDS, v => { cfg.speed = v; if (playTimer) { stop(); play(); } })),
      button("Now", () => { stop(); focusNode = null; seek(to); }, "small"),
      h("span", { class: "spacer" }), clockEl,
      button("Changes CSV", () => downloadCsv(`route_changes_${cfg.range}_${stamp()}.csv`, events.map(e => ({ time: e.timestamp, node_id: e.node_id, sequence: e.s, added: (e.added || []).join(" "), removed: (e.removed || []).join(" "), rerouted: describe({ rerouted: e.rerouted }) }))), "small"),
      button("Policies CSV", () => downloadCsv(`blacklists_${cfg.range}_${stamp()}.csv`, versions.map(v => ({ time: v.timestamp, network: v.network, sequence: v.sequence, edges: (v.edges || []).map(x => x.join("-")).join(" ") }))), "small"));
    graphHost = h("div", { class: "hist-graph" });
    stripHost = h("div", { class: "strip" });
    summaryHost = h("div", { class: "hist-summary" });
    eventsHost = h("div"); versionsHost = h("div");
    root.append(bar, noteEl,
      h("div", { class: "card hist-main" }, stripHost, sliderEl, h("div", { class: "hist-body" }, graphHost, summaryHost)),
      h("div", { class: "hist-lists" }, section("Route changes (click to jump there)", null, eventsHost), section("Blacklist policy versions", null, versionsHost)));
    on("topology", () => snap && paintGraph());
  },
  show() { loadRange(); },
  hide() { stop(); },
};
