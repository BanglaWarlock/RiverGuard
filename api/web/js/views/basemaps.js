// Basemap sources.
//  - "Offline map": vector tiles from the self-hosted file maps/riverguard.pmtiles (a PMTiles basemap file; the updater tool is planned separately).
//    One file, several looks: the style is chosen in the browser, so extra styles cost no extra storage.
//  - "Offline grid": a plain grid, used when the map file has not been installed.
//  - "OpenStreetMap (needs internet)": the public tile server, optional.
const L = window.L;

const STYLES = [
  ["auto", "Offline map (follows theme)"],
  ["light", "Offline map: Light"],
  ["dark", "Offline map: Dark"],
  ["white", "Offline map: White"],
  ["grayscale", "Offline map: Grayscale"],
  ["black", "Offline map: Black"],
];

export const BASEMAPS = [
  { key: "auto-online", label: "Automatic: online map, then offline" },
  { key: "auto-offline", label: "Automatic: offline map, then online" },
  ...STYLES.map(([style, label]) => ({ key: `vec-${style}`, label, style })),
  { key: "grid", label: "Offline grid" },
  { key: "osm", label: "OpenStreetMap (needs internet)" },
];

export const DEFAULT_KEY = "auto-online";
const MAP_URL = new URL("maps/riverguard.pmtiles", document.baseURI).href;

let info = undefined;          // undefined = not asked yet, null = no map installed, object = meta.json
let infoPromise = null;
let libPromise = null;
let tiles = null, current = null, mapRef = null, token = 0;

const sigOf = m => (m ? `${m.build}|${m.updated_at}|${m.size_bytes}` : "none");
let usedSig = "none";           // the map file the layer on screen was made from

/** meta.json of the installed map, or null when there is none. Asked once per page load; refreshMapInfo() asks again. */
export function mapInfo() {
  if (!infoPromise) infoPromise = refreshMapInfo();
  return infoPromise;
}

export function refreshMapInfo() {
  infoPromise = fetch("maps/meta.json", { cache: "no-store" })
    .then(r => (r.ok ? r.json() : null))
    .catch(() => null)
    .then(m => (info = m && m.build ? m : null));
  return infoPromise;
}

/** True when the installed map file is not the one on screen: it appeared, was replaced or was removed. Cheap (one small request). */
export async function mapChanged() {
  return sigOf(await refreshMapInfo()) !== usedSig;
}

function loadLib() {
  if (window.protomapsL) return Promise.resolve();
  if (!libPromise) {
    libPromise = new Promise((resolve, reject) => {
      const s = document.createElement("script");
      s.src = "vendor/protomaps-leaflet/protomaps-leaflet.js";
      s.onload = resolve;
      s.onerror = () => { libPromise = null; reject(new Error("map library failed to load")); };
      document.head.append(s);
    });
  }
  return libPromise;
}

function mapDate(m) {
  const t = m.osm_data_time || m.build_date || "";
  const d = /^\d{8}$/.test(t) ? `${t.slice(0, 4)}-${t.slice(4, 6)}-${t.slice(6)}` : t.slice(0, 10);
  return d;
}

function flavorFor(style) {
  return style === "auto" ? (document.documentElement.dataset.theme === "dark" ? "dark" : "light") : style;
}

// "Follows theme": redraw the vector layer when the theme button is used.
new MutationObserver(() => { if (shownVec === "auto" && mapRef) document.dispatchEvent(new CustomEvent("basemap-redraw")); })
  .observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });

let shownVec = null;           // style of the vector layer on screen ("auto", "light", ...) or null
export let basemapNote = "";   // what the page should tell the user about the last applyBasemap call

function clear(map) { if (tiles) { map.removeLayer(tiles); tiles = null; } shownVec = null; }

/** Public OpenStreetMap tiles. Resolves true when a tile arrives, false when they fail (offline) or take too long. */
function showOnline(map, my) {
  return new Promise(resolve => {
    const layer = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19, attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
    });
    let errors = 0, done = false;
    const finish = ok => {
      if (done) return; done = true; clearTimeout(timer);
      layer.off("tileload", onLoad); layer.off("tileerror", onErr);
      if (!ok || my !== token) { if (map.hasLayer(layer)) map.removeLayer(layer); } else tiles = layer;
      resolve(ok && my === token);
    };
    const onLoad = () => finish(true);
    const onErr = () => { if (++errors >= 3) finish(false); };
    const timer = setTimeout(() => finish(false), 6000);
    layer.on("tileload", onLoad); layer.on("tileerror", onErr);
    layer.addTo(map);
  });
}

