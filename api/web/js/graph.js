// Network Topology Canvas:
// - Island boundary hulls
// - Half-colored directional links with constant 4px midpoint gap
// - Crash-proof multi-hop packet animation (clamped clock + initialized coordinates)

let svg, gWorld, gIslands, gEdges, gNodes, gPackets;
let view = { x: 0, y: 0, k: 1 };
let tipEl = null;
let highlightedGraphNode = null;
let hullFillEnabled = false;
let packetAnimFrame = null;

const POS_KEY = "rg_graph_positions";

function graphInit() {
    const host = document.getElementById("graph-canvas");
    svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    host.appendChild(svg);

    gWorld = svgEl("g", { class: "world" });
    gIslands = svgEl("g", { class: "islands" });
    gEdges = svgEl("g", { class: "edges" });
    gNodes = svgEl("g", { class: "nodes" });
    gPackets = svgEl("g", { class: "packets" });

    svg.appendChild(gWorld);
    gWorld.appendChild(gIslands);
    gWorld.appendChild(gEdges);
    gWorld.appendChild(gNodes);
    gWorld.appendChild(gPackets);

    tipEl = document.createElement("div");
    tipEl.className = "graph-tip";
    tipEl.style.display = "none";
    host.appendChild(tipEl);

    renderLegend();

    let panning = null;
    host.addEventListener("mousedown", ev => {
        if (ev.target === svg || ev.target === gWorld || ev.target.classList.contains("island-hull")) {
            ev.preventDefault();
            panning = { x: ev.clientX, y: ev.clientY, vx: view.x, vy: view.y };
            host.classList.add("dragging");
            if (highlightedGraphNode || activeTrace) {
                highlightedGraphNode = null;
                setActiveTrace(null, null);
                updateClearTraceBtn();
                graphRender();
                renderSideCard();
                if (typeof mapRender === "function") mapRender(false);
            }
        }
    });
    window.addEventListener("mousemove", ev => {
        if (panning) {
            view.x = panning.vx + (ev.clientX - panning.x);
            view.y = panning.vy + (ev.clientY - panning.y);
            applyView();
        }
    });
    window.addEventListener("mouseup", () => {
        panning = null;
        host.classList.remove("dragging");
    });

    host.addEventListener("wheel", ev => {
        ev.preventDefault();
        const rect = host.getBoundingClientRect();
        const mx = ev.clientX - rect.left;
        const my = ev.clientY - rect.top;
        const factor = ev.deltaY < 0 ? 1.15 : 1 / 1.15;
        const nextK = Math.min(4, Math.max(0.2, view.k * factor));
        view.x = mx - (mx - view.x) * (nextK / view.k);
        view.y = my - (my - view.y) * (nextK / view.k);
        view.k = nextK;
        applyView();
    }, { passive: false });

    document.getElementById("btn-group-islands").onclick = () => {
        autoClusterByIslands();
        graphRender();
        snapGraphToIsland(selectedIslandId);
    };
    document.getElementById("btn-toggle-hull-fill").onclick = function () {
        hullFillEnabled = !hullFillEnabled;
        this.textContent = hullFillEnabled ? "Hull Fill: ON" : "Hull Fill: OFF";
        this.classList.toggle("active", hullFillEnabled);
        gIslands.querySelectorAll(".island-hull").forEach(r =>
            r.classList.toggle("filled", hullFillEnabled));
    };
    document.getElementById("btn-reset-graph").onclick = () => {
        localStorage.removeItem(POS_KEY);
        highlightedGraphNode = null;
        setActiveTrace(null, null);
        updateClearTraceBtn();
        graphRender();
        snapGraphToIsland("all");
    };
    document.getElementById("btn-fit-graph").onclick = () => {
        selectedIslandId = "all";
        syncIslandSelects();
        snapGraphToIsland("all");
    };
    document.getElementById("btn-clear-trace").onclick = () => {
        setActiveTrace(null, null);
        updateClearTraceBtn();
        graphRender();
        renderSideCard();
        if (typeof mapRender === "function") mapRender(false);
    };
}

