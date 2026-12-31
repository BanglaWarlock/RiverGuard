// The inspector on the right: everything about one node. Opens when a node is selected anywhere.
import { h, clear } from "./dom.js";
import { lineChart } from "./chart.js";
import { levelBadge, button, empty } from "./ui.js";
import { get } from "../core/api.js";
import { state, on, select, emit } from "../core/store.js";
import { nodeById, floodById, ageNow } from "../core/data.js";
import { FLOOD_LEVELS } from "../core/config.js";
import { ago, fmtDateTime, parseTs } from "../core/time.js";
import { num, gpsState, nodeStatus } from "../core/format.js";
import { downloadCsv, stamp } from "../core/export.js";
import { navigate } from "../core/router.js";
import { neighboursOf, linkQuality, linkState } from "../core/links.js";
import { setTrace, clearTrace } from "../core/trace.js";
import { rangePicker, bucketForHours } from "./rangePicker.js";

// Per tab: the time ranges offered, and (for series endpoints) the bucket size that suits each range.
const TABS = [
  { key: "summary", label: "Summary", presets: ["6h", "24h", "3d", "7d"] },
  { key: "env", label: "Environment", presets: ["6h", "24h", "3d", "7d"] },
  { key: "signal", label: "Signal", presets: ["1h", "6h", "24h", "3d"] },
];
const PALETTE = ["#2563eb", "#16a34a", "#f59e0b", "#8b5cf6", "#ef4444", "#0891b2", "#db2777", "#65a30d"];
let tab = "summary";
const ranges = { summary: { range: "24h" }, env: { range: "24h" }, signal: { range: "6h" } };   // remembered per tab (preset or custom dates)
const hoursOf = r => (r.range === "custom" ? (new Date(r.to) - new Date(r.from)) / 3600000 : { "1h": 1, "3h": 3, "6h": 6, "12h": 12, "24h": 24, "3d": 72, "7d": 168, "30d": 720 }[r.range]);
const queryOf = r => (r.range === "custom" ? { from: new Date(r.from).toISOString(), to: new Date(r.to).toISOString() } : { last: r.range });
const labelOf = r => (r.range === "custom" ? "custom" : r.range);
let seq = 0;                       // guards against an old response overwriting a newer one
let root, body, reload = null;     // reload = re-fetch the charts of the tab on screen

export function mountDrawer(el) {
  root = el;
  body = h("div", { class: "drawer-body" });
  root.append(h("div", { class: "drawer-head" }, h("strong", null, "Node inspector"),
    h("button", { type: "button", class: "icon-btn", title: "Close", onclick: () => select(null) }, "✕")), body);
  on("selected", render);
  ["nodes", "flood"].forEach(t => on(t, () => state.selected && updateLive()));
  ["topology", "blacklists"].forEach(t => on(t, () => state.selected && updateLinks()));
  on("trace", () => state.selected && updateLive());
  render();
}

const row = (k, v) => [h("dt", null, k), h("dd", null, v)];

function liveBlock(id) {
  const n = nodeById(id) || {}, f = floodById(id);
  const st = nodeStatus(n), gps = gpsState(f);
  const age = ageNow(n.last_seen_age_s, "nodes");
  return h("dl", { class: "kv" },
    row("Flood level", f ? levelBadge(f.wl_mm) : "No flood sensor"),
    row("Water level", num(f?.wl_mm, 0, " mm")),
    row("Rain", num(f?.rain_mmph, 1, " mm/h")),
    row("Temp / humidity", `${num(f?.temp_c, 1, " °C")} · ${num(f?.hum_pct, 0, "%")}`),
    row("Last heard", `${ago(age)}${st === "quiet" ? " (quiet)" : ""}`),
    row("Position", f?.lat != null ? `${f.lat.toFixed(6)}, ${f.lng.toFixed(6)}` : "none yet"),
    row("GPS", { fix: "live fix", "last-known": "no fix: showing last known position", none: "never had a fix" }[gps]),
    row("Radio", `SF${n.sf ?? "—"} · first hop ${num(n.first_hop_rssi, 0)} dBm / ${num(n.first_hop_snr, 1)} dB`),
    row("Traffic", `tx ${n.tx_packets ?? "—"} / rx ${n.rx_packets ?? "—"} packets`),
    row("Uptime", n.uptime_minute != null ? `${n.uptime_minute} min` : "—"));
}

