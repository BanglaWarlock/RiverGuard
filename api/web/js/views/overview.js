// Overview: the whole basin at a glance. Per-node detail lives in the inspector (click a row).
import { h } from "../components/dom.js";
import { dataTable } from "../components/table.js";
import { sparkline } from "../components/chart.js";
import { levelBadge, statCard, section, button, empty } from "../components/ui.js";
import { state, on, select } from "../core/store.js";
import { computeIslands } from "../core/islands.js";
import { linkPairs } from "../core/links.js";
import { floodById, ageNow } from "../core/data.js";
import { get } from "../core/api.js";
import { FLOOD_LEVELS } from "../core/config.js";
import { floodLevel, levelIndex, num, nodeStatus, gpsState } from "../core/format.js";
import { ago, fmtClock, parseTs } from "../core/time.js";
import { downloadCsv, stamp } from "../core/export.js";

let root, scheduled = false;
let sort = { key: "level", dir: -1 };
let filterText = "";
let mode = localStorage.getItem("rg_overview_mode") || "islands";
const collapsed = new Map();      // island id -> was it open when the user last clicked its header (so the click flips it)
const showAll = new Set();        // islands whose full node list is shown
const TOP_N = 5;                  // nodes shown per island until "show all"
let trends = {};                   // node_id -> [{t, v}] last 24h, for the sparklines
let trendsAt = 0;

async function loadTrends() {
  if (Date.now() - trendsAt < 120000) return;
  trendsAt = Date.now();
  try {
    const rows = await get("/flood/series", { bucket: "15m", last: "24h", order: "asc" });
    trends = {};
    rows.forEach(r => { if (r.wl_mm_avg != null) (trends[r.node_id] ||= []).push({ t: +parseTs(r.timestamp), v: r.wl_mm_avg }); });
    schedule();
  } catch { trendsAt = 0; }
}

function rows() {
  return state.nodes.map(n => {
    const f = floodById(n.node_id);
    const lvl = floodLevel(f?.wl_mm);
    return { node: n, flood: f, lvl, age: ageNow(n.last_seen_age_s, "nodes"), status: nodeStatus(n) };
  });
}

// One summary per island: what an operator needs to know without opening it.
function summarise(island, byId) {
  const members = island.members.map(id => byId[id]).filter(Boolean);
  const withFlood = members.filter(r => r.flood && r.flood.wl_mm != null);
  const peak = withFlood.reduce((a, b) => (!a || b.flood.wl_mm > a.flood.wl_mm ? b : a), null);
  const rain = withFlood.reduce((a, b) => (!a || (b.flood.rain_mmph ?? 0) > (a.flood.rain_mmph ?? 0) ? b : a), null);
  const counts = FLOOD_LEVELS.map(l => withFlood.filter(r => r.lvl === l).length);
  const worst = peak ? Math.max(...withFlood.map(r => levelIndex(r.lvl))) : -1;
  const online = members.filter(r => r.status === "healthy").length;
  // island peak water level over the last 24h = the highest node at each time step
  const byT = {};
  members.forEach(r => (trends[r.node.node_id] || []).forEach(p => { byT[p.t] = Math.max(byT[p.t] ?? -Infinity, p.v); }));
  const trend = Object.entries(byT).map(([t, v]) => ({ t: +t, v })).sort((a, b) => a.t - b.t);
  return { island, members, peak, rain, counts, worst, online, trend, attention: worst >= 2 || online < members.length };
}

function alerts(list) {
  const out = [];
  list.forEach(r => {
    const i = levelIndex(r.lvl);
    if (i >= 2) out.push({ tone: i === 3 ? "danger" : "warn", text: `${r.node.node_id}: ${r.lvl.label}, water ${num(r.flood.wl_mm, 0, " mm")}` });
  });
  list.filter(r => r.status === "quiet").forEach(r => out.push({ tone: "warn", text: `${r.node.node_id} not heard for ${ago(r.age).replace(" ago", "")}` }));
  const edges = state.blacklists.reduce((n, b) => n + (b.edges?.length || 0), 0);
  if (edges) out.push({ tone: "info", text: `${edges} link${edges === 1 ? "" : "s"} disabled by the blacklist policy` });
  const noFix = list.filter(r => gpsState(r.flood) === "last-known");
  if (noFix.length) out.push({ tone: "info", text: `No GPS fix right now: ${noFix.map(r => r.node.node_id).join(", ")} (showing last known position)` });
  if (!state.live) out.push({ tone: "warn", text: "Live stream disconnected, data may be out of date" });
  const order = { danger: 0, warn: 1, info: 2 };
  return out.sort((a, b) => order[a.tone] - order[b.tone]);
}