function updateClearTraceBtn() {
    const btn = document.getElementById("btn-clear-trace");
    if (!btn) return;
    if (activeTrace && activeTrace.path.length >= 2) {
        btn.textContent = `Clear Trace (${activeTrace.src} → ${activeTrace.dest})`;
        btn.classList.remove("hidden");
    } else {
        btn.classList.add("hidden");
    }
}

function svgEl(tag, attrs = {}) {
    const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
    Object.entries(attrs).forEach(([k, v]) => {
        if (v != null) el.setAttribute(k, v);
    });
    return el;
}

function nodeStatus(id) {
    const n = meshNodes[id];
    const ts = parseTs(n?.last_seen);
    if (!ts) return "unknown";
    const ageMin = (Date.now() - ts.getTime()) / 60000;
    if (ageMin > 15) return "stale";
    if ((n.sf ?? 0) >= 11) return "struggling";
    return "healthy";
}

function statusStroke(status) {
    return {
        healthy: "var(--primary)",
        struggling: "var(--level1)",
        stale: "var(--muted)",
        unknown: "var(--link-none)",
    }[status] || "var(--primary)";
}

function renderLegend() {
    const host = document.getElementById("graph-canvas");
    const legend = document.createElement("div");
    legend.id = "graph-legend";
    legend.innerHTML =
        `<div class="lg-title">Nodes (Ring = Radio · Dot = Flood)</div>` +
        `<div><span class="lg-swatch" style="background:var(--primary)"></span>healthy</div>` +
        `<div><span class="lg-swatch" style="background:var(--level1)"></span>high SF (weak)</div>` +
        `<div><span class="lg-swatch" style="background:var(--muted)"></span>quiet >15 min</div>` +
        `<div class="lg-title">Half-Split Links (Signal at Each End)</div>` +
        `<div><span class="lg-line" style="background:var(--link-good)"></span>strong (> ${LINK_GOOD} dBm)</div>` +
        `<div><span class="lg-line" style="background:var(--link-mid)"></span>fair (${LINK_MID}..${LINK_GOOD} dBm)</div>` +
        `<div><span class="lg-line" style="background:var(--link-bad)"></span>weak (< ${LINK_MID} dBm)</div>` +
        `<div><span class="lg-line" style="background:var(--link-none)"></span>one-way / unheard</div>` +
        `<div><span class="lg-line lg-dashed"></span>blacklisted (✕)</div>`;
    host.appendChild(legend);
}

function loadGraphPositions() {
    try { return JSON.parse(localStorage.getItem(POS_KEY) || "{}"); }
    catch { return {}; }
}

function saveGraphPositions(p) {
    localStorage.setItem(POS_KEY, JSON.stringify(p));
}

function computeIslandClusterPositions() {
    const groups = islands();
    const out = {};
    const cols = Math.max(1, Math.ceil(Math.sqrt(groups.length)));
    const spacingX = 430;
    const spacingY = 360;

    groups.forEach((isl, gIdx) => {
        const col = gIdx % cols;
        const row = Math.floor(gIdx / cols);
        const cx = 280 + col * spacingX;
        const cy = 240 + row * spacingY;
        const count = isl.members.length;
        const radius = count <= 1 ? 0 : 85 + count * 14;

        isl.members.forEach((id, mIdx) => {
            const angle = (mIdx / Math.max(count, 1)) * Math.PI * 2 - Math.PI / 2;
            out[id] = {
                x: Math.round(cx + radius * Math.cos(angle)),
                y: Math.round(cy + radius * Math.sin(angle)),
            };
        });
    });
    return out;
}

function autoClusterByIslands() {
    const clustered = computeIslandClusterPositions();
    saveGraphPositions(clustered);
    return clustered;
}