function updateLive() {
  const slot = body.querySelector("#drawer-live");
  if (slot) slot.replaceChildren(liveBlock(state.selected));
  const routes = body.querySelector("#drawer-routes");
  if (routes) routes.replaceChildren(traceBlock(state.selected) ?? "", routesBlock(state.selected));
}

const STATE_TEXT = { active: "Active", "one-way": "One-way", blocked: "Blocked", unreported: "No report" };
const STATE_TIP = {
  active: "Both ends report hearing each other",
  "one-way": "Only one end reports hearing the other",
  blocked: "Disabled by the blacklist policy: nodes must not use this link",
  unreported: "Neither end reports this link",
};

function side(link) {      // two short lines so the table fits the narrow inspector
  return link ? h("div", { class: "two-line" }, h("div", null, num(link.ri, 0, " dBm")), h("div", { class: "muted" }, num(link.sn, 1, " dB"))) : h("span", { class: "muted" }, "—");
}

function linksBlock(id) {
  const list = neighboursOf(id).sort((a, b) => (a.blocked - b.blocked) || a.node.localeCompare(b.node));
  if (!list.length) return empty("No links reported for this node yet.");
  return h("div", { class: "table-wrap" }, h("table", { class: "data compact" },
    h("thead", null, h("tr", null, ["Neighbour", "I hear", "Hears me", "Quality", "State"].map(t => h("th", null, t)))),
    h("tbody", null, list.map(n => {
      const q = [linkQuality(n.hears?.ri, n.hears?.sn), linkQuality(n.heardBy?.ri, n.heardBy?.sn)].filter(v => v != null);
      const worst = q.length ? Math.min(...q) : null;
      const st = linkState(n);
      return h("tr", { class: "clickable", title: "Click to inspect " + n.node, onclick: () => select(n.node) },
        h("td", null, h("strong", null, n.node)), h("td", null, side(n.hears)), h("td", null, side(n.heardBy)),
        h("td", null, worst == null ? "—" : h("span", { class: "qbar", title: worst + "%" }, h("span", { style: { width: worst + "%" } }), h("em", null, worst + "%"))),
        h("td", null, h("span", { class: "tag link-" + st, title: STATE_TIP[st] }, STATE_TEXT[st])));
    }))));
}

function updateLinks() {
  const slot = body.querySelector("#drawer-links");
  if (slot) slot.replaceChildren(linksBlock(state.selected));
}

function routesBlock(id) {
  const r = nodeById(id)?.routes_latest?.r || [];
  if (!r.length) return empty("No routing table received yet.");
  const traced = state.trace?.src === id ? state.trace.dest : null;
  return h("div", { class: "table-wrap" }, h("table", { class: "data compact" },
    h("thead", null, h("tr", null, ["Dest", "Next", "Hops", "RSSI", "SNR"].map(t => h("th", null, t)))),
    h("tbody", null, r.map(e => h("tr", { class: "clickable" + (traced === e.d ? " selected" : ""), title: "Click to trace the route to " + e.d, onclick: () => setTrace(id, e.d) },
      h("td", null, e.d), h("td", null, e.n), h("td", null, e.h ?? "—"), h("td", null, num(e.ri, 0)), h("td", null, num(e.sn, 1)))))));
}