/** The self-hosted vector map. Resolves true when it is on screen, false when it is not installed or cannot load. */
async function showVector(map, style, my) {
  const meta = await mapInfo();
  usedSig = sigOf(meta);
  if (!meta || my !== token) return false;
  try { await loadLib(); } catch { return false; }
  if (my !== token) return false;
  // The map is a set of files (see meta.files): the world overview (zoom 0-8) and one file per detailed area.
  // One drawing layer per file. The overview is drawn everywhere and stretched above its top zoom; an area file
  // appears from its own first zoom, only inside its rectangle, and is native up to its own top zoom (stretched
  // above that). Finer layers are drawn on top and are opaque, so they fully cover the coarser one (no doubled
  // labels). An older single-file map (meta.layers, or neither) is still understood.
  const sig = encodeURIComponent(sigOf(meta));        // a replaced file gets a new address, so no old cached pieces are mixed in
  let parts;
  if (Array.isArray(meta.files) && meta.files.length) {
    parts = meta.files.map(f => {
      const [w, south, e, north] = f.box;
      const isBase = f.minzoom === 0;
      return { url: `${new URL(`maps/${f.file}`, document.baseURI).href}?v=${sig}`, max: f.maxzoom, min: f.minzoom, bounds: isBase ? undefined : [[south, w], [north, e]] };
    });
  } else {
    parts = (meta.layers || []).map((text, i, all) => {
      const [box, zoom] = text.split(":");
      const [w, south, e, north] = box.split(",").map(Number);
      return { url: `${MAP_URL}?v=${sig}`, max: +zoom, min: 0, bounds: [[south, w], [north, e]], legacy: true };
    }).sort((x, y) => x.max - y.max);
    parts.forEach((part, i) => { part.min = i ? parts[i - 1].max + 1 : 0; if (!i) part.bounds = undefined; });
    if (!parts.length) parts.push({ url: `${MAP_URL}?v=${sig}`, max: meta.maxzoom || 15, min: 0 });
  }
  parts.sort((x, y) => x.max - y.max || x.min - y.min);
  const attribution = `© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors · <a href="https://protomaps.com">Protomaps</a> · map data ${mapDate(meta)}`;
  const drawn = parts.map((part, i) => window.protomapsL.leafletLayer({
    url: part.url,
    flavor: flavorFor(style),
    lang: "en",
    maxZoom: 19,
    maxNativeZoom: part.max + 1,                 // protomaps-leaflet draws 512 px tiles: view zoom N shows data zoom N-1
    minZoom: part.min ? part.min + 1 : 0,
    bounds: part.bounds,
    zIndex: i + 1,
    attribution: i === 0 ? attribution : "",
  }));
  tiles = drawn.length === 1 ? drawn[0] : L.layerGroup(drawn);
  tiles.addTo(map);
  shownVec = style;
  return true;
}

/** Show a basemap. Resolves to the key really shown ("osm", "vec-<style>" or "grid"), or null when a newer call
 *  replaced this one while it was loading. `basemapNote` then holds a sentence for the page (empty = nothing to say).
 *  Automatic modes try the real map first and only fall back, in order: online -> offline -> grid (or the reverse). */
export async function applyBasemap(map, key) {
  const my = ++token;
  mapRef = map; current = key;
  clear(map);
  basemapNote = "";
  const done = shown => (my === token ? shown : null);

  if (key === "grid") return done("grid");

  if (key === "osm") {   // chosen on purpose: show it as it is, tiles that cannot load stay blank
    tiles = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 19, attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>' }).addTo(map);
    return done("osm");
  }
  const style = key.startsWith("vec-") ? key.slice(4) : "auto";
  const online = () => showOnline(map, my);
  const offline = () => showVector(map, style, my);
  const order = key === "auto-offline" ? [["vec-" + style, offline], ["osm", online]] : key === "auto-online" ? [["osm", online], ["vec-" + style, offline]] : [[key, offline]];
  for (const [name, attempt] of order) {
    if (await attempt()) {
      if (my !== token) return null;
      if (name !== order[0][0]) basemapNote = name === "osm" ? "The offline map is not available; showing the online map." : "The online map could not be reached; showing the offline map.";
      return name;
    }
    if (my !== token) return null;
  }
  basemapNote = key.startsWith("vec-") && !(await mapInfo())
    ? "The server has no offline map (maps/meta.json was not found). Run the map download script and make sure the api container mounts api/web/maps. Showing the offline grid; the map is picked up automatically once it appears."
    : "Neither the online map nor the offline map is available; showing the offline grid.";
  return "grid";
}
