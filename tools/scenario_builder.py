"""
RiverGuard Scenario Builder
Generates a deterministic-yet-realistic 11-node river mesh topology:
  - Spur wing: NODE-01 .. NODE-05 connect individually to NODE-X
  - Bridge:    NODE-X links the spur wing to the dense mesh wing
  - Mesh wing: NODE-06 .. NODE-10 + NODE-X are richly interconnected
               with deliberately varied link qualities so Dijkstra
               demonstrates multi-hop detours over weak direct links.
"""

import datetime
import heapq
import json
import math
import os
import random

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
SCENARIO_FILE = os.path.join(DATA_DIR, "scenario.json")

# Center point: Sungai Sarawak Kiri (Batu Kitang river bend, away from campus)
CENTER_LAT = 1.4460
CENTER_LNG = 110.2840

RSSI_MIN, RSSI_MAX = -105.0, -48.0
SNR_MIN, SNR_MAX = 2.0, 12.0

PREVIEW_FILE = os.path.join(DATA_DIR, "scenario_preview.html")

def cost_from(rssi: float, snr: float) -> float:
    """Unified link cost formula (lower = stronger link)."""
    rssi_norm = max(0.0, min(1.0, (rssi - RSSI_MIN) / (RSSI_MAX - RSSI_MIN)))
    snr_norm = max(0.0, min(1.0, (snr - SNR_MIN) / (SNR_MAX - SNR_MIN)))
    goodness = (rssi_norm + snr_norm) / 2.0
    return round(10.0 * (1.0 - goodness), 1)

