// Network tab: the LoRa side of the mesh (signal strength, signal-to-noise, packet rates) of one island at a
// time. Data comes from /radio/series. See components/metricPage.js.
import { h } from "../components/dom.js";
import { metricPage } from "../components/metricPage.js";
import { statCard } from "../components/ui.js";
import { get } from "../core/api.js";
import { LINK_GOOD, LINK_MID } from "../core/config.js";
import { linkColour } from "../core/links.js";
import { num } from "../core/format.js";

const metrics = [
  { key: "rssi", label: "Signal strength (RSSI)", short: "RSSI", unit: " dBm", what: "RSSI to the direct neighbours (closer to 0 is stronger)", thresholds: [{ v: LINK_GOOD, color: "#16a34a", label: "good" }, { v: LINK_MID, color: "#f59e0b", label: "fair" }] },
  { key: "snr", label: "Signal-to-noise (SNR)", short: "SNR", unit: " dB", what: "SNR to the direct neighbours (higher is cleaner)" },
  { key: "tx_per_min", label: "Packets sent", short: "Sent", unit: " pkt/min", yMin: 0, stats: false, what: "packets sent per minute" },
  { key: "rx_per_min", label: "Packets received", short: "Received", unit: " pkt/min", yMin: 0, stats: false, what: "packets received per minute" },
  { key: "heard_ratio", label: "Received ÷ sent (traffic balance)", short: "Recv÷sent", unit: " ×", yMin: 0, stats: false, what: "packets received per packet sent. Not a delivery rate: a node also hears its neighbours' packets, so values above 1 are normal" },
  { key: "neighbours", label: "Direct neighbours", short: "Neighbours", unit: "", yMin: 0, stats: false, what: "number of direct neighbours" },
];

const mean = xs => { const v = xs.filter(x => typeof x === "number"); return v.length ? v.reduce((a, b) => a + b, 0) / v.length : null; };
const min = xs => { const v = xs.filter(x => typeof x === "number"); return v.length ? Math.min(...v) : null; };

// One row per node, worked out from that node's series rows.
function perNode(ids, data) {
  const by = new Map(ids.map(id => [id, []]));
  data.series.forEach(r => by.get(r.node_id)?.push(r));
  return ids.map(id => {
    const rows = by.get(id);
    return {
      node_id: id,
      rssi_avg: mean(rows.map(r => r.rssi_avg)), rssi_worst: min(rows.map(r => r.rssi_min)),
      snr_avg: mean(rows.map(r => r.snr_avg)), neighbours: mean(rows.map(r => r.neighbours)),
      tx_per_min: mean(rows.map(r => r.tx_per_min)), rx_per_min: mean(rows.map(r => r.rx_per_min)), heard_ratio: mean(rows.map(r => r.heard_ratio)),
    };
  });
}
const quality = rssi => (rssi == null ? null : rssi > LINK_GOOD ? "Good" : rssi > LINK_MID ? "Fair" : "Weak");

export default metricPage({
  id: "network",
  metrics,
  defaultSort: { key: "rssi", dir: 1 },          // weakest first: those are the ones to look at

  async fetch(params, ids) {
    const series = await get("/radio/series", { ...params, ...(ids ? { node_id: ids } : {}), order: "asc", limit: 200000 });
    return { series, summary: [] };
  },
  value: (row, metric, stat) => (metric === "rssi" || metric === "snr" ? row[`${metric}_${stat}`] : row[metric]),

  listRows: (ids, data) => perNode(ids, data).filter(r => r.rssi_avg != null || r.tx_per_min != null),
  csvRow: r => ({ node_id: r.node_id, rssi_avg_dbm: r.rssi_avg, rssi_worst_dbm: r.rssi_worst, snr_avg_db: r.snr_avg, neighbours: r.neighbours, sent_per_min: r.tx_per_min, received_per_min: r.rx_per_min, received_per_sent: r.heard_ratio }),
  columns() {
    return [
      { key: "node", label: "Node", value: r => r.node_id },
      { key: "quality", label: "Signal", value: r => r.rssi_avg, render: r => { const q = quality(r.rssi_avg); return q ? h("span", { class: "badge", style: { background: linkColour(r.rssi_avg) } }, q) : "—"; } },
      { key: "rssi", label: "RSSI avg", align: "num", value: r => r.rssi_avg, render: r => num(r.rssi_avg, 0) },
      { key: "worst", label: "RSSI worst", align: "num", value: r => r.rssi_worst, render: r => num(r.rssi_worst, 0) },
      { key: "snr", label: "SNR avg", align: "num", value: r => r.snr_avg, render: r => num(r.snr_avg, 1) },
      { key: "nb", label: "Neighbours", align: "num", value: r => r.neighbours, render: r => num(r.neighbours, 1) },
      { key: "tx", label: "Sent/min", align: "num", value: r => r.tx_per_min, render: r => num(r.tx_per_min, 1) },
      { key: "rx", label: "Recv/min", align: "num", value: r => r.rx_per_min, render: r => num(r.rx_per_min, 1) },
      { key: "ratio", label: "Recv÷sent", align: "num", value: r => r.heard_ratio, render: r => num(r.heard_ratio, 2) },
    ];
  },

  headline(ids, data) {
    const rows = perNode(ids, data).filter(r => r.rssi_avg != null);
    const weakest = [...rows].sort((a, b) => a.rssi_avg - b.rssi_avg)[0];
    const busiest = [...perNode(ids, data)].filter(r => r.tx_per_min != null).sort((a, b) => b.tx_per_min - a.tx_per_min)[0];
    const weak = rows.filter(r => quality(r.rssi_avg) === "Weak").length;
    return [
      statCard("Nodes reporting", rows.length, `${weak} with a weak average signal`, weak ? "warn" : "ok"),
      statCard("Average RSSI", rows.length ? num(mean(rows.map(r => r.rssi_avg)), 0, " dBm") : "—", rows.length ? `SNR ${num(mean(rows.map(r => r.snr_avg)), 1, " dB")}` : ""),
      statCard("Weakest node", weakest ? num(weakest.rssi_avg, 0, " dBm") : "—", weakest?.node_id || "", weakest && quality(weakest.rssi_avg) === "Weak" ? "warn" : ""),
      statCard("Busiest sender", busiest ? num(busiest.tx_per_min, 1, " pkt/min") : "—", busiest?.node_id || ""),
    ];
  },
});
