// A time-range control: a few presets ("Last 24 hours") plus "Custom…" with two date-time boxes.
// Used by the Routing tab and the node inspector. (Flood and Network have their own copy inside metricPage.js,
// which also supports drag-to-zoom.)
import { h } from "./dom.js";

const HOURS = { "1h": 1, "3h": 3, "6h": 6, "12h": 12, "24h": 24, "3d": 72, "7d": 168, "30d": 720 };
const LABEL = { "1h": "Last hour", "3h": "Last 3 hours", "6h": "Last 6 hours", "12h": "Last 12 hours", "24h": "Last 24 hours", "3d": "Last 3 days", "7d": "Last 7 days", "30d": "Last 30 days" };
const BUCKET_BY_HOURS = [[1.5, "1m"], [8, "5m"], [30, "15m"], [96, "30m"], [200, "1h"], [700, "3h"], [1500, "6h"], [Infinity, "1d"]];

export const toLocalInput = ms => { const d = new Date(ms); return new Date(ms - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16); };
export const bucketForHours = hrs => BUCKET_BY_HOURS.find(([limit]) => hrs <= limit)[1];

/**
 * presets: ["6h", "24h", ...]   state: { range, from, to } (from/to are datetime-local strings, used when range is "custom")
 * onChange(state) is called when the choice changes (for custom: only once both dates are valid and from < to).
 * Returns { el, state, query(), window(), hours(), label() }.
 */
export function rangePicker({ presets, state, onChange }) {
  const st = state;
  if (!st.from || !st.to) { st.to = toLocalInput(Date.now()); st.from = toLocalInput(Date.now() - 24 * 3600000); }
  const warn = h("span", { class: "range-warn", hidden: true }, "Start must be before the end");
  const fromIn = h("input", { type: "datetime-local", value: st.from, onchange: e => { st.from = e.target.value; apply(); } });
  const toIn = h("input", { type: "datetime-local", value: st.to, onchange: e => { st.to = e.target.value; apply(); } });
  const custom = h("span", { class: "custom-range", hidden: st.range !== "custom" }, fromIn, " to ", toIn, warn);
  const select = h("select", { onchange: e => { st.range = e.target.value; custom.hidden = st.range !== "custom"; apply(); } },
    [...presets.map(k => h("option", { value: k, selected: k === st.range }, LABEL[k])), h("option", { value: "custom", selected: st.range === "custom" }, "Custom dates…")]);

  const valid = () => st.range !== "custom" || (st.from && st.to && new Date(st.from) < new Date(st.to));
  function apply() { warn.hidden = valid(); if (valid()) onChange?.(st); }
  // the time window as [fromMs, toMs]
  const windowMs = () => (st.range === "custom" ? [+new Date(st.from), +new Date(st.to)] : [Date.now() - HOURS[st.range] * 3600000, Date.now()]);
  const stampOf = ms => new Date(ms).toISOString().slice(0, 16).replace(/[-:T]/g, "");
  return {
    el: h("span", { class: "range-picker" }, h("label", { class: "check" }, "Range", select), custom),
    state: st,
    window: windowMs,
    hours: () => { const [a, b] = windowMs(); return (b - a) / 3600000; },
    // API query: relative ranges use ?last=, custom ranges use from/to
    query: () => (st.range === "custom" ? { from: new Date(st.from).toISOString(), to: new Date(st.to).toISOString() } : { last: st.range }),
    label: () => (st.range === "custom" ? `${stampOf(+new Date(st.from))}-${stampOf(+new Date(st.to))}` : st.range),
  };
}
