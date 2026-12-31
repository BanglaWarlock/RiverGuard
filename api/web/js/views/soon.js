// Placeholder for tabs that arrive in a later stage.
import { h } from "../components/dom.js";

export const soon = (title, stage, what) => ({
  mount(el) { el.append(h("div", { class: "soon" }, h("h2", null, title), h("p", null, what), h("p", { class: "muted" }, `Planned for ${stage}.`))); },
});
