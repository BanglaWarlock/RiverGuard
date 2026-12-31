// An island is a group of nodes connected by radio links (from /topology). Nodes that no link reaches
// are collected in one "Not connected" group so they do not each become an island of one.
import { state } from "./store.js";

export function computeIslands() {
  const ids = state.nodes.map(n => n.node_id).sort();
  const parent = new Map(ids.map(i => [i, i]));
  const find = x => { while (parent.get(x) !== x) { parent.set(x, parent.get(parent.get(x))); x = parent.get(x); } return x; };
  (state.topology?.links || []).forEach(l => { if (parent.has(l.from) && parent.has(l.to)) parent.set(find(l.from), find(l.to)); });

  const groups = new Map();
  ids.forEach(id => { const r = find(id); groups.has(r) ? groups.get(r).push(id) : groups.set(r, [id]); });

  const islands = [], loose = [];
  groups.forEach(members => (members.length > 1 ? islands.push(members) : loose.push(...members)));
  // Named after the lowest node id, which stays the same while the island keeps its members.
  const out = islands.map(m => ({ id: "island-" + m[0], label: "Island " + m[0], members: m }));
  if (loose.length) out.push({ id: "not-connected", label: "Not connected", members: loose.sort(), loose: true });
  return out;
}
