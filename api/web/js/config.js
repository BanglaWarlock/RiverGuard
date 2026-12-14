// Default map center: Kuching, Sarawak until nodes are placed
const MAP_CENTER = [1.55, 110.35];
const MAP_ZOOM = 13;

// Auto-resolve API origin when served by FastAPI; fallback for local file:// testing
const API_BASE = window.location.protocol.startsWith("http")
    ? window.location.origin
    : "http://127.0.0.1:8000";

const LINK_GOOD = -75;
const LINK_MID = -85;   // RSSI thresholds (dBm)

// Water level thresholds (mm) -> severity class (0..3)
const FLOOD_CLASSES = [
    { maxMm: 750, label: "Dry", color: "var(--level0)" },
    { maxMm: 1500, label: "Watch", color: "var(--level1)" },
    { maxMm: 2250, label: "Warning", color: "var(--level2)" },
    { maxMm: Infinity, label: "Flood", color: "var(--level3)" },
];

const floodClassMm = (mm) =>
    FLOOD_CLASSES.find(c => mm < c.maxMm) || FLOOD_CLASSES[FLOOD_CLASSES.length - 1];

const linkColor = (rssi) =>
    rssi == null ? "var(--link-none)"
        : rssi > LINK_GOOD ? "var(--link-good)"
            : rssi > LINK_MID ? "var(--link-mid)"
                : "var(--link-bad)";