// One place that talks to the REST API.
import { API_BASE } from "./config.js";

export class ApiError extends Error {
  constructor(path, status) { super(`${path} -> ${status}`); this.status = status; }
}

function query(params) {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params || {})) {
    if (v == null || v === "") continue;
    (Array.isArray(v) ? v : [v]).forEach(x => q.append(k, x));   // arrays repeat the key: node_id=a&node_id=b
  }
  const s = q.toString();
  return s ? "?" + s : "";
}

export async function get(path, params, { timeout = 15000 } = {}) {
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), timeout);
  try {
    const res = await fetch(API_BASE + path + query(params), { signal: ctl.signal });
    if (!res.ok) throw new ApiError(path, res.status);
    return await res.json();
  } finally {
    clearTimeout(timer);
  }
}