def build_preview_html(scenario: dict) -> str:
    """Generate a self-contained interactive HTML visualizer in tools/data/scenario_preview.html."""
    adj = build_adjacency(scenario["links"])
    all_routes = {}
    for nid in scenario["nodes"]:
        all_routes[nid] = dijkstra(adj, nid)

    payload = {
        "cluster_name": scenario["cluster_name"],
        "generated_at": scenario["generated_at"],
        "gateway": scenario["gateway"],
        "center": scenario["center"],
        "nodes": scenario["nodes"],
        "coordinates": scenario["coordinates"],
        "links": scenario["links"],
        "routes": all_routes,
        "decisions": scenario["routing_decisions"],
        "blacklist_timeline": scenario["blacklist_timeline"],
        "handoff": scenario.get("simulator_handoff", {}),
    }

    html_doc = """<!DOCTYPE html>
    <html lang="en">
    <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>RiverGuard — Seeded Scenario Preview</title>
    <style>
    :root {
        --bg: #0f172a; --panel: #1e293b; --border: #334155;
        --text: #f1f5f9; --muted: #94a3b8; --accent: #38bdf8;
        --gw: #f59e0b; --good: #22c55e; --mid: #f97316; --bad: #ef4444;
    }
    * { box-sizing: border-box; }
    body { margin: 0; font-family: system-ui, -apple-system, sans-serif; background: var(--bg); color: var(--text); }
    header { padding: 14px 24px; background: #0b1120; border-bottom: 1px solid var(--border); display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px; }
    header h1 { margin: 0; font-size: 18px; }
    header .sub { font-size: 12px; color: var(--muted); }
    .badge { background: rgba(245, 158, 11, 0.18); color: var(--gw); border: 1px solid var(--gw); padding: 3px 10px; border-radius: 999px; font-size: 12px; font-weight: 600; }
    .layout { display: grid; grid-template-columns: 1.35fr 1fr; gap: 18px; padding: 20px; max-width: 1440px; margin: 0 auto; }
    @media (max-width: 980px) { .layout { grid-template-columns: 1fr; } }
    .card { background: var(--panel); border: 1px solid var(--border); border-radius: 10px; padding: 16px; }
    .card h2 { margin: 0 0 10px; font-size: 15px; color: var(--accent); text-transform: uppercase; letter-spacing: 0.04em; }
    svg { width: 100%; height: 480px; background: #0b1120; border-radius: 8px; border: 1px solid var(--border); display: block; }
    .legend { display: flex; gap: 16px; flex-wrap: wrap; font-size: 12px; color: var(--muted); margin-top: 10px; }
    .dot { display: inline-block; width: 10px; height: 10px; border-radius: 50%; margin-right: 5px; vertical-align: middle; }
    .controls { display: flex; gap: 10px; flex-wrap: wrap; align-items: center; margin-bottom: 12px; }
    select, button { background: #0b1120; color: var(--text); border: 1px solid var(--border); padding: 6px 10px; border-radius: 6px; font-size: 13px; cursor: pointer; }
    button:hover { border-color: var(--accent); }
    .route-box { background: #0b1120; border: 1px solid var(--border); border-radius: 8px; padding: 12px; font-size: 13px; line-height: 1.55; margin-bottom: 14px; }
    .path-pill { font-family: monospace; font-size: 13px; color: var(--accent); font-weight: 600; }
    table { width: 100%; border-collapse: collapse; font-size: 12px; }
    th, td { text-align: left; padding: 6px 8px; border-bottom: 1px solid var(--border); }
    th { color: var(--muted); font-weight: 600; }
    .scroll { max-height: 250px; overflow-y: auto; }
    .dim { opacity: 0.14; }
    .march { stroke-dasharray: 8 6; animation: march 0.8s linear infinite; }
    @keyframes march { to { stroke-dashoffset: -28; } }
    #tip { position: fixed; pointer-events: none; background: #0b1120; border: 1px solid var(--accent); padding: 8px 10px; border-radius: 6px; font-size: 12px; display: none; z-index: 20; line-height: 1.45; }
    </style>
    </head>
    <body>
    <header>
    <div>
        <h1 id="title">RiverGuard Scenario Preview</h1>
        <div class="sub" id="subtitle"></div>
    </div>
    <div class="badge" id="gw-badge"></div>
    </header>

    <div class="layout">
    <div class="card">
        <h2>Topology & All-Pairs Path Tracer</h2>
        <div class="controls">
        <label>From: <select id="src-sel"></select></label>
        <label>To: <select id="dst-sel"></select></label>
        <button type="button" id="gw-btn">Trace to Gateway</button>
        <label><input type="checkbox" id="anim-chk" checked> Animate flow</label>
        <label><input type="checkbox" id="dim-chk" checked> Dim non-path</label>
        </div>
        <svg id="net-svg" viewBox="0 0 820 480"></svg>
        <div class="legend">
        <span><i class="dot" style="background:var(--gw)"></i>Elected LoRa→MQTT Gateway</span>
        <span><i class="dot" style="background:var(--accent)"></i>Mesh / Bridge Node</span>
        <span><i class="dot" style="background:#a855f7"></i>Spur Node</span>
        <span><i class="dot" style="background:var(--good)"></i>Strong (>-75 dBm)</span>
        <span><i class="dot" style="background:var(--mid)"></i>Fair (-75..-85 dBm)</span>
        <span><i class="dot" style="background:var(--bad)"></i>Weak (<-85 dBm)</span>
        </div>
    </div>

    <div class="card">
        <h2>Selected Route Decision</h2>
        <div class="route-box" id="route-detail">Select source and destination nodes.</div>

        <h2>All Destinations From <span id="tbl-node">NODE-01</span></h2>
        <div class="scroll">
        <table>
            <thead><tr><th>Dest</th><th>Next Hop</th><th>Hops</th><th>Cost</th><th>Full Path</th></tr></thead>
            <tbody id="route-tbody"></tbody>
        </table>
        </div>

        <h2 style="margin-top:16px;">Blacklist Timeline & Seeded State</h2>
        <div id="meta-box" class="route-box" style="margin-bottom:0;"></div>
    </div>
    </div>

    <div id="tip"></div>

    <script>
    const DATA = __PAYLOAD__;

    document.getElementById("title").textContent = `RiverGuard — ${DATA.cluster_name}`;
    document.getElementById("subtitle").textContent =
    `Center: ${DATA.center.lat}, ${DATA.center.lng} · ${DATA.nodes.length} nodes · ${DATA.links.length} bidirectional links · Generated ${DATA.generated_at}`;
    document.getElementById("gw-badge").textContent = `LoRa→MQTT Gateway: ${DATA.gateway}`;

    // Map lat/lng coordinates cleanly into SVG space (820x480)
    const lats = DATA.nodes.map(n => DATA.coordinates[n].lat);
    const lngs = DATA.nodes.map(n => DATA.coordinates[n].lng);
    const minLat = Math.min(...lats), maxLat = Math.max(...lats);
    const minLng = Math.min(...lngs), maxLng = Math.max(...lngs);

    const pos = {};
    DATA.nodes.forEach(n => {
    const c = DATA.coordinates[n];
    const x = 90 + ((c.lng - minLng) / (maxLng - minLng || 1)) * 640;
    const y = 410 - ((c.lat - minLat) / (maxLat - minLat || 1)) * 340;
    pos[n] = { x, y, role: c.role };
    });

    function rssiColor(rssi) {
    if (rssi > -75) return "#22c55e";
    if (rssi > -85) return "#f97316";
    return "#ef4444";
    }

    const NS = "http://www.w3.org/2000/svg";
    const svg = document.getElementById("net-svg");
    const tip = document.getElementById("tip");

    // Draw links
    DATA.links.forEach(l => {
    const line = document.createElementNS(NS, "line");
    line.setAttribute("x1", pos[l.a].x); line.setAttribute("y1", pos[l.a].y);
    line.setAttribute("x2", pos[l.b].x); line.setAttribute("y2", pos[l.b].y);
    line.setAttribute("stroke", rssiColor(l.ab.rssi));
    line.setAttribute("stroke-width", 2.5);
    line.setAttribute("class", "edge");
    line.dataset.a = l.a; line.dataset.b = l.b;
    line.dataset.ox1 = pos[l.a].x; line.dataset.oy1 = pos[l.a].y;
    line.dataset.ox2 = pos[l.b].x; line.dataset.oy2 = pos[l.b].y;
    line.dataset.baseColor = rssiColor(l.ab.rssi);

    line.addEventListener("mousemove", ev => {
        tip.style.display = "block";
        tip.style.left = (ev.clientX + 12) + "px";
        tip.style.top = (ev.clientY + 12) + "px";
        tip.innerHTML = `<b>${l.a} ⇄ ${l.b}</b><br>` +
        `${l.a}→${l.b}: ${l.ab.rssi} dBm · SNR ${l.ab.snr} · cost ${l.ab.cost}<br>` +
        `${l.b}→${l.a}: ${l.ba.rssi} dBm · SNR ${l.ba.snr} · cost ${l.ba.cost}`;
    });
    line.addEventListener("mouseleave", () => tip.style.display = "none");
    svg.appendChild(line);
    });

    // Draw nodes
    DATA.nodes.forEach(n => {
    const g = document.createElementNS(NS, "g");
    g.setAttribute("class", "node");
    g.dataset.id = n;
    g.style.cursor = "pointer";

    const isGw = n === DATA.gateway;
    const isSpur = pos[n].role === "spur_leaf";
    const circle = document.createElementNS(NS, "circle");
    circle.setAttribute("cx", pos[n].x);
    circle.setAttribute("cy", pos[n].y);
    circle.setAttribute("r", isGw ? 19 : 15);
    circle.setAttribute("fill", "#0f172a");
    circle.setAttribute("stroke", isGw ? "#f59e0b" : (isSpur ? "#a855f7" : "#38bdf8"));
    circle.setAttribute("stroke-width", isGw ? 3.5 : 2.5);

    const label = document.createElementNS(NS, "text");
    label.setAttribute("x", pos[n].x);
    label.setAttribute("y", pos[n].y + 4);
    label.setAttribute("text-anchor", "middle");
    label.setAttribute("fill", "#f1f5f9");
    label.setAttribute("font-size", "10");
    label.setAttribute("font-weight", "600");
    label.textContent = n.replace("NODE-", "");

    g.appendChild(circle);
    g.appendChild(label);

    if (isGw) {
        const gwTag = document.createElementNS(NS, "text");
        gwTag.setAttribute("x", pos[n].x);
        gwTag.setAttribute("y", pos[n].y - 24);
        gwTag.setAttribute("text-anchor", "middle");
        gwTag.setAttribute("fill", "#f59e0b");
        gwTag.setAttribute("font-size", "10");
        gwTag.setAttribute("font-weight", "700");
        gwTag.textContent = "GATEWAY";
        g.appendChild(gwTag);
    }

    g.addEventListener("click", () => {
        srcSel.value = n;
        updateExplorer();
    });
    svg.appendChild(g);
    });

    const srcSel = document.getElementById("src-sel");
    const dstSel = document.getElementById("dst-sel");
    DATA.nodes.forEach(n => {
    srcSel.add(new Option(n === DATA.gateway ? `${n} (Gateway)` : n, n));
    dstSel.add(new Option(n === DATA.gateway ? `${n} (Gateway)` : n, n));
    });
    srcSel.value = "NODE-01";
    dstSel.value = "NODE-06";

    function updateExplorer() {
    const src = srcSel.value;
    if (dstSel.value === src) {
        dstSel.value = DATA.nodes.find(n => n !== src);
    }
    const dst = dstSel.value;
    const routes = DATA.routes[src] || {};
    const chosen = routes[dst];

    // Populate full routing table for src
    document.getElementById("tbl-node").textContent = src;
    const tbody = document.getElementById("route-tbody");
    tbody.innerHTML = Object.keys(routes).sort().map(d => {
        const r = routes[d];
        const active = d === dst ? ' style="background:rgba(56,189,248,0.14)"' : "";
        return `<tr${active}><td><b>${d}</b></td><td>${r.next_hop}</td><td>${r.hops}</td><td>${r.cost}</td><td class="path-pill">${r.path.join(" > ")}</td></tr>`;
    }).join("");

    // Decision explanation
    const detour = (DATA.decisions.detours || []).find(x => x.source === src && x.destination === dst);
    const directLink = DATA.links.find(l => (l.a === src && l.b === dst) || (l.b === src && l.a === dst));
    let reasonText = "";
    if (detour) {
        reasonText = detour.reason;
    } else if (chosen && chosen.hops === 1 && directLink) {
        const dir = directLink.a === src ? directLink.ab : directLink.ba;
        reasonText = `Direct 1-hop RF link chosen (RSSI ${dir.rssi} dBm, SNR ${dir.snr} dB, cost ${dir.cost}).`;
    } else if (chosen) {
        reasonText = `No direct RF link between ${src} and ${dst}; lowest-cost multi-hop path selected by Dijkstra.`;
    }

    document.getElementById("route-detail").innerHTML = chosen
        ? `<div><b>Chosen Path:</b> <span class="path-pill">${chosen.path.join(" > ")}</span> (${chosen.hops} hop${chosen.hops > 1 ? "s" : ""}, total cost <b>${chosen.cost}</b>)</div>` +
        `<div style="margin-top:6px;color:#cbd5e1;">${reasonText}</div>`
        : "No route available.";

    // Highlight path on SVG
    const path = chosen ? chosen.path : [];
    const onNodes = new Set(path);
    const anim = document.getElementById("anim-chk").checked;
    const dim = document.getElementById("dim-chk").checked;

    svg.querySelectorAll(".edge").forEach(ln => {
        ln.classList.remove("dim", "march");
        ln.setAttribute("stroke", ln.dataset.baseColor);
        ln.setAttribute("stroke-width", 2.5);
        ln.setAttribute("x1", ln.dataset.ox1); ln.setAttribute("y1", ln.dataset.oy1);
        ln.setAttribute("x2", ln.dataset.ox2); ln.setAttribute("y2", ln.dataset.oy2);

        let idx = -1;
        for (let i = 0; i < path.length - 1; i++) {
        if ((path[i] === ln.dataset.a && path[i + 1] === ln.dataset.b) ||
            (path[i] === ln.dataset.b && path[i + 1] === ln.dataset.a)) {
            idx = i; break;
        }
        }
        if (idx >= 0) {
        ln.setAttribute("stroke", "#38bdf8");
        ln.setAttribute("stroke-width", 4.5);
        if (anim) {
            if (ln.dataset.a !== path[idx]) {
            ln.setAttribute("x1", ln.dataset.ox2); ln.setAttribute("y1", ln.dataset.oy2);
            ln.setAttribute("x2", ln.dataset.ox1); ln.setAttribute("y2", ln.dataset.oy1);
            }
            ln.classList.add("march");
        }
        } else if (dim && path.length) {
        ln.classList.add("dim");
        }
    });

    svg.querySelectorAll(".node").forEach(g => {
        g.classList.toggle("dim", dim && path.length && !onNodes.has(g.dataset.id));
    });
    }

    srcSel.onchange = updateExplorer;
    dstSel.onchange = updateExplorer;
    document.getElementById("anim-chk").onchange = updateExplorer;
    document.getElementById("dim-chk").onchange = updateExplorer;
    document.getElementById("gw-btn").onclick = () => {
    if (srcSel.value === DATA.gateway) {
        srcSel.value = DATA.nodes.find(n => n !== DATA.gateway);
    }
    dstSel.value = DATA.gateway;
    updateExplorer();
    };

    // Populate metadata & blacklist timeline
    const blHtml = (DATA.blacklist_timeline || []).map(b =>
    `<div>• Day -${b.day_offset}d (v${b.v}, seq ${b.sequence}): ${b.edges.length ? b.edges.map(e => e.join(" ⇄ ")).join(", ") : "cleared (all links active)"}</div>`
    ).join("");
    const sampleHandoff = DATA.handoff[srcSel.value];
    document.getElementById("meta-box").innerHTML =
    `<div><b>Blacklist History:</b></div>${blHtml}` +
    `<div style="margin-top:8px;"><b>Simulator Handoff Ready:</b> ${Object.keys(DATA.handoff).length ? "Yes (sequences & counters saved in scenario.json)" : "Run seed_db first"}</div>`;

    updateExplorer();
    </script>
    </body>
    </html>"""

    html_doc = html_doc.replace("__PAYLOAD__", json.dumps(payload))
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(PREVIEW_FILE, "w", encoding="utf-8") as f:
        f.write(html_doc)
    return PREVIEW_FILE

