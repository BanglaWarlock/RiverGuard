// A "pick an island, see every node on one chart" page. The Flood tab and the Network (radio) tab are both
// built from this: they only describe their metrics, how to fetch them, and what the node list shows.
//
// Scale rules this page follows (it has to stay usable with hundreds of nodes):
//   * one island at a time (the first island is the default), never every node at once by default
//   * islands with many nodes are drawn as a summary band (min-max envelope + average) instead of a tangle
//   * a searchable, scrollable node list; clicking a node charts just that node
//   * the chart keeps a fixed size, and dragging across it zooms in (re-fetched at a finer bucket)
import { h } from "./dom.js";
import { state, on, select } from "../core/store.js";
import { lineChart, palette } from "./chart.js";
import { dataTable } from "./table.js";
import { section, button, empty } from "./ui.js";
import { computeIslands } from "../core/islands.js";
import { downloadCsv, downloadJson, stamp } from "../core/export.js";
import { parseTs } from "../core/time.js";

const STATS = { avg: "Average", max: "Highest", min: "Lowest" };
const RANGES = { "1h": "Last hour", "6h": "Last 6 hours", "24h": "Last 24 hours", "3d": "Last 3 days", "7d": "Last 7 days", "30d": "Last 30 days", custom: "Custom…" };
const BUCKET_BY_HOURS = [[1.5, "1m"], [8, "5m"], [30, "15m"], [96, "30m"], [200, "1h"], [700, "3h"], [1500, "6h"], [Infinity, "1d"]];
const MANY_NODES = 12;            // more nodes than this in the chart -> summary band by default
const URL_IDS_MAX = 150;          // longer node lists are filtered in the browser instead of in the URL
const CHART = { width: 1000, height: 330 };

const localInput = ms => { const d = new Date(ms); return new Date(ms - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16); };
const sel = (value, options, onchange, title) => h("select", { title, onchange: e => onchange(e.target.value) }, options.map(([v, l]) => h("option", { value: v, selected: v === value }, l)));