function getResolvedGraphPositions() {
    const saved = loadGraphPositions();
    const defaults = computeIslandClusterPositions();
    const resolved = {};
    Object.keys(meshNodes).forEach(id => {
        resolved[id] = saved[id] ? { ...saved[id] } : (defaults[id] || { x: 280, y: 240 });
    });
    return resolved;
}

function graphUpdateFloodVisuals() {
    if (!gNodes) return;
    gNodes.querySelectorAll("g.node").forEach(g => {
        const id = g.dataset.id;
        const dot = g.querySelector(".node-flood-dot");
        if (!id || !dot) return;
        const f = getFloodEntry(id);
        dot.setAttribute("fill", floodClassMm(f.waterLevelMm).color);
    });
}

function stopGraphPacketAnimation() {
    if (packetAnimFrame) {
        cancelAnimationFrame(packetAnimFrame);
        packetAnimFrame = null;
    }
    if (gPackets) gPackets.innerHTML = "";
}

function startGraphPacketAnimation() {
    stopGraphPacketAnimation();
    if (!gPackets || !activeTrace || activeTrace.path.length < 2) return;

    const initPos = getResolvedGraphPositions();
    const initPts = activeTrace.path.map(id => initPos[id]).filter(Boolean);
    if (initPts.length < 2) return;

    if (!traceAnimStartTs) traceAnimStartTs = performance.now();

    // Initialize directly on the source node so it never renders at (0, 0)
    const dot = svgEl("circle", {
        cx: initPts[0].x.toFixed(1),
        cy: initPts[0].y.toFixed(1),
        r: 6,
        class: "packet-dot",
    });
    gPackets.appendChild(dot);

    const msPerHop = 750;

    const tick = (now) => {
        if (!activeTrace || activeTrace.path.length < 2) {
            stopGraphPacketAnimation();
            return;
        }
        const posMap = getResolvedGraphPositions();
        const pts = activeTrace.path.map(id => posMap[id]).filter(Boolean);
        if (pts.length < 2) {
            stopGraphPacketAnimation();
            return;
        }

        const segCount = pts.length - 1;
        const totalCycle = segCount * msPerHop;
        // Clamp elapsed >= 0 because rAF frame timestamp can precede click performance.now()
        const elapsed = Math.max(0, now - traceAnimStartTs) % totalCycle;
        const segIdx = Math.min(segCount - 1, Math.floor(elapsed / msPerHop));
        const t = (elapsed - segIdx * msPerHop) / msPerHop;
        const p0 = pts[segIdx];
        const p1 = pts[segIdx + 1];

        if (p0 && p1) {
            dot.setAttribute("cx", (p0.x + (p1.x - p0.x) * t).toFixed(1));
            dot.setAttribute("cy", (p0.y + (p1.y - p0.y) * t).toFixed(1));
        }
        packetAnimFrame = requestAnimationFrame(tick);
    };
    packetAnimFrame = requestAnimationFrame(tick);
}