def _node_coordinates() -> dict:
    """Place NODE-01..05 upstream (west), NODE-X at the river junction,
    and NODE-06..10 in a downstream cluster (east)."""
    coords = {
        "NODE-X": {"lat": CENTER_LAT, "lng": CENTER_LNG, "role": "gateway_bridge"},
    }
    # Spur nodes NODE-01..05 fanning upstream along tributaries
    spur_offsets = [
        (-0.0065, -0.0080),
        (-0.0030, -0.0110),
        (0.0010, -0.0120),
        (0.0045, -0.0105),
        (0.0075, -0.0075),
    ]
    for idx, (dlat, dlng) in enumerate(spur_offsets, start=1):
        coords[f"NODE-{idx:02d}"] = {
            "lat": round(CENTER_LAT + dlat, 6),
            "lng": round(CENTER_LNG + dlng, 6),
            "role": "spur_leaf",
        }

    # Interconnected mesh nodes NODE-06..10 downstream
    mesh_offsets = [
        (0.0015, 0.0135),   # NODE-06 (far east; direct link to NODE-X is weak)
        (0.0060, 0.0065),   # NODE-07
        (-0.0045, 0.0045),  # NODE-08 (strong relay near NODE-X)
        (-0.0035, 0.0095),  # NODE-09 (strong relay between NODE-08 and NODE-06)
        (0.0055, 0.0115),   # NODE-10
    ]
    for idx, (dlat, dlng) in enumerate(mesh_offsets, start=6):
        coords[f"NODE-{idx:02d}"] = {
            "lat": round(CENTER_LAT + dlat, 6),
            "lng": round(CENTER_LNG + dlng, 6),
            "role": "mesh_relay",
        }
    return coords