export function metricPage(def) {
  let root, els = {};
  const cfg = { metric: 0, stat: "avg", range: "24h", from: "", to: "", island: null, query: "", picked: new Set(), mode: "auto", zoomed: false };
  let data = { series: [], summary: [] }, sort = def.defaultSort, loading = 0, timer = null;

  const islands = () => computeIslands();
  const metric = () => def.metrics[cfg.metric];
  const islandMembers = () => (cfg.island === "all" ? null : islands().find(i => i.id === cfg.island)?.members || []);
  const islandLabel = () => (cfg.island === "all" ? "all nodes" : islands().find(i => i.id === cfg.island)?.label || "");

  const rangeParams = () => (cfg.range === "custom"
    ? { from: cfg.from ? new Date(cfg.from).toISOString() : undefined, to: cfg.to ? new Date(cfg.to).toISOString() : undefined }
    : { last: cfg.range });
  function bucket() {
    const span = cfg.range === "custom" && cfg.from && cfg.to ? (new Date(cfg.to) - new Date(cfg.from)) / 3600000
      : { "1h": 1, "6h": 6, "24h": 24, "3d": 72, "7d": 168, "30d": 720 }[cfg.range] || 24;
    return BUCKET_BY_HOURS.find(([hrs]) => span <= hrs)[1];
  }

  async function load() {
    const mine = ++loading;
    if (cfg.island == null) return;
    els.chart.replaceChildren(h("div", { class: "chart-empty", style: { aspectRatio: `${CHART.width} / ${CHART.height}` } }, "Loading…"));
    try {
      const members = islandMembers();
      const byUrl = members && members.length <= URL_IDS_MAX;
      const got = await def.fetch({ ...rangeParams(), bucket: bucket() }, byUrl ? members : null);
      if (mine !== loading) return;
      const keep = members && !byUrl ? new Set(members) : null;
      data = keep ? { series: got.series.filter(r => keep.has(r.node_id)), summary: (got.summary || []).filter(r => keep.has(r.node_id)) } : got;
      paint();
    } catch {
      if (mine === loading) els.chart.replaceChildren(empty("Could not load data."));
    }
  }

  const visibleIds = () => [...new Set(data.series.map(r => r.node_id))].sort();
  const mode = ids => (cfg.mode === "auto" ? (ids.length > MANY_NODES ? "band" : "lines") : cfg.mode);

  function paintChart() {
    const ids = visibleIds(), M = metric(), colours = palette(ids.length);
    const field = r => def.value(r, M.key, cfg.stat);
    const by = new Map(ids.map(id => [id, []]));
    data.series.forEach(r => { const v = field(r); if (typeof v === "number" && by.has(r.node_id)) by.get(r.node_id).push({ t: +parseTs(r.timestamp), v }); });
    const picked = ids.filter(id => cfg.picked.has(id));
    const m = mode(ids);
    const lines = (picked.length ? picked : m === "lines" ? ids : []).map(id => ({ name: id, color: colours[ids.indexOf(id)], points: by.get(id), width: picked.length ? 2.2 : undefined }));
    const opts = { ...CHART, unit: M.unit, yMin: M.yMin, yMax: M.yMax, thresholds: M.thresholds, key: `${def.id}-${M.key}-${cfg.island}`, gapFactor: 6, emptyText: "No data in this range.", onZoom: zoomTo };
    const series = [...lines];
    if (m === "band" && ids.length) {                   // envelope over every node of the island
      const at = new Map();
      by.forEach(pts => pts.forEach(p => { const a = at.get(p.t) || at.set(p.t, []).get(p.t); a.push(p.v); }));
      const ts = [...at.keys()].sort((a, b) => a - b);
      const stat = f => ts.map(t => ({ t, v: f(at.get(t)) }));
      series.unshift({ name: `average of ${ids.length} nodes`, color: "var(--accent)", width: 2.6, points: stat(a => +(a.reduce((x, y) => x + y, 0) / a.length).toFixed(2)) });
      opts.band = { lo: stat(a => Math.min(...a)), hi: stat(a => Math.max(...a)), color: "var(--accent)" };
    }
    els.chart.replaceChildren(lineChart(series, opts));
    els.pillLabel.textContent = M.label;
    els.pills.replaceChildren(...def.metrics.map((x, i) => h("button", { type: "button", class: i === cfg.metric ? "active" : "", onclick: () => setMetric(i) }, x.short || x.label)));
    const per = bucket();
    const what = M.stats === false ? "" : `${STATS[cfg.stat].toLowerCase()} `;
    els.info.textContent = `${ids.length} node${ids.length === 1 ? "" : "s"} · ${m === "band" && !picked.length ? "summary band (lowest to highest node, line = average)" : picked.length ? `showing ${picked.join(", ")}` : "one line per node"} · each point = ${what}${M.what || "value"} per ${per} · drag across the chart to zoom in`;
  }

  function paintCards() {
    const ids = visibleIds();
    els.cards.replaceChildren(...def.headline(ids, data, cfg));
  }

  function listRows() {
    const q = cfg.query.trim().toLowerCase();
    return def.listRows(visibleIds(), data).filter(r => !q || r.node_id.toLowerCase().includes(q));
  }
  function paintList() {
    const rows = listRows(), all = def.listRows(visibleIds(), data);
    els.listTitle.textContent = `Nodes in ${islandLabel()} · ${all.length}`;
    els.chartThese.hidden = !cfg.query.trim() || !rows.length;
    els.chartThese.textContent = `Chart these ${rows.length}`;
    els.clearPick.hidden = !cfg.picked.size;
    els.clearPick.textContent = `Show all (clear ${cfg.picked.size} picked)`;
    const cols = [...def.columns(metric(), cfg), { key: "open", label: "", value: () => null, render: r => h("button", { type: "button", class: "mini-link", title: "Open the node inspector", onclick: ev => { ev.stopPropagation(); select(r.node_id); } }, "inspect ↗") }];
    els.list.replaceChildren(rows.length
      ? dataTable({ columns: cols, rows: rows.slice(0, 400), sort, onSort: k => { if (k === "open") return; sort = { key: k, dir: sort.key === k ? -sort.dir : -1 }; paintList(); }, onRow: (r, ev) => pick(r.node_id, ev.ctrlKey || ev.metaKey || ev.shiftKey), rowKey: r => r.node_id, rowClass: r => (cfg.picked.has(r.node_id) ? "picked" : "") })
      : empty(all.length ? "No node matches the search." : "No data for this island in this range."));
    if (rows.length > 400) els.list.append(h("p", { class: "muted small-note" }, `Showing 400 of ${rows.length}. Narrow the search to see the rest.`));
  }

  function paint() { paintCards(); paintChart(); paintList(); }

  function pick(id, additive) {
    if (additive) cfg.picked.has(id) ? cfg.picked.delete(id) : cfg.picked.add(id);
    else if (cfg.picked.size === 1 && cfg.picked.has(id)) cfg.picked.clear();
    else { cfg.picked.clear(); cfg.picked.add(id); }
    paintChart(); paintList();
  }

  function setMetric(i) {
    cfg.metric = (i + def.metrics.length) % def.metrics.length;
    els.statSel.parentElement.hidden = metric().stats === false;
    paintChart(); paintList();
  }

  function zoomTo(t0, t1) {
    cfg.range = "custom"; cfg.from = localInput(t0); cfg.to = localInput(t1); cfg.zoomed = true;
    els.rangeSel.value = "custom"; els.custom.hidden = false; els.fromIn.value = cfg.from; els.toIn.value = cfg.to; els.reset.hidden = false;
    load();
  }
  function resetZoom() {
    cfg.range = "24h"; cfg.zoomed = false;
    els.rangeSel.value = "24h"; els.custom.hidden = true; els.reset.hidden = true;
    load();
  }

  function syncIslands() {
    const list = islands();
    const want = list.map(i => i.id).join("|");
    if (cfg.island == null && list.length) { cfg.island = list[0].id; load(); }
    else if (cfg.island == null && state.nodes.length) { cfg.island = "all"; load(); }
    if (els.islandSel.dataset.opts === want && els.islandSel.value === cfg.island) return;
    els.islandSel.dataset.opts = want;
    els.islandSel.replaceChildren(...list.map(i => h("option", { value: i.id }, `${i.label} (${i.members.length})`)), h("option", { value: "all" }, `All nodes (${state.nodes.length})`));
    if (cfg.island && cfg.island !== "all" && !list.some(i => i.id === cfg.island)) { cfg.island = list[0]?.id ?? "all"; load(); }
    if (cfg.island) els.islandSel.value = cfg.island;
  }

  return {
    mount(el) {
      root = el;
      cfg.to = localInput(Date.now()); cfg.from = localInput(Date.now() - 24 * 3600000);
      els.islandSel = h("select", { title: "Which group of connected nodes to look at", onchange: e => { cfg.island = e.target.value; cfg.picked.clear(); cfg.query = ""; els.search.value = ""; load(); } });
      els.rangeSel = sel(cfg.range, Object.entries(RANGES), v => { cfg.range = v; cfg.zoomed = false; els.reset.hidden = true; els.custom.hidden = v !== "custom"; load(); });
      els.fromIn = h("input", { type: "datetime-local", value: cfg.from, onchange: e => { cfg.from = e.target.value; load(); } });
      els.toIn = h("input", { type: "datetime-local", value: cfg.to, onchange: e => { cfg.to = e.target.value; load(); } });
      els.custom = h("span", { class: "custom-range", hidden: true }, els.fromIn, " to ", els.toIn);
      els.statSel = sel(cfg.stat, Object.entries(STATS), v => { cfg.stat = v; paintChart(); }, "How each point is worked out from the readings inside its time slice");
      els.modeSel = sel(cfg.mode, [["auto", "Auto"], ["lines", "Each node"], ["band", "Island summary"]], v => { cfg.mode = v; paintChart(); }, "Auto draws a summary band when the island has many nodes");
      els.reset = button("Reset zoom", resetZoom, "small"); els.reset.hidden = true;
      const bar = h("div", { class: "toolbar-row wrap" },
        h("label", { class: "check" }, "Island", els.islandSel),
        h("label", { class: "check" }, "Range", els.rangeSel), els.custom, els.reset,
        h("label", { class: "check" }, "Value", els.statSel),
        h("label", { class: "check" }, "Draw", els.modeSel),
        h("span", { class: "spacer" }),
        button("Chart CSV", () => downloadCsv(`${def.id}_series_${islandLabel().replace(/\W+/g, "_")}_${bucket()}_${stamp()}.csv`, data.series.filter(r => visibleIds().includes(r.node_id))), "small"),
        button("Node list CSV", () => downloadCsv(`${def.id}_nodes_${islandLabel().replace(/\W+/g, "_")}_${stamp()}.csv`, def.listRows(visibleIds(), data).map(def.csvRow || (r => r))), "small"),
        button("JSON", () => downloadJson(`${def.id}_${stamp()}.json`, { island: islandLabel(), range: rangeParams(), bucket: bucket(), series: data.series, nodes: def.listRows(visibleIds(), data) }), "small"));
      els.cards = h("div", { class: "stats" });
      els.chart = h("div", { class: "chart-host big" });
      els.info = h("p", { class: "muted small-note" });
      els.pillLabel = h("b", { class: "carousel-title" });
      els.pills = h("div", { class: "seg-mini" });
      const head = h("div", { class: "carousel" },
        h("button", { type: "button", class: "arrow", title: "Previous chart (←)", onclick: () => setMetric(cfg.metric - 1) }, "‹"), els.pillLabel,
        h("button", { type: "button", class: "arrow", title: "Next chart (→)", onclick: () => setMetric(cfg.metric + 1) }, "›"), els.pills);
      els.search = h("input", { type: "search", class: "search", placeholder: "Find a node…", oninput: e => { cfg.query = e.target.value; paintList(); } });
      els.chartThese = button("", () => { listRows().forEach(r => cfg.picked.add(r.node_id)); paintChart(); paintList(); }, "small"); els.chartThese.hidden = true;
      els.clearPick = button("", () => { cfg.picked.clear(); paintChart(); paintList(); }, "small"); els.clearPick.hidden = true;
      els.listTitle = h("span", null, "Nodes");
      els.list = h("div", { class: "pick-wrap" });
      root.append(bar, els.cards,
        h("section", { class: "card" }, h("div", { class: "card-head" }, head), h("div", { class: "card-body" }, els.chart, els.info)),
        h("section", { class: "card" },
          h("div", { class: "card-head" }, h("h2", null, els.listTitle), h("div", { class: "card-tools list-tools" }, els.search, els.chartThese, els.clearPick)),
          h("div", { class: "card-body" }, h("p", { class: "muted small-note top" }, "Click a node to chart only that node (click it again to go back). Ctrl or Shift-click adds more nodes. Sort by any column."), els.list)));
      ["nodes", "topology"].forEach(t => on(t, syncIslands));
      on("selected", () => els.list && paintList());
      root.addEventListener("keydown", ev => {
        if (ev.target.closest("input, select, textarea")) return;
        if (ev.key === "ArrowLeft") setMetric(cfg.metric - 1); else if (ev.key === "ArrowRight") setMetric(cfg.metric + 1);
      });
      root.tabIndex = -1;
    },
    show() {
      syncIslands();
      if (cfg.island != null) load();
      timer = setInterval(() => !root.hidden && cfg.range !== "custom" && load(), 60000);   // keep a relative range fresh
    },
    hide() { clearInterval(timer); },
  };
}
