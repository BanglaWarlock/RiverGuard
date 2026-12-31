// The live stream (SSE). Keeps a short event log, triggers re-fetches, and notices a new web build.
import { API_BASE, EVENT_BUFFER } from "./config.js";
import { state, emit } from "./store.js";
import { load, refreshSoon } from "./data.js";

let knownBuild = null;
let wasDown = false;

// What each event type makes us re-fetch.
const REFRESH = {
  telemetry: ["nodes"],
  flood: ["flood", "nodes"],
  route: ["topology", "nodes"],         // /nodes carries each node's latest routing table
  blacklist: ["blacklists", "topology"],
};

function onEnvelope(env) {
  const data = env.data && typeof env.data === "object" ? env.data : {};
  const event = data.event;
  if (!event) return;

  if (event === "hello") {                       // first message on every connection: which web build is the server running?
    if (knownBuild && data.build && data.build !== knownBuild) emit("newbuild");
    knownBuild = knownBuild || data.build;
    return;
  }
  if (event === "resync") { load(); return; }    // events were missed (Redis dropped): re-read everything

  // flood/telemetry carry a payload; route and blacklist events carry small summary fields next to "event" instead
  const { event: _e, payload, ...summary } = data;
  state.events.unshift({ at: new Date(), event, node_id: env.node_id ?? payload?.node_id ?? null, payload: payload ?? (Object.keys(summary).length ? summary : null) });
  if (state.events.length > EVENT_BUFFER) state.events.length = EVENT_BUFFER;
  emit("events");
  if (REFRESH[event]) refreshSoon(...REFRESH[event]);
}

export function connect() {
  const es = new EventSource(API_BASE + "/stream");
  es.onopen = () => {
    state.live = true;
    emit("live");
    if (wasDown) { wasDown = false; load(); }    // we were disconnected, so events were missed
  };
  es.onerror = () => {                           // EventSource retries by itself
    state.live = false;
    wasDown = true;
    emit("live");
  };
  es.onmessage = e => {
    try { onEnvelope(JSON.parse(e.data)); } catch (err) { console.warn("bad stream message", err); }
  };
}