def _build_links() -> list:
    """Define bidirectional radio links with engineered RSSI/SNR baselines
    so multi-hop routing decisions are clear and inspectable."""
    raw_specs = [
        # Spur wing: NODE-01..05 connect ONLY to NODE-X
        ("NODE-01", "NODE-X", -68.0, 9.5),
        ("NODE-02", "NODE-X", -72.0, 8.8),
        ("NODE-03", "NODE-X", -76.0, 7.9),
        ("NODE-04", "NODE-X", -70.0, 9.1),
        ("NODE-05", "NODE-X", -81.0, 6.8),

        # Bridge <-> Mesh wing
        # Direct NODE-X <-> NODE-06 is weak/obstructed (-95 dBm), forcing detour!
        ("NODE-X", "NODE-06", -95.0, 3.2),
        ("NODE-X", "NODE-07", -71.0, 8.5),
        ("NODE-X", "NODE-08", -61.0, 10.8),
        ("NODE-X", "NODE-10", -84.0, 6.0),

        # Interconnected mesh wing (NODE-06 .. NODE-10)
        ("NODE-08", "NODE-09", -60.0, 11.0),
        ("NODE-09", "NODE-06", -62.0, 10.5),
        ("NODE-07", "NODE-10", -65.0, 9.8),
        ("NODE-10", "NODE-06", -67.0, 9.2),
        ("NODE-07", "NODE-08", -74.0, 8.0),
        ("NODE-07", "NODE-09", -78.0, 7.2),
        ("NODE-08", "NODE-10", -75.0, 7.8),
        ("NODE-09", "NODE-10", -69.0, 8.9),
        ("NODE-06", "NODE-07", -86.0, 5.5),
        ("NODE-06", "NODE-08", -89.0, 4.8),
    ]

    links = []
    for a, b, rssi, snr in raw_specs:
        # Slight natural asymmetry between A->B and B->A
        rssi_ab = round(rssi, 1)
        snr_ab = round(snr, 1)
        rssi_ba = round(max(RSSI_MIN, min(RSSI_MAX, rssi + random.uniform(-1.5, 1.5))), 1)
        snr_ba = round(max(SNR_MIN, min(SNR_MAX, snr + random.uniform(-0.4, 0.4))), 1)
        links.append({
            "a": a,
            "b": b,
            "ab": {"rssi": rssi_ab, "snr": snr_ab, "cost": cost_from(rssi_ab, snr_ab)},
            "ba": {"rssi": rssi_ba, "snr": snr_ba, "cost": cost_from(rssi_ba, snr_ba)},
        })
    return links