let linkCounts = {};              // node_id -> { active, blocked }, rebuilt every render
function countLinks() {
  linkCounts = {};
  linkPairs().forEach(p => [p.a, p.b].forEach(id => {
    const c = (linkCounts[id] ||= { active: 0, blocked: 0 });
    p.blocked ? c.blocked++ : c.active++;
  }));
}

const COLS = () => [
  { key: "node", label: "Node", value: r => r.node.node_id, render: r => h("strong", null, r.node.node_id) },
  { key: "level", label: "Flood", value: r => (r.lvl ? levelIndex(r.lvl) * 1e5 + r.flood.wl_mm : null), render: r => levelBadge(r.flood?.wl_mm) },
  { key: "wl", label: "Water", align: "num", value: r => r.flood?.wl_mm, render: r => num(r.flood?.wl_mm, 0, " mm") },
  { key: "trend", label: "Last 24h", value: null, render: r => sparkline(trends[r.node.node_id] || [], r.lvl?.color || "var(--muted)") },
  { key: "rain", label: "Rain", align: "num", value: r => r.flood?.rain_mmph, render: r => num(r.flood?.rain_mmph, 1, " mm/h") },
  { key: "env", label: "Temp / hum", align: "num", value: r => r.flood?.temp_c, render: r => `${num(r.flood?.temp_c, 1, "°")} · ${num(r.flood?.hum_pct, 0, "%")}` },
  { key: "gps", label: "GPS", value: r => ["fix", "last-known", "none"].indexOf(gpsState(r.flood)),
    render: r => { const g = gpsState(r.flood); return h("span", { class: "tag " + g }, { fix: "fix", "last-known": "last known", none: "none" }[g]); } },
  { key: "links", label: "Links", align: "num", value: r => linkCounts[r.node.node_id]?.active ?? 0,
    render: r => { const c = linkCounts[r.node.node_id]; return c ? h("span", { title: "radio neighbours" + (c.blocked ? `, ${c.blocked} blocked` : "") }, String(c.active), c.blocked ? h("span", { class: "warn-text" }, ` +${c.blocked}✕`) : "") : "—"; } },
  { key: "seen", label: "Heard", align: "num", value: r => r.age, render: r => h("span", { class: r.status === "quiet" ? "warn-text" : "" }, ago(r.age)) },
  { key: "sf", label: "SF", align: "num", value: r => r.node.sf, render: r => r.node.sf ?? "—" },
  { key: "rssi", label: "RSSI", align: "num", value: r => r.node.first_hop_rssi, render: r => num(r.node.first_hop_rssi, 0, " dBm") },
];

const levelBar = counts => {
  const total = counts.reduce((a, b) => a + b, 0) || 1;
  return h("div", { class: "levelbar", title: FLOOD_LEVELS.map((l, i) => `${l.label}: ${counts[i]}`).join(" · ") },
    counts.map((c, i) => c ? h("span", { style: { width: (c / total) * 100 + "%", background: FLOOD_LEVELS[i].color } }) : null));
};

