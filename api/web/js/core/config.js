// Everything a deployer might want to tune lives here.

export const API_BASE = location.protocol.startsWith("http") ? location.origin : "http://127.0.0.1:8000";

// Where the map opens until nodes report a position (the Batu Kitang test basin).
export const MAP_CENTER = [1.449556, 110.499617];
export const MAP_ZOOM = 15;

// Water level (mm) -> severity. A reading below `max` belongs to that level.
export const FLOOD_LEVELS = [
  { key: "dry",     label: "Dry",     max: 750,      color: "var(--lvl0)" },
  { key: "watch",   label: "Watch",   max: 1500,     color: "var(--lvl1)" },
  { key: "warning", label: "Warning", max: 2250,     color: "var(--lvl2)" },
  { key: "flood",   label: "Flood",   max: Infinity, color: "var(--lvl3)" },
];

// A node not heard from for this long is "quiet" (seconds).
export const STALE_SECONDS = 15 * 60;

// Signal strength colours for links (dBm).
export const LINK_GOOD = -75;
export const LINK_MID = -85;

// How long to wait after a live event before re-fetching, so a burst of events costs one request.
export const REFRESH_DEBOUNCE_MS = 800;
export const EVENT_BUFFER = 500;
