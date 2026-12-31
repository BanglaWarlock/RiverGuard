// The API sends UTC ISO strings ending in 'Z', so Date parses them correctly. Display is in the browser's zone.

export const parseTs = s => (s ? new Date(s) : null);

const pad = n => String(n).padStart(2, "0");

export function fmtClock(d) {
  return d ? `${pad(d.getHours())}:${pad(d.getMinutes())}` : "—";
}
export function fmtDateTime(d) {
  return d ? `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}` : "—";
}
export function fmtShortDate(d) {
  return d ? `${pad(d.getDate())}/${pad(d.getMonth() + 1)} ${fmtClock(d)}` : "—";
}

// 95 -> "1m 35s ago", 4000 -> "1h 6m ago"
export function ago(seconds) {
  if (seconds == null) return "never";
  const s = Math.max(0, Math.round(seconds));
  if (s < 60) return `${s}s ago`;
  if (s < 3600) return `${Math.floor(s / 60)}m ${s % 60}s ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ${Math.floor((s % 3600) / 60)}m ago`;
  return `${Math.floor(s / 86400)}d ${Math.floor((s % 86400) / 3600)}h ago`;
}
