// Loads data into the store and keeps it fresh. Views never call the API for the shared lists themselves.
import { get } from "./api.js";
import { state, emit } from "./store.js";
import { REFRESH_DEBOUNCE_MS } from "./config.js";

const LOADERS = {
  nodes:      async () => { state.nodes = await get("/nodes"); state.fetched.nodes = Date.now(); },
  flood:      async () => { state.flood = await get("/flood/latest"); state.fetched.flood = Date.now(); },
  topology:   async () => { state.topology = await get("/topology"); },
  blacklists: async () => { state.blacklists = await get("/blacklists/current"); },
};

export async function load(...kinds) {
  const names = kinds.length ? kinds : Object.keys(LOADERS);
  const results = await Promise.allSettled(names.map(n => LOADERS[n]()));
  results.forEach((r, i) => { if (r.status === "rejected") console.warn("load", names[i], r.reason); });
  state.error = results.every(r => r.status === "rejected") ? "The API is not reachable." : null;
  if (!state.error) state.loadedAt = new Date();
  names.forEach(n => emit(n));
  emit("loaded");
}

// A burst of live events costs one request per kind.
const pending = new Set();
let timer = null;
export function refreshSoon(...kinds) {
  kinds.forEach(k => pending.add(k));
  if (timer) return;
  timer = setTimeout(() => {
    const kinds2 = [...pending];
    pending.clear();
    timer = null;
    load(...kinds2);
  }, REFRESH_DEBOUNCE_MS);
}

// Lookups the views share.
export const nodeById = id => state.nodes.find(n => n.node_id === id);
export const floodById = id => state.flood.find(f => f.node_id === id);

// Seconds since a node/row was last heard, still counting between fetches (uses the server's own age figure).
export const ageNow = (ageS, kind) => (ageS == null ? null : ageS + (Date.now() - (state.fetched[kind] || Date.now())) / 1000);
