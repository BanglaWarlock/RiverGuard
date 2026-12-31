// Flood tab: water level, rain, temperature and humidity of one island at a time. See components/metricPage.js.
import { h } from "../components/dom.js";
import { metricPage } from "../components/metricPage.js";
import { statCard, levelBadge } from "../components/ui.js";
import { get } from "../core/api.js";
import { FLOOD_LEVELS } from "../core/config.js";
import { floodLevel, num } from "../core/format.js";
import { fmtDateTime, parseTs } from "../core/time.js";

const thresholds = FLOOD_LEVELS.slice(0, -1).map((l, i) => ({ v: l.max, color: l.color, label: FLOOD_LEVELS[i + 1].label }));
const metrics = [
  { key: "wl_mm", label: "Water level", short: "Water", unit: " mm", yMin: 0, thresholds, what: "reading of the water level", dp: 0 },
  { key: "rain_mmph", label: "Rainfall", short: "Rain", unit: " mm/h", yMin: 0, what: "rainfall rate", dp: 1 },
  { key: "temp_c", label: "Temperature", short: "Temp", unit: " °C", what: "temperature", dp: 1 },
  { key: "hum_pct", label: "Humidity", short: "Humidity", unit: " %", yMin: 0, yMax: 100, what: "humidity", dp: 0 },
];
const tone = lvl => ["ok", "warn", "warn", "danger"][Math.max(0, FLOOD_LEVELS.indexOf(lvl))];

export default metricPage({
  id: "flood",
  metrics,
  defaultSort: { key: "max", dir: -1 },

  async fetch(params, ids) {
    const nodes = ids ? { node_id: ids } : {};
    const [series, summary] = await Promise.all([
      get("/flood/series", { ...params, ...nodes, order: "asc", limit: 200000 }),
      get("/flood/summary", { from: params.from, to: params.to, last: params.last, ...nodes }),
    ]);
    return { series, summary };
  },
  value: (row, metric, stat) => row[`${metric}_${stat}`],

  listRows: (ids, data) => data.summary.filter(r => ids.includes(r.node_id)),
  columns(metric) {
    const f = metric.key, dp = metric.dp;
    const cols = [{ key: "node", label: "Node", value: r => r.node_id }];
    if (f === "wl_mm") cols.push({ key: "level", label: "Worst level", value: r => r.wl_mm_max, render: r => levelBadge(r.wl_mm_max) });
    cols.push(
      { key: "min", label: "Lowest", align: "num", value: r => r[`${f}_min`], render: r => num(r[`${f}_min`], dp) },
      { key: "avg", label: "Average", align: "num", value: r => r[`${f}_avg`], render: r => num(r[`${f}_avg`], dp) },
      { key: "max", label: "Highest", align: "num", value: r => r[`${f}_max`], render: r => num(r[`${f}_max`], dp) });
    if (f === "wl_mm") cols.push({ key: "peakAt", label: "Peak at", value: r => r.wl_mm_peak_at, render: r => (r.wl_mm_peak_at ? fmtDateTime(parseTs(r.wl_mm_peak_at)) : "—") });
    cols.push({ key: "count", label: "Readings", align: "num", value: r => r.count, render: r => (r.count ?? 0).toLocaleString() });
    return cols;
  },

  headline(ids, data) {
    const rows = data.summary.filter(r => ids.includes(r.node_id));
    const peak = rows.filter(r => r.wl_mm_max != null).sort((a, b) => b.wl_mm_max - a.wl_mm_max)[0];
    const rain = rows.filter(r => r.rain_mmph_max != null).sort((a, b) => b.rain_mmph_max - a.rain_mmph_max)[0];
    const atRisk = rows.filter(r => (floodLevel(r.wl_mm_max)?.key || "dry") !== "dry").length;
    return [
      statCard("Nodes with data", rows.length, `${atRisk} reached Watch or higher`, atRisk ? "warn" : "ok"),
      statCard("Highest water", peak ? num(peak.wl_mm_max, 0, " mm") : "—", peak ? `${peak.node_id} · ${fmtDateTime(parseTs(peak.wl_mm_peak_at))}` : "", peak ? tone(floodLevel(peak.wl_mm_max)) : ""),
      statCard("Heaviest rain", rain ? num(rain.rain_mmph_max, 1, " mm/h") : "—", rain?.node_id || ""),
      statCard("Readings", rows.reduce((s, r) => s + (r.count || 0), 0).toLocaleString(), "in range"),
    ];
  },
});
