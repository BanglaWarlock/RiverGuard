// Entry point: wires the views together. Nothing else in the app knows about the page layout.
import { state, on } from "./core/store.js";
import { load } from "./core/data.js";
import { connect } from "./core/live.js";
import { register, start, navigate } from "./core/router.js";
import { mountDrawer } from "./components/drawer.js";
import { h } from "./components/dom.js";
import { openHelp } from "./components/help.js";
import overview from "./views/overview.js";
import map from "./views/map.js";
import stream from "./views/stream.js";
import topology from "./views/topology.js";
import network from "./views/radio.js";
import flood from "./views/flood.js";
import routing from "./views/routing.js";
import { refreshTrace } from "./core/trace.js";
import { fmtClock } from "./core/time.js";

const $ = id => document.getElementById(id);

// theme
document.documentElement.dataset.theme = localStorage.getItem("rg_theme") || "light";
$("help-btn").onclick = openHelp;
$("theme-btn").onclick = () => {
  const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  document.documentElement.dataset.theme = next;
  localStorage.setItem("rg_theme", next);
};
$("refresh-btn").onclick = () => load();

// views
register("overview", overview, $("view-overview"));
register("map", map, $("view-map"));
register("topology", topology, $("view-topology"));
register("flood", flood, $("view-flood"));
register("network", network, $("view-network"));
register("routing", routing, $("view-routing"));
register("stream", stream, $("view-stream"));
document.querySelectorAll("[data-view]").forEach(b => (b.onclick = () => navigate(b.dataset.view)));
mountDrawer($("drawer"));

// status line + banners
function paintStatus() {
  $("live-status").replaceChildren(h("span", { class: "dot " + (state.live ? "live" : "") }),
    state.live ? "Live" : "Reconnecting…", state.loadedAt ? ` · updated ${fmtClock(state.loadedAt)}` : "");
  const banner = $("banner");
  if (state.error) { banner.hidden = false; banner.className = "banner error"; banner.textContent = state.error + " Retrying…"; }
  else if (!banner.dataset.build) banner.hidden = true;
}
["live", "loaded"].forEach(t => on(t, paintStatus));
on("nodes", refreshTrace);

// A new web build was deployed while this page was open: offer a reload, never force one.
on("newbuild", () => {
  const banner = $("banner");
  banner.dataset.build = "1";
  banner.hidden = false;
  banner.className = "banner info";
  banner.replaceChildren("A new version of the dashboard is available. ",
    h("button", { type: "button", class: "btn small", onclick: () => location.reload() }, "Reload"),
    h("button", { type: "button", class: "btn small ghost", onclick: () => { banner.hidden = true; } }, "Later"));
});

(async function boot() {
  start();
  await load();
  paintStatus();
  connect();
  setInterval(() => load("nodes", "flood"), 60000);        // safety net if the stream is quiet or down
})();
