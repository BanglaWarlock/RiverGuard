# RiverGuard web dashboard

Plain HTML, CSS and JavaScript (ES modules). No build step, no npm, no CDN: everything it needs is in this folder,
so it works with no internet. The API serves it at `/` (see `main.py`).

```
index.html            page shell: header, one <section> per view, the inspector drawer
css/                  base (layout, colours, dark mode) · components · views
vendor/leaflet/       the map library, copied in (do not edit)
js/main.js            entry point: registers the views, wires the header, boots
js/core/              no DOM here
  config.js           thresholds, map centre, timings: the file to tune
  api.js              the only code that calls fetch() for REST
  store.js            shared state + tiny publish/subscribe
  data.js             loads /nodes /flood/latest /topology /blacklists/current, debounced refresh
  live.js             the SSE stream: event log, refresh triggers, resync, "new version" detection
  router.js           #/overview style routing between views
  islands.js          groups nodes into islands (connected components of the /topology links)
  links.js            radio links as node pairs (both ends' signal, blacklisted pairs kept), link quality
  format.js time.js export.js   helpers (status, dates, CSV/JSON download)
js/components/        reusable UI: dom.js (element builders), chart.js, table.js, drawer.js, ui.js
js/views/             one file per tab: overview, map, stream (+ basemaps.js)
```

## Rules that keep it maintainable
- Build DOM with `h()` / `svg()` from `components/dom.js`. They set text with `textContent`, never `innerHTML`.
- Views read `state` and subscribe with `on("topic", fn)`. They do not fetch the shared lists themselves.
- All thresholds and tunables go in `core/config.js`.
- New tab: add a `<section id="view-x" class="view" hidden>` and a header button in `index.html`, create
  `js/views/x.js` exporting `{ mount(root), show?() }`, then `register("x", view, root)` in `main.js`.

## How updates reach the browser
The API sends `Cache-Control: no-cache` for these files, so every load revalidates (cheap 304 when unchanged).
There are no version numbers to maintain. The stream also sends a hash of this folder when it connects; if an open
page sees a different hash it shows a "new version available" banner instead of reloading by itself.

## Live data
`/stream` events trigger a debounced re-fetch of the affected list. `resync` (server lost Redis) and a stream
reconnect re-read everything.

## Stage 2 additions

- `js/views/network.js`: the Network tab (graph). Layout lives in `js/core/layout.js` (force-directed per island, islands packed in rows). Dragged positions are saved in localStorage (`rg_graph_positions`); "Re-layout" forgets them.
- `js/core/trace.js`: route tracing. Follows each node's `routes_latest.r` next-hop entries from a source to a destination. One shared `state.trace`, drawn by the graph, the map and the inspector. Start a trace by clicking a row in the inspector's routing table, or shift-click a node while another is selected.
- `js/components/chart.js`: the legend is clickable (hide or show a line, double-click = only this one). Pass `key` to remember the choice across refreshes.
- Traffic chart in the inspector has four views (Activity, Heard ÷ sent, Sent / received, Counters).

## Stage 3 additions

- `js/views/flood.js`: Flood tab. Calls `/flood/series` (bucket chosen from the range) and `/flood/summary`. Metric, value (average / highest / lowest), range (incl. custom) and island filter are plain selects; all exports are built in the browser.
- `js/views/history.js`: History tab. Loads `/route-changes?kind=change` and `/blacklists` for the range, then rebuilds the network at the scrubbed time with `/topology?at=`. Jumping to a route change also fetches the instant before it and highlights links that appeared (green) or disappeared (red dashed). Node positions come from the Network tab (`currentPositions()` in `views/network.js`), so both pictures match.
- Snapshots are cached (80 newest). Playing the range asks for one snapshot at a time, so a slow API just lowers the frame rate.

## Stage 3b (reworked tabs)

Tabs: Overview, Map, **Topology** (the node/link graph with route tracing), Flood, **Network** (LoRa signal and traffic charts), **Routing** (replay of route changes).

- `js/components/metricPage.js`: shared page for Flood and Network. One island at a time (first island by default), a searchable scrollable node list (click = chart only that node, Ctrl/Shift-click = add), a carousel over the metrics (arrows, pills, keyboard left/right), "Draw: Auto / Each node / Island summary" (Auto draws a min-max band with an average line once an island has more than 12 nodes), drag across the chart to zoom (it re-fetches at a finer bucket; "Reset zoom" returns).
- `js/views/flood.js` and `js/views/radio.js` only describe their metrics, fetching and list columns.
- `js/views/radio.js` uses `GET /radio/series` (new, `api/routes_radio.py`): per node per bucket RSSI/SNR (avg/min/max over direct neighbours), neighbour count, packets sent/received per minute and the heard/sent ratio.
- `js/views/routing.js`: scope (all islands, one island, or custom set) filters the graph, both feeds and both CSV files. The feeds list every event of the range and scroll to follow the playhead; click a row to jump there. Nodes can be dragged (positions are shared with Topology).
- Charts keep their size when empty or when every line is hidden, and with more than 12 lines the legend is replaced by hover identification.

## Help, ranges and exports

- `js/help-content.js` is the single source of the user guide (controls and export columns). The Help button (`components/help.js`) shows it; `node tools/build_guide.mjs > docs/WEB_GUIDE.md` writes the same text as markdown. Add a line there whenever you add a control or an export.
- `js/components/rangePicker.js`: preset ranges plus custom start/end, used by the Routing tab and the inspector. Flood and Network have the same choice built into `metricPage.js` (plus drag-to-zoom).
- Routing: the graph frame is fixed per scope, so dragging a node never rescales the picture.

## Stage 4: offline map

- Default basemap is "Automatic": online OpenStreetMap first (a tile must arrive within 6 s, else 3 tile errors), then the offline file, then the grid with a note. "Automatic: offline first" reverses the first two. The Map tab draws `maps/riverguard.pmtiles` (one vector file, served by the API like any other static file; the browser reads it with HTTP Range requests, which Starlette supports). `maps/meta.json` says which build it is and the date of the OpenStreetMap data.
- `js/views/basemaps.js` loads `vendor/protomaps-leaflet/` (BSD-3, vendored, no CDN) only when a vector style is chosen. Styles (Light, Dark, White, Grayscale, Black, and "follows theme") are chosen in the browser, so they cost no extra storage. If `maps/meta.json` is missing the map falls back to the offline grid and shows a note.
- `web_build.py` ignores `maps/`, so installing a new map never triggers the "new version available" bar.
- The map file is installed by hand for now (a map updater tool is planned as its own task). The page notices a file that appears, changes or disappears within a minute, without a reload (`maps/meta.json` is re-read every 60 s while the Map tab is open; the file URL carries `?v=<build|updated_at|size>` so a replaced file is never mixed with cached pieces of the old one). `meta.json` may list `layers` (`"min_lon,min_lat,max_lon,max_lat:maxzoom"`, widest first); `basemaps.js` draws one layer per entry and stretches coarser layers where there is no finer data.