function graphRender() {
    if (!svg) return;
    const ids = Object.keys(meshNodes).sort();
    const posMap = getResolvedGraphPositions();

    gIslands.innerHTML = "";
    gEdges.innerHTML = "";
    gNodes.innerHTML = "";
    updateClearTraceBtn();

    // 1. Island Hulls
    islands().forEach(isl => {
        const pts = isl.members.map(id => posMap[id]).filter(Boolean);
        if (!pts.length) return;
        const pad = 54;
        const minX = Math.min(...pts.map(p => p.x)) - pad;
        const maxX = Math.max(...pts.map(p => p.x)) + pad;
        const minY = Math.min(...pts.map(p => p.y)) - pad;
        const maxY = Math.max(...pts.map(p => p.y)) + pad;

        const rect = svgEl("rect", {
            x: minX,
            y: minY,
            width: Math.max(108, maxX - minX),
            height: Math.max(108, maxY - minY),
            rx: 26,
            class: "island-hull" + (hullFillEnabled ? " filled" : ""),
        });
        const label = svgEl("text", {
            x: minX + 14,
            y: minY + 18,
            class: "island-label",
        });
        label.textContent = isl.label.toUpperCase();
        gIslands.appendChild(rect);
        gIslands.appendChild(label);
    });

    // 2. Half-Colored Bidirectional Links
    const hasTrace = activeTrace && activeTrace.path.length >= 2;
    const links = buildBidirectionalLinks(ids);

    links.forEach(link => {
        const a = posMap[link.a];
        const b = posMap[link.b];
        if (!a || !b) return;

        const dx = b.x - a.x;
        const dy = b.y - a.y;
        const len = Math.hypot(dx, dy) || 1;
        const gap = Math.min(4, len * 0.08);
        const ux = dx / len;
        const uy = dy / len;
        const mx = (a.x + b.x) / 2;
        const my = (a.y + b.y) / 2;

        const onTracedPath = hasTrace && traceHasEdge(link.a, link.b);
        const isHighlighted = hasTrace
            ? onTracedPath
            : (!highlightedGraphNode || highlightedGraphNode === link.a || highlightedGraphNode === link.b);

        const dimCls = isHighlighted ? "" : " edge-dim";
        const traceCls = onTracedPath ? " edge-trace" : "";

        const halfA = svgEl("line", {
            x1: a.x, y1: a.y,
            x2: mx - ux * gap, y2: my - uy * gap,
            stroke: linkColor(link.aListensB?.ri),
            class: `edge-half${dimCls}${traceCls}${!hasTrace && highlightedGraphNode === link.a && link.aListensB ? " edge-active" : ""}`,
            "data-a": link.a,
            "data-b": link.b,
            "data-half": "a",
        });

        const halfB = svgEl("line", {
            x1: b.x, y1: b.y,
            x2: mx + ux * gap, y2: my + uy * gap,
            stroke: linkColor(link.bListensA?.ri),
            class: `edge-half${dimCls}${traceCls}${!hasTrace && highlightedGraphNode === link.b && link.bListensA ? " edge-active" : ""}`,
            "data-a": link.a,
            "data-b": link.b,
            "data-half": "b",
        });

        halfA.addEventListener("mousemove", ev => showLinkTip(ev, link, "a"));
        halfA.addEventListener("mouseleave", hideTip);
        halfB.addEventListener("mousemove", ev => showLinkTip(ev, link, "b"));
        halfB.addEventListener("mouseleave", hideTip);

        gEdges.appendChild(halfA);
        gEdges.appendChild(halfB);

        if (link.blacklisted) {
            gEdges.appendChild(svgEl("line", {
                x1: a.x, y1: a.y, x2: b.x, y2: b.y,
                class: "edge-bl",
                "data-a": link.a,
                "data-b": link.b,
            }));
            const badgeG = svgEl("g", {
                class: "bl-badge",
                "data-a": link.a,
                "data-b": link.b,
                transform: `translate(${mx.toFixed(1)}, ${my.toFixed(1)})`,
            });
            badgeG.appendChild(svgEl("circle", { r: 8, class: "bl-badge-bg" }));
            const xTxt = svgEl("text", { x: 0, y: 3, "text-anchor": "middle", class: "bl-badge-txt" });
            xTxt.textContent = "✕";
            badgeG.appendChild(xTxt);
            gEdges.appendChild(badgeG);
        }
    });

    // 3. Nodes
    ids.forEach(id => {
        const pos = posMap[id];
        if (!pos) return;
        const status = nodeStatus(id);
        const flood = getFloodEntry(id);
        const fCls = floodClassMm(flood.waterLevelMm);

        const isTraceDest = hasTrace && activeTrace.dest === id;
        const isTraceHop = hasTrace && !isTraceDest && activeTrace.src !== id && activeTrace.path.includes(id);

        const g = svgEl("g", {
            class: "node" +
                (selectedNode === id ? " selected" : "") +
                (isTraceDest ? " trace-dest" : "") +
                (isTraceHop ? " trace-hop" : ""),
            "data-id": id,
        });

        const outer = svgEl("circle", {
            cx: pos.x, cy: pos.y, r: 23,
            fill: "var(--panel)",
            stroke: statusStroke(status),
            class: "node-core",
            "fill-opacity": status === "stale" ? "0.45" : "1",
        });

        const floodDot = svgEl("circle", {
            cx: pos.x + 16, cy: pos.y - 16, r: 6,
            fill: fCls.color,
            stroke: "var(--panel)",
            "stroke-width": 2,
            class: "node-flood-dot",
        });

        const label = svgEl("text", {
            x: pos.x, y: pos.y + 4,
            "text-anchor": "middle",
        });
        label.textContent = id.slice(-4);

        g.appendChild(outer);
        g.appendChild(floodDot);
        g.appendChild(label);

        g.addEventListener("mousemove", ev => showNodeTip(ev, id));
        g.addEventListener("mouseleave", hideTip);

        let drag = null;
        g.addEventListener("mousedown", ev => {
            ev.preventDefault();
            ev.stopPropagation();
            drag = { dx: ev.clientX, dy: ev.clientY, ox: pos.x, oy: pos.y, moved: false };

            const move = e2 => {
                if (Math.abs(e2.clientX - drag.dx) > 3 || Math.abs(e2.clientY - drag.dy) > 3) {
                    drag.moved = true;
                }
                if (!drag.moved) return;
                pos.x = drag.ox + (e2.clientX - drag.dx) / view.k;
                pos.y = drag.oy + (e2.clientY - drag.dy) / view.k;
                posMap[id] = pos;
                outer.setAttribute("cx", pos.x);
                outer.setAttribute("cy", pos.y);
                floodDot.setAttribute("cx", pos.x + 16);
                floodDot.setAttribute("cy", pos.y - 16);
                label.setAttribute("x", pos.x);
                label.setAttribute("y", pos.y + 4);
                updateEdgesDuringDrag(posMap);
            };

            const up = () => {
                window.removeEventListener("mousemove", move);
                window.removeEventListener("mouseup", up);
                if (drag.moved) {
                    saveGraphPositions(posMap);
                    graphRender();
                } else {
                    selectedNode = id;
                    highlightedGraphNode = id;
                    setActiveTrace(null, null);
                    graphRender();
                    renderSideCard();
                    if (typeof mapRender === "function") mapRender(false);
                }
            };

            window.addEventListener("mousemove", move);
            window.addEventListener("mouseup", up);
        });

        gNodes.appendChild(g);
    });

    startGraphPacketAnimation();
}

