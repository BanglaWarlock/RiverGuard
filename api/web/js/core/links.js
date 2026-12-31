// Radio links as pairs of nodes, merged from /topology. Used by the map, the inspector and the overview.
//
// A /topology link is directed: "from" reported "to" as a next hop, with the signal it measured. One pair
// can therefore have 0, 1 or 2 reports. A blacklisted pair is kept even when no node reports it any more
// (nodes stop routing over a banned link, so its reports disappear).
import { state } from "./store.js";
import { LINK_GOOD, LINK_MID } from "./config.js";

export function linkPairs(topo = state.topology) {
  if (!topo) return [];
  const blocked = new Set((topo.blacklists || []).flatMap(b => (b.edges || []).filter(e => Array.isArray(e) && e.length >= 2).map(e => [e[0], e[1]].sort().join("~"))));
  const pairs = new Map();
  const pair = key => {
    if (!pairs.has(key)) { const [a, b] = key.split("~"); pairs.set(key, { key, a, b, dirs: {}, blocked: blocked.has(key) }); }
    return pairs.get(key);
  };
  (topo.links || []).forEach(l => { pair([l.from, l.to].sort().join("~")).dirs[l.from] = l; });
  blocked.forEach(pair);
  return [...pairs.values()].sort((x, y) => x.key.localeCompare(y.key));
}

// Everything node `id` is linked to, with what each side measured.
export function neighboursOf(id, topo = state.topology) {
  return linkPairs(topo).filter(p => p.a === id || p.b === id).map(p => {
    const other = p.a === id ? p.b : p.a;
    return { node: other, key: p.key, blocked: p.blocked, hears: p.dirs[id] || null, heardBy: p.dirs[other] || null };
  });
}

export const linkColour = rssi => (rssi == null ? "#94a3b8" : rssi > LINK_GOOD ? "#16a34a" : rssi > LINK_MID ? "#f59e0b" : "#ef4444");

// 0..100 from RSSI (-120..-40 dBm) and SNR (-20..+15 dB).
export function linkQuality(rssi, snr) {
  if (typeof rssi !== "number") return null;
  const r = Math.min(1, Math.max(0, (rssi + 120) / 80));
  const s = Math.min(1, Math.max(0, ((typeof snr === "number" ? snr : 0) + 20) / 35));
  return Math.round((r * 0.6 + s * 0.4) * 100);
}

// "active" (both ends report), "one-way" (only one end reports), "blocked" (disabled by policy), "unreported"
export function linkState(n) {
  if (n.blocked) return "blocked";
  if (n.hears && n.heardBy) return "active";
  return n.hears || n.heardBy ? "one-way" : "unreported";
}
