// Places nodes for the network graph: each island is laid out on its own (force-directed, weak links longer),
// then the islands are packed side by side. Deterministic, so the picture does not jump between page loads.
import { linkQuality } from "./links.js";

function rng(seed) {                                  // small seeded generator (mulberry32)
  let a = seed >>> 0;
  return () => { a = (a + 0x6D2B79F5) >>> 0; let t = a; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
}
const hash = str => [...str].reduce((h, c) => (Math.imul(h, 31) + c.charCodeAt(0)) >>> 0, 7);

function layoutOne(members, edges) {
  const n = members.length;
  const pos = new Map();
  if (n === 1) { pos.set(members[0], { x: 0, y: 0 }); return { pos, w: 120, h: 120 }; }
  const rand = rng(hash(members.join(",")));
  const R = 40 + n * 9;
  members.forEach((id, i) => { const a = (i / n) * Math.PI * 2; pos.set(id, { x: Math.cos(a) * R + rand() * 6, y: Math.sin(a) * R + rand() * 6 }); });
  const K = 80;                                        // base link length
  let temp = R / 3;
  for (let it = 0; it < 260; it++) {
    const disp = new Map(members.map(id => [id, { x: 0, y: 0 }]));
    for (let i = 0; i < n; i++) for (let j = i + 1; j < n; j++) {
      const a = pos.get(members[i]), b = pos.get(members[j]);
      let dx = a.x - b.x, dy = a.y - b.y, d = Math.hypot(dx, dy) || 0.01;
      const f = (K * K) / d; dx /= d; dy /= d;
      disp.get(members[i]).x += dx * f; disp.get(members[i]).y += dy * f;
      disp.get(members[j]).x -= dx * f; disp.get(members[j]).y -= dy * f;
    }
    for (const e of edges) {
      const a = pos.get(e.a), b = pos.get(e.b);
      let dx = a.x - b.x, dy = a.y - b.y, d = Math.hypot(dx, dy) || 0.01;
      const want = K * (0.75 + e.weak * 0.9);          // weaker link, longer edge
      const f = ((d - want) * d) / K * 0.9; dx /= d; dy /= d;
      disp.get(e.a).x -= dx * f; disp.get(e.a).y -= dy * f;
      disp.get(e.b).x += dx * f; disp.get(e.b).y += dy * f;
    }
    for (const id of members) {
      const p = pos.get(id), d = disp.get(id), len = Math.hypot(d.x, d.y) || 0.01;
      p.x += (d.x / len) * Math.min(len, temp); p.y += (d.y / len) * Math.min(len, temp);
    }
    temp *= 0.985;
  }
  const xs = [...pos.values()].map(p => p.x), ys = [...pos.values()].map(p => p.y);
  const cx = (Math.min(...xs) + Math.max(...xs)) / 2, cy = (Math.min(...ys) + Math.max(...ys)) / 2;
  pos.forEach(p => { p.x -= cx; p.y -= cy; });
  const w = Math.max(...[...pos.values()].map(p => Math.abs(p.x))) * 2 + 120, hgt = Math.max(...[...pos.values()].map(p => Math.abs(p.y))) * 2 + 120;
  return { pos, w, h: hgt };
}

// islands: [{id, members}], pairs: linkPairs(). Returns Map(node_id -> {x, y}) and the island boxes.
export function layoutGraph(islands, pairs) {
  const out = new Map(), boxes = [];
  const items = islands.map(isl => {
    const set = new Set(isl.members);
    const edges = pairs.filter(p => set.has(p.a) && set.has(p.b)).map(p => {
      const qs = Object.values(p.dirs).map(d => linkQuality(d.ri, d.sn)).filter(q => q != null);
      return { a: p.a, b: p.b, weak: 1 - (qs.length ? qs.reduce((x, y) => x + y, 0) / qs.length : 50) / 100 };
    });
    if (isl.loose) {                                   // unconnected nodes: a tidy row, no forces
      const pos = new Map(isl.members.map((id, i) => [id, { x: (i - (isl.members.length - 1) / 2) * 80, y: 0 }]));
      return { isl, pos, w: isl.members.length * 80 + 40, h: 120 };
    }
    return { isl, ...layoutOne(isl.members, edges) };
  }).sort((a, b) => b.h - a.h);

  // shelf packing: left to right, wrap when the row gets wider than about 1.6x the square root of the total area
  const area = items.reduce((t, i) => t + i.w * i.h, 0);
  const maxRow = Math.max(700, Math.sqrt(area) * 1.6);
  let x = 0, y = 0, rowH = 0;
  items.forEach(it => {
    if (x > 0 && x + it.w > maxRow) { x = 0; y += rowH + 30; rowH = 0; }
    const cx = x + it.w / 2, cy = y + it.h / 2;
    it.pos.forEach((p, id) => out.set(id, { x: cx + p.x, y: cy + p.y }));
    boxes.push({ id: it.isl.id, cx, cy });
    x += it.w + 30; rowH = Math.max(rowH, it.h);
  });
  return { positions: out, boxes };
}
