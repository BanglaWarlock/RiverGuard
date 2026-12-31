// Raw live events, newest first. Useful for checking that the parser, Redis and the stream are all talking.
import { h } from "../components/dom.js";
import { button } from "../components/ui.js";
import { state, on, emit } from "../core/store.js";
import { fmtDateTime } from "../core/time.js";
import { downloadCsv, stamp } from "../core/export.js";

let root, list, status, filter = "all", paused = false, frozen = [];
const SHOWN = 250;

function render() {
  if (!root || root.hidden) return;
  const src = paused ? frozen : state.events;
  const rows = src.filter(e => filter === "all" || e.event === filter).slice(0, SHOWN);
  list.replaceChildren(...rows.map(e => h("div", { class: "line" },
    h("span", { class: "muted" }, fmtDateTime(e.at).slice(11)), h("span", { class: "ev " + e.event }, e.event), h("b", null, e.node_id || "—"),
    h("span", { class: "muted" }, JSON.stringify(e.payload ?? {}).slice(0, 170)))));
  if (!rows.length) list.append(h("p", { class: "empty" }, state.live ? "Connected. Waiting for events…" : "Not connected to the live stream."));
  status.replaceChildren(h("span", { class: "dot " + (state.live ? "live" : "") }), state.live ? `Live · ${state.events.length} events kept` : "Disconnected (retrying)");
}

export default {
  mount(el) {
    root = el;
    list = h("div", { class: "stream-list" });
    status = h("div", { class: "stream-status" });
    const sel = h("select", { onchange: e => { filter = e.target.value; render(); } },
      ["all", "telemetry", "route", "flood", "blacklist"].map(v => h("option", { value: v }, v === "all" ? "All events" : v)));
    const pause = button("Pause", () => { paused = !paused; frozen = [...state.events]; pause.textContent = paused ? "Resume" : "Pause"; render(); });
    root.append(h("div", { class: "toolbar-row" }, h("label", { class: "check" }, "Filter", sel), pause,
      button("Clear", () => { state.events.length = 0; frozen = []; emit("events"); render(); }),
      button("Export CSV", () => downloadCsv(`riverguard_events_${stamp()}.csv`, state.events.map(e => ({ time: e.at.toISOString(), event: e.event, node_id: e.node_id ?? "", payload: JSON.stringify(e.payload ?? {}) }))), "small"),
      status), list);
    ["events", "live"].forEach(t => on(t, render));
    render();
  },
  show: () => render(),
};
