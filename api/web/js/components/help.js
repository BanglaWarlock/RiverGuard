// The Help window: controls per tab and how to read each export. Content lives in js/help-content.js.
import { h } from "./dom.js";
import { CONTROLS, EXPORTS } from "../help-content.js";

let dlg = null;

function build() {
  const nav = h("div", { class: "help-nav" });
  const body = h("div", { class: "help-body" });
  const sections = [
    ...CONTROLS.map(sec => ({ id: "c-" + sec.title, title: sec.title, node: h("section", { id: "help-c-" + sec.title.replace(/\W+/g, "") },
      h("h3", null, sec.title), h("dl", null, sec.items.flatMap(([k, v]) => [h("dt", null, k), h("dd", null, v)]))) })),
    { id: "exports", title: "Exports (CSV / JSON)", node: h("section", { id: "help-exports" }, h("h3", null, "Exports: what is in the files and how to read them"),
      h("p", { class: "muted" }, "CSV files open in Excel. Times are UTC; add 8 hours for Sarawak time."),
      ...EXPORTS.map(e => h("div", { class: "help-export" }, h("h4", null, e.name), h("p", { class: "muted" }, `${e.where} · ${e.note}`),
        h("table", { class: "data compact" }, h("tbody", null, e.columns.map(([c, m]) => h("tr", null, h("td", null, h("code", null, c)), h("td", null, m))))),
        e.howto ? h("p", { class: "help-howto" }, h("b", null, "How to read it: "), e.howto) : null))) },
  ];
  sections.forEach(s => { body.append(s.node); nav.append(h("button", { type: "button", onclick: () => s.node.scrollIntoView({ behavior: "smooth", block: "start" }) }, s.title)); });
  const box = h("div", { class: "help-box", role: "dialog", "aria-label": "Help" },
    h("div", { class: "help-head" }, h("h2", null, "How to use RiverGuard"), h("button", { type: "button", class: "icon-btn", title: "Close (Esc)", onclick: closeHelp }, "✕")),
    h("div", { class: "help-main" }, nav, body));
  const el = h("div", { class: "help-overlay", onclick: e => { if (e.target === el) closeHelp(); } }, box);
  return el;
}

export function openHelp() {
  if (!dlg) { dlg = build(); document.body.append(dlg); document.addEventListener("keydown", e => { if (e.key === "Escape") closeHelp(); }); }
  dlg.hidden = false;
}
export function closeHelp() { if (dlg) dlg.hidden = true; }