function updateEdgesDuringDrag(posMap) {
    gEdges.querySelectorAll("line.edge-half").forEach(line => {
        const a = posMap[line.dataset.a];
        const b = posMap[line.dataset.b];
        if (!a || !b) return;
        const dx = b.x - a.x;
        const dy = b.y - a.y;
        const len = Math.hypot(dx, dy) || 1;
        const gap = Math.min(4, len * 0.08);
        const ux = dx / len;
        const uy = dy / len;
        const mx = (a.x + b.x) / 2;
        const my = (a.y + b.y) / 2;

        if (line.dataset.half === "a") {
            line.setAttribute("x1", a.x); line.setAttribute("y1", a.y);
            line.setAttribute("x2", mx - ux * gap); line.setAttribute("y2", my - uy * gap);
        } else {
            line.setAttribute("x1", b.x); line.setAttribute("y1", b.y);
            line.setAttribute("x2", mx + ux * gap); line.setAttribute("y2", my + uy * gap);
        }
    });
    gEdges.querySelectorAll("line.edge-bl").forEach(line => {
        const a = posMap[line.dataset.a];
        const b = posMap[line.dataset.b];
        if (!a || !b) return;
        line.setAttribute("x1", a.x); line.setAttribute("y1", a.y);
        line.setAttribute("x2", b.x); line.setAttribute("y2", b.y);
    });
    gEdges.querySelectorAll("g.bl-badge").forEach(badge => {
        const a = posMap[badge.dataset.a];
        const b = posMap[badge.dataset.b];
        if (!a || !b) return;
        badge.setAttribute("transform", `translate(${((a.x + b.x) / 2).toFixed(1)}, ${((a.y + b.y) / 2).toFixed(1)})`);
    });
}

