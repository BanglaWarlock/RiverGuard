// A tiny shared store. Views read `state` and subscribe to topics; core/data.js writes and emits.
export const state = {
  nodes: [],            // GET /nodes
  flood: [],            // GET /flood/latest (one row per node with flood data)
  topology: null,       // GET /topology
  blacklists: [],       // GET /blacklists/current
  events: [],           // newest first, from the live stream
  selected: null,       // selected node_id
  trace: null,          // the route being traced: { src, dest, path, hops, complete }
  focus: null,          // node the map should fly to
  fetched: {},          // when each list was last fetched (ms), so ages keep counting between fetches
  live: false,          // is the stream connected
  loadedAt: null,
  error: null,
};

const subs = {};
export function on(topic, fn) { (subs[topic] ||= new Set()).add(fn); return () => subs[topic].delete(fn); }
export function emit(topic) { (subs[topic] || []).forEach(fn => { try { fn(); } catch (e) { console.error(topic, e); } }); }

export function select(nodeId) {
  state.selected = nodeId;
  emit("selected");
}
