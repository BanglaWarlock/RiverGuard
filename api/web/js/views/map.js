// Live map: nodes coloured by flood level, links coloured by signal, live versus last-known position.
import { h } from "../components/dom.js";
import { state, on, select } from "../core/store.js";
import { floodById, nodeById } from "../core/data.js";
import { MAP_CENTER, MAP_ZOOM, LINK_GOOD, LINK_MID } from "../core/config.js";
import { floodLevel, gpsState, num } from "../core/format.js";
import { linkPairs, linkColour } from "../core/links.js";
import { BASEMAPS, DEFAULT_KEY, applyBasemap, basemapNote, mapChanged } from "./basemaps.js";
import { traceHasEdge, packetAt, clearTrace } from "../core/trace.js";

const L = window.L;
let map, root, nodeLayer, haloLayer, linkLayer, traceLayer, mapEl, noteEl, packet = null, packetAnim = null, traceStart = 0, mapNoteEl = null, mapNoteText = null, mapNoteIcon = null;
const markers = {};
let fitted = false;
let showLinks = true, showHalos = true, basemapKey = BASEMAPS.some(b => b.key === localStorage.getItem("rg_basemap")) ? localStorage.getItem("rg_basemap") : DEFAULT_KEY;

const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

function position(id) {
  const f = floodById(id);
  if (f?.lat != null) return { lat: f.lat, lng: f.lng };
  const loc = nodeById(id)?.location;
  return loc?.lat != null ? { lat: loc.lat, lng: loc.lng } : null;
}

function updateNodes() {
  const seen = new Set();
  const missing = [];
  state.nodes.forEach(n => {
    const id = n.node_id, p = position(id), f = floodById(id);
    if (!p) { missing.push(id); return; }
    seen.add(id);
    const lvl = floodLevel(f?.wl_mm), gps = gpsState(f);
    const html = `<div class="pin${state.selected === id ? " selected" : ""}${gps === "last-known" ? " lastknown" : ""}" style="background:${lvl ? lvl.color : "var(--muted)"}">${esc(id.slice(-2))}</div>`;
    const icon = L.divIcon({ className: "", iconSize: [30, 30], iconAnchor: [15, 15], html });
    const tip = `<b>${esc(id)}</b> · ${lvl ? lvl.label : "no flood data"}` +
      (f ? `<br>Water ${num(f.wl_mm, 0, " mm")} · rain ${num(f.rain_mmph, 1, " mm/h")}` : "") +
      (gps === "last-known" ? "<br><i>No GPS fix now: last known position</i>" : "");
    let m = markers[id];
    if (!m) {
      m = markers[id] = L.marker([p.lat, p.lng], { icon }).addTo(nodeLayer);
      m.bindTooltip(tip, { direction: "top", offset: [0, -14] });
      m.on("click", () => select(id));
    } else {
      m.setLatLng([p.lat, p.lng]).setIcon(icon).setTooltipContent(tip);
    }
    m._halo ??= L.circle([p.lat, p.lng], { weight: 1, interactive: false }).addTo(haloLayer);
    m._halo.setLatLng([p.lat, p.lng]).setRadius(30 + Math.min(220, (f?.wl_mm || 0) * 0.08))
      .setStyle({ color: lvl?.color || "#94a3b8", fillColor: lvl?.color || "#94a3b8", fillOpacity: (f?.wl_mm || 0) >= 750 ? 0.22 : 0.08 });
    if (!showHalos) haloLayer.removeLayer(m._halo); else haloLayer.addLayer(m._halo);
  });
  Object.keys(markers).filter(id => !seen.has(id)).forEach(id => {
    nodeLayer.removeLayer(markers[id]); markers[id]._halo && haloLayer.removeLayer(markers[id]._halo); delete markers[id];
  });
  noteEl.replaceChildren(...(missing.length ? [`${missing.length} node${missing.length === 1 ? "" : "s"} without a position yet: ${missing.join(", ")}`] : []));
  noteEl.hidden = !missing.length;
  if (!fitted && seen.size) { fit(); fitted = true; }
}