// The traced route, hop by hop. Only shown in the inspector of the node the trace starts from.
function traceBlock(id) {
  const t = state.trace;
  if (!t || t.src !== id) return null;
  return h("div", { class: "trace-card" },
    h("div", { class: "trace-head" }, h("b", null, `Route to ${t.dest}`), button("Clear", clearTrace, "small")),
    h("div", { class: "hop-chain" }, t.path.map((n, i) => [h("span", { class: "hop-pill" }, n), i < t.path.length - 1 ? h("span", { class: "hop-arrow" }, "→") : null])),
    h("div", { class: "hop-list" }, t.hops.map((hp, i) => h("div", null, `Hop ${i + 1}: ${hp.from} → ${hp.to} · ${num(hp.rssi, 0)} dBm · SNR ${num(hp.snr, 1)} dB`, hp.blocked ? h("span", { class: "warn-text" }, " (blacklisted)") : ""))),
    !t.complete ? h("div", { class: "warn-text" }, "Incomplete: the next node has no route report for this destination yet.") : null,
    t.loop ? h("div", { class: "warn-text" }, "Routing loop detected.") : null);
}

const wlThresholds = () => FLOOD_LEVELS.slice(0, -1).map((l, i) => ({ v: l.max, color: l.color, label: FLOOD_LEVELS[i + 1].label }));

// Average points into at most `n` equal time buckets so long ranges stay light and readable.
function bucketAvg(points, n = 140) {
  if (points.length <= n) return points;
  const t0 = points[0].t, span = points.at(-1).t - t0 || 1, acc = new Map();
  points.forEach(p => { const k = Math.min(n - 1, Math.floor(((p.t - t0) / span) * n)); const a = acc.get(k) || { t: 0, v: 0, c: 0 }; a.t += p.t; a.v += p.v; a.c++; acc.set(k, a); });
  return [...acc.entries()].sort((x, y) => x[0] - y[0]).map(([, a]) => ({ t: a.t / a.c, v: +(a.v / a.c).toFixed(2) }));
}

const chartBox = (title, node, note) => h("div", { class: "chart-box" }, h("div", { class: "chart-title" }, title, note ? h("span", { class: "muted" }, note) : null), node);
const guard = (mine, host, fn) => async () => {
  try { await fn(); } catch { if (mine === seq) host.replaceChildren(empty("Could not load history.")); }
};

// ---- Summary: current water level chart (the full set is in the Environment tab)
async function summaryCharts(id, host) {
  const mine = ++seq, range = ranges.summary;
  const rows = await get(`/nodes/${encodeURIComponent(id)}/flood/series`, { bucket: bucketForHours(hoursOf(range)), ...queryOf(range), order: "asc", limit: 100000 });
  if (mine !== seq) return;
  const pts = rows.filter(r => r.wl_mm_avg != null).map(r => ({ t: +parseTs(r.timestamp), v: r.wl_mm_avg }));
  host.replaceChildren(lineChart([{ name: "Water level", color: "var(--accent)", points: pts }], { unit: " mm", yMin: 0, area: true, width: 380, height: 160, thresholds: wlThresholds() }));
}

// ---- Environment: water, rain, temperature, humidity
async function envCharts(id, host) {
  const mine = ++seq, range = ranges.env;
  const rows = await get(`/nodes/${encodeURIComponent(id)}/flood/series`, { bucket: bucketForHours(hoursOf(range)), ...queryOf(range), order: "asc", limit: 100000 });
  if (mine !== seq) return;
  const pick = key => rows.filter(r => r[key] != null).map(r => ({ t: +parseTs(r.timestamp), v: r[key] }));
  const opts = { width: 380, height: 140 };
  host.replaceChildren(
    chartBox("Water level", lineChart([{ name: "average", color: "var(--accent)", points: pick("wl_mm_avg") }, { name: "highest", color: "#94a3b8", points: pick("wl_mm_max") }],
      { ...opts, unit: " mm", yMin: 0, thresholds: wlThresholds() })),
    chartBox("Rain", lineChart([{ name: "average", color: "#2563eb", points: pick("rain_mmph_avg") }, { name: "peak", color: "#93c5fd", points: pick("rain_mmph_max") }], { ...opts, unit: " mm/h", yMin: 0 })),
    chartBox("Temperature", lineChart([{ name: "", color: "#f59e0b", points: pick("temp_c_avg") }], { ...opts, unit: " °C" })),
    chartBox("Humidity", lineChart([{ name: "", color: "#8b5cf6", points: pick("hum_pct_avg") }], { ...opts, unit: " %", yMin: 0, yMax: 100 })));
}