function islandCard(sum, filterText) {
  const { island, members, peak, rain, counts, online } = sum;
  const q = filterText.trim().toLowerCase();
  const matches = q ? members.filter(r => r.node.node_id.toLowerCase().includes(q)) : members;
  if (q && !matches.length) return null;
  const open = q ? true : (collapsed.has(island.id) ? !collapsed.get(island.id) : (sum.attention || members.length <= 6));
  const sorted = [...matches].sort((a, b) => (levelIndex(b.lvl) - levelIndex(a.lvl)) || ((b.flood?.wl_mm ?? -1) - (a.flood?.wl_mm ?? -1)));
  const limit = showAll.has(island.id) || q ? sorted.length : TOP_N;
  const shown = sort.key === "level" ? sorted.slice(0, limit) : [...matches];   // an explicit sort shows every row

  const head = h("div", { class: "island-head", onclick: () => { collapsed.set(island.id, open); render(); } },
    h("span", { class: "chev" }, open ? "▾" : "▸"),
    h("div", { class: "island-title" }, h("strong", null, island.label), h("span", { class: "muted" }, ` · ${members.length} node${members.length === 1 ? "" : "s"}`)),
    sum.worst >= 0 ? h("span", { class: "badge", style: { background: FLOOD_LEVELS[sum.worst].color } }, FLOOD_LEVELS[sum.worst].label) : h("span", { class: "muted" }, "no flood data"),
    h("div", { class: "island-facts" },
      h("span", null, h("b", null, peak ? num(peak.flood.wl_mm, 0, " mm") : "—"), peak ? ` peak (${peak.node.node_id})` : ""),
      h("span", null, h("b", null, rain ? num(rain.flood.rain_mmph, 1, " mm/h") : "—"), " rain"),
      h("span", { class: online < members.length ? "warn-text" : "" }, h("b", null, `${online}/${members.length}`), " online")),
    levelBar(counts),
    sparkline(sum.trend, "var(--accent)", 110, 26));

  let body = null;
  if (open) {
    const table = dataTable({
      columns: COLS(), rows: shown, sort, rowKey: r => r.node.node_id, selectedKey: state.selected,
      onSort: k => { sort = { key: k, dir: sort.key === k ? -sort.dir : (k === "node" ? 1 : -1) }; render(); },
      onRow: r => select(r.node.node_id),
    });
    const hidden = sort.key === "level" ? sorted.length - shown.length : 0;
    body = h("div", { class: "island-body" }, table,
      hidden > 0 ? h("div", { class: "more" }, button(`Show all ${sorted.length} nodes (${hidden} more)`, () => { showAll.add(island.id); render(); }, "small")) : null,
      showAll.has(island.id) && sorted.length > TOP_N && !q ? h("div", { class: "more" }, button(`Show only the top ${TOP_N}`, () => { showAll.delete(island.id); render(); }, "small")) : null);
  }
  return h("section", { class: "card island" + (open ? " open" : "") }, head, body);
}