def build_adjacency(links: list, banned_edges=None) -> dict:
    """Build directional adjacency map {src: [(dst, cost, rssi, snr), ...]}."""
    banned = {frozenset(e) for e in (banned_edges or [])}
    adj = {}
    for link in links:
        if frozenset((link["a"], link["b"])) in banned:
            continue
        adj.setdefault(link["a"], []).append(
            (link["b"], link["ab"]["cost"], link["ab"]["rssi"], link["ab"]["snr"])
        )
        adj.setdefault(link["b"], []).append(
            (link["a"], link["ba"]["cost"], link["ba"]["rssi"], link["ba"]["snr"])
        )
    return adj


def dijkstra(adj: dict, source: str) -> dict:
    """Compute shortest paths from source using link cost."""
    dist = {source: 0.0}
    prev = {}
    visited = set()
    pq = [(0.0, source)]

    while pq:
        d, u = heapq.heappop(pq)
        if u in visited:
            continue
        visited.add(u)
        for v, cost, _, _ in adj.get(u, []):
            nd = round(d + cost, 3)
            if v not in dist or nd < dist[v]:
                dist[v] = nd
                prev[v] = u
                heapq.heappush(pq, (nd, v))

    routes = {}
    for dest, total_cost in dist.items():
        if dest == source:
            continue
        path = [dest]
        cur = dest
        while cur in prev:
            cur = prev[cur]
            path.insert(0, cur)
        routes[dest] = {
            "next_hop": path[1],
            "hops": len(path) - 1,
            "cost": round(total_cost, 1),
            "path": path,
        }
    return routes