// ---- Signal: RSSI and SNR to each direct neighbour, and traffic
let trafficMode = "activity";
let signalRows = [];               // flat rows of the last Signal load, for the CSV button
async function signalCharts(id, host) {
  const mine = ++seq, range = ranges.signal, q = encodeURIComponent(id);
  const [reports, tel] = await Promise.all([
    get(`/nodes/${q}/route-reports`, { ...queryOf(range), order: "asc", fields: "r", limit: 20000 }),
    get(`/nodes/${q}/telemetry`, { ...queryOf(range), order: "asc", fields: "tx_packets,rx_packets,sf", limit: 20000 }),
  ]);
  if (mine !== seq) return;

  // a direct neighbour appears in the routing table as an entry whose destination is also its next hop
  const byNb = {};
  signalRows = [];
  reports.forEach(r => (r.r || []).forEach(e => {
    if (e.d && e.d === e.n) {
      const t = +parseTs(r.timestamp);
      (byNb[e.n] ||= { rssi: [], snr: [] });
      if (typeof e.ri === "number") byNb[e.n].rssi.push({ t, v: e.ri });
      if (typeof e.sn === "number") byNb[e.n].snr.push({ t, v: e.sn });
      signalRows.push({ time: r.timestamp, node_id: id, neighbour: e.n, rssi_dbm: e.ri ?? "", snr_db: e.sn ?? "" });
    }
  }));
  const names = Object.keys(byNb).sort();
  const lines = key => names.map((n, i) => ({ name: n, color: PALETTE[i % PALETTE.length], points: bucketAvg(byNb[n][key]) }));

  // traffic: the counters only grow, so packets per minute = difference / minutes; a drop means the node rebooted
  const tx = [], rx = [], total = [], ratio = [], ctx = [], crx = [];
  let resets = 0;
  tel.forEach((r, i) => {
    const t = +parseTs(r.timestamp);
    ctx.push({ t, v: r.tx_packets }); crx.push({ t, v: r.rx_packets });
    if (!i) return;
    const dt = (t - +parseTs(tel[i - 1].timestamp)) / 60000;
    if (dt <= 0) return;
    const dtx = r.tx_packets - tel[i - 1].tx_packets, drx = r.rx_packets - tel[i - 1].rx_packets;
    if (dtx < 0 || drx < 0) { resets++; return; }
    tx.push({ t, v: dtx / dt }); rx.push({ t, v: drx / dt }); total.push({ t, v: (dtx + drx) / dt });
    if (dtx > 0) ratio.push({ t, v: drx / dtx });
  });
  const sf = tel.at(-1)?.sf;
  const opts = { width: 380, height: 150 };
  // Sent and received often move together, so the default view is one line (total activity) and the other
  // views answer different questions: how many neighbours hear each packet, and the raw counters.
  const MODES = {
    activity: { label: "Activity", draw: () => lineChart([{ name: "sent + received", color: "#2563eb", points: bucketAvg(total) }], { ...opts, unit: " pkt/min", yMin: 0, area: true }) },
    ratio: { label: "Heard ÷ sent", draw: () => lineChart([{ name: "received per packet sent", color: "#16a34a", points: bucketAvg(ratio) }], { ...opts, unit: " ×", yMin: 0 }) },
    split: { label: "Sent / received", draw: () => lineChart([{ name: "sent", color: "#2563eb", points: bucketAvg(tx) }, { name: "received", color: "#16a34a", points: bucketAvg(rx) }], { ...opts, unit: " pkt/min", yMin: 0, key: "traffic-split-" + id }) },
    counters: { label: "Counters", draw: () => lineChart([{ name: "sent (total)", color: "#2563eb", points: bucketAvg(ctx) }, { name: "received (total)", color: "#16a34a", points: bucketAvg(crx) }], { ...opts, unit: "", yMin: 0, key: "traffic-counters-" + id }) },
  };
  const slot = h("div", { class: "chart-slot" });
  const tabsEl = h("div", { class: "seg-mini" });
  const showMode = key => { trafficMode = key; slot.replaceChildren(MODES[key].draw()); tabsEl.replaceChildren(...Object.entries(MODES).map(([k, m]) => h("button", { type: "button", class: k === key ? "active" : "", onclick: () => showMode(k) }, m.label))); };
  showMode(trafficMode in MODES ? trafficMode : "activity");
  host.replaceChildren(
    chartBox("RSSI to neighbours", lineChart(lines("rssi"), { ...opts, unit: " dBm", key: "sig-rssi-" + id }), names.length ? "" : "no direct neighbours in range"),
    chartBox("SNR to neighbours", lineChart(lines("snr"), { ...opts, unit: " dB", key: "sig-snr-" + id })),
    chartBox("Traffic", h("div", null, tabsEl, slot), `SF${sf ?? "—"} · ${resets} restart${resets === 1 ? "" : "s"} in range`));
}