function render() {
  scheduled = false;
  if (!root) return;
  const list = rows();
  countLinks();
  const byId = Object.fromEntries(list.map(r => [r.node.node_id, r]));
  const withFlood = list.filter(r => r.flood && r.flood.wl_mm != null);
  const worst = withFlood.reduce((a, b) => (!a || levelIndex(b.lvl) > levelIndex(a.lvl) ? b : a), null);
  const top = withFlood.reduce((a, b) => (!a || b.flood.wl_mm > a.flood.wl_mm ? b : a), null);
  const rain = withFlood.reduce((a, b) => (!a || (b.flood.rain_mmph ?? 0) > (a.flood.rain_mmph ?? 0) ? b : a), null);
  const online = list.filter(r => r.status === "healthy").length;
  const edges = state.blacklists.reduce((n, b) => n + (b.edges?.length || 0), 0);
  const tone = worst ? ["ok", "ok", "warn", "danger"][levelIndex(worst.lvl)] : "";
  const islands = computeIslands();
  const real = islands.filter(i => !i.loose);
  const loose = islands.find(i => i.loose);
  const sums = islands.map(i => summarise(i, byId))
    .sort((a, b) => (!!a.island.loose - !!b.island.loose) || (b.worst - a.worst) || ((b.peak?.flood.wl_mm ?? -1) - (a.peak?.flood.wl_mm ?? -1)));
  const al = alerts(list);
  const events = state.events.slice(0, 12);
  const keepFocus = document.activeElement?.id === "node-filter";
  const caret = keepFocus ? document.activeElement.selectionStart : null;

  const filter = h("input", { id: "node-filter", type: "search", placeholder: "Find a node…", value: filterText, oninput: e => { filterText = e.target.value; render(); } });
  const modeBtn = (key, label) => h("button", { type: "button", class: "seg" + (mode === key ? " active" : ""), onclick: () => { mode = key; localStorage.setItem("rg_overview_mode", key); render(); } }, label);

  let main;
  if (!list.length) main = section("Nodes", null, empty(state.error || "No nodes yet. Start the parser and the simulator, or run the seeder."));
  else if (mode === "flat") {
    const q = filterText.trim().toLowerCase();
    const flat = q ? list.filter(r => r.node.node_id.toLowerCase().includes(q)) : list;
    main = section("All nodes", null, dataTable({ columns: COLS(), rows: flat, sort, rowKey: r => r.node.node_id, selectedKey: state.selected,
      onSort: k => { sort = { key: k, dir: sort.key === k ? -sort.dir : (k === "node" ? 1 : -1) }; render(); }, onRow: r => select(r.node.node_id) }));
  } else {
    const cards = sums.map(s => islandCard(s, filterText)).filter(Boolean);
    main = h("div", { class: "stack" }, cards.length ? cards : empty("No node matches that."));
  }

  root.replaceChildren(
    h("div", { class: "stats" },
      statCard("Nodes online", `${online}/${list.length}`, list.length - online ? `${list.length - online} quiet or unknown` : "all heard recently", online === list.length && list.length ? "ok" : "warn"),
      statCard("Flood status", worst ? worst.lvl.label : "—", worst ? `worst: ${worst.node.node_id}` : "no flood data yet", tone),
      statCard("Highest water", top ? num(top.flood.wl_mm, 0, " mm") : "—", top ? top.node.node_id : ""),
      statCard("Heaviest rain", rain ? num(rain.flood.rain_mmph, 1, " mm/h") : "—", rain ? rain.node.node_id : ""),
      statCard("Islands", String(real.length), loose ? `${loose.members.length} node${loose.members.length === 1 ? "" : "s"} not connected` : "every node is connected"),
      statCard("Links disabled", String(edges), `${state.blacklists.length} network polic${state.blacklists.length === 1 ? "y" : "ies"}`)),
    h("div", { class: "overview-tools" }, filter,
      h("div", { class: "segmented" }, modeBtn("islands", "By island"), modeBtn("flat", "All nodes")),
      button("Export CSV", () => downloadCsv(`riverguard_nodes_${stamp()}.csv`, list.map(r => ({
        island: computeIslands().find(i => i.members.includes(r.node.node_id))?.label ?? "",
        node_id: r.node.node_id, flood_level: r.lvl?.label ?? "", water_mm: r.flood?.wl_mm ?? "", rain_mmph: r.flood?.rain_mmph ?? "",
        temp_c: r.flood?.temp_c ?? "", hum_pct: r.flood?.hum_pct ?? "", lat: r.flood?.lat ?? "", lng: r.flood?.lng ?? "",
        gps: gpsState(r.flood), heard_s_ago: r.age == null ? "" : Math.round(r.age), sf: r.node.sf ?? "", first_hop_rssi: r.node.first_hop_rssi ?? "",
      }))), "small")),
    h("div", { class: "overview-grid" }, main,
      h("div", { class: "stack" },
        section("Alerts", null, al.length ? h("ul", { class: "alerts" }, al.map(a => h("li", { class: a.tone }, a.text))) : empty("Nothing needs attention.")),
        section("Recent activity", null, events.length
          ? h("ul", { class: "feed" }, events.map(e => h("li", null, h("span", { class: "muted" }, fmtClock(e.at)), h("span", { class: "ev " + e.event }, e.event), e.node_id || "")))
          : empty("Waiting for live events…")))));
  if (keepFocus) { const f = document.getElementById("node-filter"); f.focus(); f.setSelectionRange(caret, caret); }
}

function schedule() { if (!scheduled) { scheduled = true; requestAnimationFrame(render); } }

export default {
  mount(el) {
    root = el;
    ["nodes", "flood", "topology", "blacklists", "events", "live", "selected"].forEach(t => on(t, () => root && !root.hidden && schedule()));
    render();
    setInterval(() => !root.hidden && schedule(), 15000);       // keeps "heard 2m ago" counting
  },
  show() { render(); loadTrends(); },
};