function updateLinks() {
  linkLayer.clearLayers();
  const topo = state.topology;
  if (!showLinks || !topo) return;
  const pos = {};
  topo.nodes.forEach(n => { const p = position(n.node_id) || (n.lat != null ? { lat: n.lat, lng: n.lng } : null); if (p) pos[n.node_id] = p; });
  state.nodes.forEach(n => { const p = position(n.node_id); if (p) pos[n.node_id] = p; });
  linkPairs(topo).forEach(({ a, b, dirs, blocked }) => {
    if (!pos[a] || !pos[b]) return;
    const mid = [(pos[a].lat + pos[b].lat) / 2, (pos[a].lng + pos[b].lng) / 2];
    const side = (x, y) => `${esc(x)} hears ${esc(y)}: ${dirs[x] ? `${num(dirs[x].ri, 0)} dBm · SNR ${num(dirs[x].sn, 1)}` : "no report"}`;
    const tip = `<b>${esc(a)} ⇄ ${esc(b)}</b><br>${side(a, b)}<br>${side(b, a)}` +
      (blocked ? "<br><b style='color:#dc2626'>✕ disabled by the blacklist policy</b>" : "");
    const dim = state.trace && !traceHasEdge(a, b);
    [[a, b], [b, a]].forEach(([from]) => {            // each half is coloured by what ITS end measured
      L.polyline([[pos[from].lat, pos[from].lng], mid], blocked
        ? { color: "#94a3b8", weight: 4, opacity: dim ? 0.15 : 0.45 }                       // a disabled link is grey along its whole length
        : { color: linkColour(dirs[from]?.ri), weight: 4, opacity: dim ? 0.18 : 0.9 }).bindTooltip(tip, { sticky: true }).addTo(linkLayer);
    });
    if (blocked) {
      L.polyline([[pos[a].lat, pos[a].lng], [pos[b].lat, pos[b].lng]], { color: "#dc2626", weight: 2.5, dashArray: "6 5", interactive: false }).addTo(linkLayer);
      L.marker(mid, { interactive: false, icon: L.divIcon({ className: "", iconSize: [16, 16], iconAnchor: [8, 8], html: '<div class="bl-x">✕</div>' }) }).addTo(linkLayer);
    }
  });
}

// The traced route: a bright line along the path plus a packet dot that travels hop by hop.
function updateTrace() {
  traceLayer.clearLayers();
  if (packetAnim) cancelAnimationFrame(packetAnim), (packetAnim = null);
  packet = null;
  const t = state.trace;
  if (!t) { updateLinks(); return; }
  updateLinks();
  const pts = t.path.map(id => position(id)).filter(Boolean).map(p => [p.lat, p.lng]);
  if (pts.length < 2) return;
  L.polyline(pts, { color: "#0284c7", weight: 8, opacity: 0.35, interactive: false }).addTo(traceLayer);
  L.polyline(pts, { color: "#38bdf8", weight: 3, opacity: 1, interactive: false }).addTo(traceLayer);
  t.hops.forEach((hp, i) => {
    const a = position(hp.from), b = position(hp.to);
    if (!a || !b) return;
    L.marker([(a.lat + b.lat) / 2, (a.lng + b.lng) / 2], { interactive: false, icon: L.divIcon({ className: "", iconSize: [18, 18], iconAnchor: [9, 9], html: `<div class="hop-num">${i + 1}</div>` }) }).addTo(traceLayer);
  });
  packet = L.marker(pts[0], { interactive: false, zIndexOffset: 2000, icon: L.divIcon({ className: "", iconSize: [14, 14], iconAnchor: [7, 7], html: '<div class="map-packet"></div>' }) }).addTo(traceLayer);
  traceStart = performance.now();
  const tick = now => {
    if (!state.trace || !packet) return;
    const px = pts.map(p => map.latLngToLayerPoint(p));       // layer pixels, so the dot follows pan and zoom correctly
    const at = packetAt(px, Math.max(0, now - traceStart));
    if (at) packet.setLatLng(map.layerPointToLatLng([at.x, at.y]));
    packetAnim = requestAnimationFrame(tick);
  };
  packetAnim = requestAnimationFrame(tick);
}

function fit() {
  const pts = Object.values(markers).map(m => m.getLatLng());
  if (!pts.length) return;
  pts.length === 1 ? map.setView(pts[0], 16) : map.fitBounds(L.latLngBounds(pts).pad(0.25));
}

function toggle(label, initial, fn) {
  const input = h("input", { type: "checkbox", checked: initial, onchange: e => fn(e.target.checked) });
  return h("label", { class: "check" }, input, label);
}