def compute_route_table(adj: dict, node_id: str) -> list:
    """Format one node's routing table strictly per docs/MQTT_MESSAGES.md."""
    routes = dijkstra(adj, node_id)
    table = []
    for dest in sorted(routes.keys()):
        info = routes[dest]
        first_hop = info["next_hop"]
        edge = next((e for e in adj.get(node_id, []) if e[0] == first_hop), None)
        table.append({
            "d": dest,
            "n": first_hop,
            "h": info["hops"],
            "c": info["cost"],
            "l": edge[1] if edge else None,
            "ri": edge[2] if edge else None,
            "sn": edge[3] if edge else None,
            "p": ">".join(info["path"]),
            "a": random.randint(150, 2400),
            "q": random.randint(12, 45),
        })
    return table


def build_decision_explanations(links: list, adj: dict, gateway_node: str) -> dict:
    """Summarize (1) every node's uplink path to the elected LoRa->MQTT Gateway
    and (2) multi-hop detours where Dijkstra beats a weak direct link."""
    direct_lookup = {}
    for l in links:
        direct_lookup[(l["a"], l["b"])] = l["ab"]
        direct_lookup[(l["b"], l["a"])] = l["ba"]

    all_nodes = sorted(adj.keys())
    gateway_uplinks = []
    detours = []

    for src in all_nodes:
        routes = dijkstra(adj, src)

        # 1. Uplink path from each sensor node -> elected Gateway
        if src != gateway_node and gateway_node in routes:
            gw_info = routes[gateway_node]
            direct_gw = direct_lookup.get((src, gateway_node))
            if gw_info["hops"] == 1:
                note = f"Direct 1-hop link to gateway {gateway_node} (cost {gw_info['cost']})."
            elif direct_gw:
                note = (
                    f"Direct link to {gateway_node} is weak (RSSI {direct_gw['rssi']} dBm, "
                    f"cost {direct_gw['cost']}); uplinks via {'>'.join(gw_info['path'])} "
                    f"({gw_info['hops']} hops, cost {gw_info['cost']})."
                )
            else:
                note = (
                    f"No direct RF link to {gateway_node}; uplinks via "
                    f"{'>'.join(gw_info['path'])} ({gw_info['hops']} hops, cost {gw_info['cost']})."
                )
            gateway_uplinks.append({
                "node": src,
                "gateway": gateway_node,
                "uplink_path": ">".join(gw_info["path"]),
                "next_hop": gw_info["next_hop"],
                "hops": gw_info["hops"],
                "total_cost": gw_info["cost"],
                "reason": note,
            })

        # 2. Any multi-hop route that beats an existing weak direct link
        for dst, info in sorted(routes.items()):
            if info["hops"] <= 1:
                continue
            direct = direct_lookup.get((src, dst))
            if direct:
                detours.append({
                    "source": src,
                    "destination": dst,
                    "chosen_path": ">".join(info["path"]),
                    "hops": info["hops"],
                    "total_cost": info["cost"],
                    "direct_link": direct,
                    "reason": (
                        f"Direct {src}->{dst} (RSSI {direct['rssi']} dBm, cost {direct['cost']}) "
                        f"beaten by {info['hops']}-hop {'>'.join(info['path'])} (cost {info['cost']})."
                    ),
                })

    return {"gateway_uplinks": gateway_uplinks, "detours": detours}


