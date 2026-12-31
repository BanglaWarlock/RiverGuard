// Route tracing: follow the next-hop tables hop by hop from one node to a destination. The result is shared by
// the graph, the map and the inspector, so tracing in one place shows everywhere.
import { state, emit } from "./store.js";
import { nodeById } from "./data.js";
import { linkPairs } from "./links.js";

export function computeTrace(src, dest) {
  if (!src || !dest || src === dest) return null;
  const pairs = new Map(linkPairs().map(p => [p.key, p]));
  const path = [src], hops = [], seen = new Set([src]);
  let cur = src, complete = false, loop = false;
  for (let step = 0; step < 16; step++) {
    const entry = (nodeById(cur)?.routes_latest?.r || []).find(r => r.d === dest);
    if (!entry || !entry.n) break;
    const nxt = entry.n, pair = pairs.get([cur, nxt].sort().join("~"));
    hops.push({ from: cur, to: nxt, rssi: entry.ri ?? pair?.dirs[cur]?.ri ?? null, snr: entry.sn ?? pair?.dirs[cur]?.sn ?? null, blocked: !!pair?.blocked });
    path.push(nxt);
    if (nxt === dest) { complete = true; break; }
    if (seen.has(nxt)) { loop = true; break; }
    seen.add(nxt);
    cur = nxt;
  }
  return { src, dest, path, hops, complete, loop };
}

export function setTrace(src, dest) {
  const same = state.trace && state.trace.src === src && state.trace.dest === dest;
  state.trace = same ? null : computeTrace(src, dest);     // tracing the same pair again switches it off
  emit("trace");
}
export function clearTrace() { state.trace = null; emit("trace"); }

// Keep the trace in step with new routing tables.
export function refreshTrace() {
  if (!state.trace) return;
  const next = computeTrace(state.trace.src, state.trace.dest);
  const sig = t => t && t.path.join(">") + t.complete + t.hops.map(x => x.blocked).join();
  if (sig(next) === sig(state.trace)) { state.trace = next; return; }     // same path: no restart of the animation
  state.trace = next;
  emit("trace");
}

export const traceHasEdge = (a, b) => {
  const p = state.trace?.path;
  if (!p) return false;
  for (let i = 0; i < p.length - 1; i++) if ((p[i] === a && p[i + 1] === b) || (p[i] === b && p[i + 1] === a)) return true;
  return false;
};

// Where the packet dot is `elapsedMs` after the trace started: a point along the path, looping.
export function packetAt(points, elapsedMs, msPerHop = 800) {
  if (points.length < 2) return null;
  elapsedMs = Math.max(0, elapsedMs);
  const seg = points.length - 1, e = elapsedMs % (seg * msPerHop), i = Math.min(seg - 1, Math.floor(e / msPerHop)), t = (e - i * msPerHop) / msPerHop;
  return { x: points[i].x + (points[i + 1].x - points[i].x) * t, y: points[i].y + (points[i + 1].y - points[i].y) * t };
}
