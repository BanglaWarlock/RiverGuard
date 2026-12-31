import { h } from "./dom.js";
import { floodLevel } from "../core/format.js";

export function levelBadge(wl) {
  const lvl = floodLevel(wl);
  return h("span", { class: "badge", style: { background: lvl ? lvl.color : "var(--muted)" } }, lvl ? lvl.label : "No data");
}

export const statCard = (label, value, sub, tone) =>
  h("div", { class: "stat" + (tone ? " " + tone : "") },
    h("div", { class: "stat-label" }, label),
    h("div", { class: "stat-value" }, value),
    sub ? h("div", { class: "stat-sub" }, sub) : null);

export const section = (title, tools, ...body) =>
  h("section", { class: "card" },
    h("div", { class: "card-head" }, h("h2", null, title), h("div", { class: "card-tools" }, tools)),
    h("div", { class: "card-body" }, body));

export const button = (label, onclick, cls = "") => h("button", { type: "button", class: "btn " + cls, onclick }, label);
export const empty = text => h("p", { class: "empty" }, text);