function snapGraphToIsland(islandId) {
    const host = document.getElementById("graph-canvas");
    if (!host) return;
    const posMap = getResolvedGraphPositions();
    const targetIsl = islands().find(i => i.id === islandId);
    const targetIds = targetIsl ? targetIsl.members : Object.keys(meshNodes);
    const pts = targetIds.map(id => posMap[id]).filter(Boolean);
    if (!pts.length) return;

    const pad = 110;
    const minX = Math.min(...pts.map(p => p.x)) - pad;
    const maxX = Math.max(...pts.map(p => p.x)) + pad;
    const minY = Math.min(...pts.map(p => p.y)) - pad;
    const maxY = Math.max(...pts.map(p => p.y)) + pad;

    const w = host.clientWidth || 800;
    const h = host.clientHeight || 600;
    const scaleX = w / Math.max(120, maxX - minX);
    const scaleY = h / Math.max(120, maxY - minY);
    view.k = Math.min(1.6, Math.max(0.3, Math.min(scaleX, scaleY)));

    const cx = (minX + maxX) / 2;
    const cy = (minY + maxY) / 2;
    view.x = w / 2 - cx * view.k;
    view.y = h / 2 - cy * view.k;
    applyView();
}

function showNodeTip(ev, id) {
    const n = meshNodes[id];
    const ts = parseTs(n?.last_seen);
    const isl = nodeIsland(id);
    const flood = getFloodEntry(id);
    const fCls = floodClassMm(flood.waterLevelMm);
    tipEl.innerHTML =
        `<b>${id}</b> · <span style="color:var(--primary)">${isl ? isl.label : "Unassigned"}</span><br>` +
        `Last seen: ${ts ? ts.toLocaleTimeString() : "?"} · SF ${n?.sf ?? "?"}<br>` +
        `First-hop RSSI: ${n?.first_hop_rssi ?? "—"} dBm · SNR ${n?.first_hop_snr ?? "—"} dB<br>` +
        `Water: <b>${flood.waterLevelMm} mm</b> (${fCls.label}) · Rain ${flood.rainfallMmph} mm/h`;
    showTip(ev);
}

function showLinkTip(ev, link, hoveredSide) {
    const fmt = (rt) => rt
        ? `${rt.ri ?? "—"} dBm · SNR ${rt.sn ?? "—"} dB`
        : `<span style="color:var(--muted)">no direct report</span>`;
    tipEl.innerHTML =
        `<div style="${hoveredSide === "a" ? "font-weight:700" : ""}">` +
        `${link.b} → ${link.a} (at ${link.a}): ${fmt(link.aListensB)}</div>` +
        `<div style="${hoveredSide === "b" ? "font-weight:700" : ""}">` +
        `${link.a} → ${link.b} (at ${link.b}): ${fmt(link.bListensA)}</div>` +
        (link.blacklisted ? `<div style="color:var(--level3);font-weight:700;margin-top:2px">✕ BLACKLISTED BY LINK POLICY</div>` : "");
    showTip(ev);
}

function showTip(ev) {
    const host = document.getElementById("graph-canvas").getBoundingClientRect();
    tipEl.style.display = "block";
    tipEl.style.left = Math.min(host.width - 280, ev.clientX - host.left + 14) + "px";
    tipEl.style.top = Math.min(host.height - 95, ev.clientY - host.top + 10) + "px";
}

function hideTip() {
    if (tipEl) tipEl.style.display = "none";
}

function applyView() {
    gWorld.setAttribute("transform", `translate(${view.x},${view.y}) scale(${view.k})`);
}