// Draws the chosen basemap. A vector map that is not installed falls back to the grid, and says so once.
async function showBasemap() {
  mapEl.dataset.basemap = basemapKey;
  const shown = await applyBasemap(map, basemapKey);
  if (shown === null) return;
  mapEl.dataset.basemapShown = shown;
  mapNoteText.textContent = basemapNote;
  mapNoteEl.hidden = !basemapNote;
  mapNoteEl.classList.toggle("warn", shown === "grid");                 // grid = nothing real could be shown
  mapNoteIcon.textContent = shown === "grid" ? "\u26A0" : "i";
}

export default {
  mount(el) {
    root = el;
    mapEl = h("div", { class: "map" });
    noteEl = h("div", { class: "map-note", hidden: true });
    // A small round badge under the zoom buttons; the sentence shows on hover, keyboard focus or tap.
    mapNoteIcon = h("span", { class: "map-badge-icon" }, "i");
    mapNoteText = h("div", { class: "map-badge-text", role: "tooltip" });
    mapNoteEl = h("div", { class: "map-badge", hidden: true, tabindex: "0", "aria-label": "About the map on screen" }, mapNoteIcon, mapNoteText);
    const sel = h("select", { onchange: e => { basemapKey = e.target.value; localStorage.setItem("rg_basemap", basemapKey); showBasemap(); } },
      BASEMAPS.map(b => h("option", { value: b.key, selected: b.key === basemapKey }, b.label)));
    root.append(mapEl, noteEl, mapNoteEl, h("div", { class: "toolbar" },
      h("label", { class: "check" }, "Basemap", sel),
      toggle("Links", true, v => { showLinks = v; updateLinks(); }),
      toggle("Flood halos", true, v => { showHalos = v; updateNodes(); }),
      h("button", { type: "button", class: "btn small", onclick: fit }, "Fit to nodes"),
      h("button", { type: "button", class: "btn small", id: "map-clear-trace", onclick: clearTrace }, "Clear route")),
      h("div", { class: "legend-box" },
        h("div", null, h("b", null, "Flood")), ...[["lvl0", "Dry"], ["lvl1", "Watch"], ["lvl2", "Warning"], ["lvl3", "Flood"]].map(([c, t]) => h("div", null, h("span", { class: "dot", style: { background: `var(--${c})` } }), t)),
        h("div", null, h("span", { class: "dot dashed" }), "last known position"),
        h("div", { class: "lg-head" }, h("b", null, "Signal")),
        ...[["#16a34a", `strong > ${LINK_GOOD} dBm`], ["#f59e0b", "fair"], ["#ef4444", `weak < ${LINK_MID} dBm`], ["#94a3b8", "no report from that end"]].map(([c, t]) => h("div", null, h("span", { class: "dot", style: { background: c } }), t))));
    map = L.map(mapEl, { zoomControl: true }).setView(MAP_CENTER, MAP_ZOOM);
    haloLayer = L.layerGroup().addTo(map);
    linkLayer = L.layerGroup().addTo(map);
    traceLayer = L.layerGroup().addTo(map);
    nodeLayer = L.layerGroup().addTo(map);
    document.addEventListener("basemap-redraw", showBasemap);
    // Pick up changes to the map file without a page reload: retry while nothing real is on screen, and redraw when the
    // installed file was added, replaced or removed. One tiny request per minute, only while the page is visible.
    setInterval(async () => {
      if (document.hidden || root.hidden) return;
      try {
        const shown = mapEl.dataset.basemapShown || "";
        const changed = await mapChanged();   // also refreshes what the page knows about the map file
        if (shown === "grid" || (shown.startsWith("vec") && changed)) showBasemap();
      } catch { /* try again next minute */ }
    }, 60000);
    showBasemap();
    ["nodes", "flood", "selected"].forEach(t => on(t, updateNodes));
    ["topology", "blacklists", "nodes", "flood"].forEach(t => on(t, updateLinks));
    on("trace", updateTrace);
    on("focus", () => { const m = markers[state.focus]; if (m) map.setView(m.getLatLng(), Math.max(map.getZoom(), 17)); });
    on("layout", () => setTimeout(() => map.invalidateSize(), 220));
    updateNodes(); updateLinks(); updateTrace();
  },
  show() {
    setTimeout(() => { map.invalidateSize(); const m = markers[state.focus]; if (m && state.focus) { map.setView(m.getLatLng(), Math.max(map.getZoom(), 17)); state.focus = null; } }, 60);
  },
};