async function exportCurrent(id) {
  if (tab === "signal") return downloadCsv(`${id}_signal_${labelOf(ranges.signal)}_${stamp()}.csv`, signalRows);
  const range = ranges[tab];
  const rows = await get(`/nodes/${encodeURIComponent(id)}/flood`, { ...queryOf(range), order: "asc", limit: 100000 });
  downloadCsv(`${id}_flood_${labelOf(range)}_${stamp()}.csv`, rows);
}

function render() {
  const id = state.selected;
  root.classList.toggle("open", !!id);
  document.body.classList.toggle("drawer-open", !!id);
  emit("layout");
  reload = null;
  if (!id) { clear(body); return; }

  const spec = TABS.find(t => t.key === tab);
  const chartHost = h("div", { class: "chart-host" });
  const loader = { summary: summaryCharts, env: envCharts, signal: signalCharts }[tab];
  const run = () => { const mine = seq + 1; chartHost.replaceChildren(h("p", { class: "empty" }, "Loading…")); loader(id, chartHost).catch(() => { if (mine === seq) chartHost.replaceChildren(empty("Could not load history.")); }); };
  reload = () => loader(id, chartHost).catch(() => { });      // quiet refresh: keeps the old chart if it fails

  const strip = h("div", { class: "drawer-tabs" }, TABS.map(t => h("button", { type: "button", class: t.key === tab ? "active" : "", onclick: () => { tab = t.key; render(); } }, t.label)));
  const rangeSel = spec.presets ? rangePicker({ presets: spec.presets, state: ranges[tab], onChange: () => run() }).el : null;

  const top = h("div", { class: "drawer-title" }, h("h2", null, id), button("Show on map", () => { state.focus = id; navigate("map"); emit("focus"); }));
  if (tab === "summary") {
    body.replaceChildren(top, strip,
      h("div", { id: "drawer-live" }, liveBlock(id)),
      h("div", { class: "drawer-sec" }, h("h3", null, "Water level"), rangeSel, button("CSV", () => exportCurrent(id), "small")),
      chartHost,
      h("div", { class: "drawer-sec" }, h("h3", null, "Links to neighbours"), h("span", { class: "muted" }, "signal measured at each end")),
      h("div", { id: "drawer-links" }, linksBlock(id)),
      h("div", { class: "drawer-sec" }, h("h3", null, "Routing table"), h("span", { class: "muted" }, nodeById(id)?.routes_latest?.at ? "as of " + fmtDateTime(parseTs(nodeById(id).routes_latest.at)) : "")),
      h("div", { id: "drawer-routes" }, traceBlock(id) ?? "", routesBlock(id)));
  } else {
    body.replaceChildren(top, strip,
      h("div", { class: "drawer-sec" }, h("h3", null, tab === "env" ? "Flood sensor history" : "Radio history"), rangeSel, button("CSV", () => exportCurrent(id), "small")),
      chartHost);
  }
  run();
}

// Charts follow the live data without being rebuilt: refresh the open tab every minute.
setInterval(() => { if (state.selected && reload) reload(); }, 60000);
