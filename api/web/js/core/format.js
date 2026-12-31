// Number and status helpers shared by the views.
import { FLOOD_LEVELS, STALE_SECONDS } from "./config.js";

export const num = (v, digits = 0, unit = "") =>
  typeof v === "number" && isFinite(v) ? `${v.toFixed(digits)}${unit}` : "—";

export function floodLevel(wl) {
  if (typeof wl !== "number") return null;
  return FLOOD_LEVELS.find(l => wl < l.max) || FLOOD_LEVELS[FLOOD_LEVELS.length - 1];
}
export const levelIndex = lvl => (lvl ? FLOOD_LEVELS.indexOf(lvl) : -1);

// healthy | quiet (not heard for a while) | unknown
export function nodeStatus(node) {
  const age = node?.last_seen_age_s;
  if (age == null) return "unknown";
  return age > STALE_SECONDS ? "quiet" : "healthy";
}

// Fix quality: "fix" = this reading carried a valid GPS fix, "last-known" = position kept from an earlier fix,
// "none" = never had a position.
export function gpsState(row) {
  if (row == null || row.lat == null) return "none";
  return row.gps_fix === false ? "last-known" : "fix";
}

// Short label for a map pin or graph node: NODE-03 -> 03, anything else -> its last 4 characters.
export const shortId = id => (/^NODE-?0*(\d+)$/i.exec(id) || [])[1] ?? String(id).slice(-4);