def generate_scenario() -> dict:
    """Create and save scenario.json with 1 randomly elected gateway node."""
    coords = _node_coordinates()
    links = _build_links()
    adj = build_adjacency(links)
    nodes = sorted(coords.keys())

    # Elect 1 random node as the LoRa->MQTT gateway and tag its role
    gateway_node = random.choice(nodes)
    coords[gateway_node]["is_gateway"] = True

    blacklist_timeline = [
        {"day_offset": 4, "v": 1, "sequence": 1, "edges": [["NODE-08", "NODE-09"]]},
        {"day_offset": 2, "v": 1, "sequence": 2, "edges": []},
    ]

    scenario = {
        "generated_at": datetime.datetime.utcnow().isoformat() + "Z",
        "cluster_name": "BATU-KITANG-BASIN",
        "gateway": gateway_node,
        "center": {"lat": CENTER_LAT, "lng": CENTER_LNG},
        "nodes": nodes,
        "coordinates": coords,
        "links": links,
        "routing_decisions": build_decision_explanations(links, adj, gateway_node),
        "blacklist_timeline": blacklist_timeline,
        "simulator_handoff": {},
    }

    os.makedirs(DATA_DIR, exist_ok=True)
    with open(SCENARIO_FILE, "w", encoding="utf-8") as f:
        json.dump(scenario, f, indent=2)
        
    build_preview_html(scenario)
    
    return scenario

def load_scenario() -> dict:
    if not os.path.exists(SCENARIO_FILE):
        return generate_scenario()
    with open(SCENARIO_FILE, "r", encoding="utf-8") as f:
        return json.load(f)