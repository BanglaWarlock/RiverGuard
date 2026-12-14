// ============================================================
// Shared runtime state across classic global scripts ('var' is intentional).
// ============================================================

var meshNodes = {};          // node_id -> mesh node doc
var routesByNode = {};       // node_id -> newest raw route report payload
var activeBlacklist = null;  // newest blacklist payload

// Local demo state (localStorage-backed)
// floodData[id] = { waterLevelMm, rainfallMmph, temperatureC, humidityPct }
var floodData = {};
var nodePositions = {};      // node_id -> { lat, lng }

// UI state
var selectedNode = null;
var sideTab = "network";
var streamUp = false;
var placementPending = null;
var selectedIslandId = "all";
var mapDragEnabled = true;
var mapGridMode = false;

// Active multi-hop route trace: { src, dest, path: [nodeIds], hops: [...], complete: bool }
var activeTrace = null;
var traceAnimStartTs = 0;    // Persistent clock so re-renders never reset packet animation

function defaultFloodEntry(index) {
    const offset = (index || 0) * 35;
    return {
        waterLevelMm: 280 + offset,
        rainfallMmph: 1.5,
        temperatureC: 29.2,
        humidityPct: 76,
    };
}

function getFloodEntry(id) {
    if (!floodData[id]) {
        const idx = Object.keys(meshNodes).sort().indexOf(id);
        floodData[id] = defaultFloodEntry(Math.max(0, idx));
    }
    return floodData[id];
}

function loadLocal() {
    try {
        const raw = JSON.parse(localStorage.getItem("rg_flood_v2") || "null");
        if (raw && typeof raw === "object") {
            floodData = raw;
        } else {
            const legacy = JSON.parse(localStorage.getItem("rg_flood") || "{}");
            floodData = {};
            Object.keys(legacy).forEach((id, i) => {
                const v = legacy[id]?.value;
                const entry = defaultFloodEntry(i);
                if (typeof v === "number") entry.waterLevelMm = Math.round(v * 3000);
                floodData[id] = entry;
            });
        }
    } catch {
        floodData = {};
    }

    try {
        nodePositions = JSON.parse(localStorage.getItem("rg_positions") || "{}");
    } catch {
        nodePositions = {};
    }
}

function saveFlood() {
    localStorage.setItem("rg_flood_v2", JSON.stringify(floodData));
}

function savePositions() {
    localStorage.setItem("rg_positions", JSON.stringify(nodePositions));
}

function parseTs(s) {
    if (s == null) return null;
    if (s instanceof Date) return s;
    const str = String(s);
    return new Date(/[zZ]|[+-]\d{2}:?\d{2}$/.test(str) ? str : str + "Z");
}

function isBlacklisted(a, b) {
    if (!activeBlacklist?.edges) return false;
    return activeBlacklist.edges.some(e =>
        (e[0] === a && e[1] === b) || (e[0] === b && e[1] === a));
}

function setActiveTrace(srcId, destId) {
    if (!srcId || !destId) {
        activeTrace = null;
        traceAnimStartTs = 0;
        return;
    }
    const isNewPair = !activeTrace || activeTrace.src !== srcId || activeTrace.dest !== destId;
    activeTrace = traceMultiHopPath(srcId, destId);
    if (isNewPair) {
        traceAnimStartTs = performance.now();
    }
}

// Resolve full hop-by-hop path from srcId to destId using every node's next-hop table.
function traceMultiHopPath(srcId, destId) {
    if (!srcId || !destId || srcId === destId) return null;
    const path = [srcId];
    const hops = [];
    const visited = new Set([srcId]);
    let cur = srcId;
    let complete = false;

    for (let step = 0; step < 16; step++) {
        const table = routesByNode[cur]?.r || [];
        const entry = table.find(r => r.d === destId);
        if (!entry || !entry.n) break;

        const nxt = entry.n;
        const directMeasure = directLinkReport(nxt, cur);
        hops.push({
            from: cur,
            to: nxt,
            reportedHops: entry.h ?? null,
            rssi: entry.ri ?? directMeasure?.ri ?? null,
            snr: entry.sn ?? directMeasure?.sn ?? null,
            blacklisted: isBlacklisted(cur, nxt),
        });
        path.push(nxt);

        if (nxt === destId) {
            complete = true;
            break;
        }
        if (visited.has(nxt)) break;
        visited.add(nxt);
        cur = nxt;
    }

    return { src: srcId, dest: destId, path, hops, complete };
}

function traceHasEdge(a, b) {
    if (!activeTrace || activeTrace.path.length < 2) return false;
    for (let i = 0; i < activeTrace.path.length - 1; i++) {
        const u = activeTrace.path[i];
        const v = activeTrace.path[i + 1];
        if ((u === a && v === b) || (u === b && v === a)) return true;
    }
    return false;
}

// Undirected connected-component island detection across all route reports.
function islands() {
    const ids = Object.keys(meshNodes).sort();
    const adj = {};
    ids.forEach(id => { adj[id] = new Set(); });

    ids.forEach(id => {
        (routesByNode[id]?.r || []).forEach(rt => {
            if (rt.n && adj[rt.n] && rt.n !== id) {
                adj[id].add(rt.n);
                adj[rt.n].add(id);
            }
            if (rt.d && adj[rt.d] && rt.d !== id) {
                adj[id].add(rt.d);
                adj[rt.d].add(id);
            }
        });
    });

    const visited = new Set();
    const groups = [];

    ids.forEach(start => {
        if (visited.has(start)) return;
        const queue = [start];
        const members = [];
        visited.add(start);

        while (queue.length) {
            const cur = queue.shift();
            members.push(cur);
            adj[cur].forEach(nxt => {
                if (!visited.has(nxt)) {
                    visited.add(nxt);
                    queue.push(nxt);
                }
            });
        }
        members.sort();
        groups.push({ members });
    });

    groups.sort((a, b) => (b.members.length - a.members.length) || a.members[0].localeCompare(b.members[0]));
    return groups.map((g, i) => ({
        id: `island-${i + 1}`,
        index: i + 1,
        label: `Island ${i + 1} (${g.members.length})`,
        members: g.members,
    }));
}

function nodeIsland(nodeId) {
    return islands().find(isl => isl.members.includes(nodeId)) || null;
}

function directLinkReport(listenerId, speakerId) {
    const rts = routesByNode[listenerId]?.r || [];
    const direct = rts.find(r => r.d === speakerId && r.n === speakerId);
    if (direct) return direct;
    return rts.find(r => r.n === speakerId) || null;
}

function buildBidirectionalLinks(nodeSubset) {
    const allowed = nodeSubset ? new Set(nodeSubset) : new Set(Object.keys(meshNodes));
    const pairKeys = new Set();

    allowed.forEach(id => {
        (routesByNode[id]?.r || []).forEach(rt => {
            if (rt.n && rt.n !== id && allowed.has(rt.n)) {
                pairKeys.add([id, rt.n].sort().join("~"));
            }
        });
    });

    // Include blacklisted edges even after nodes stop routing traffic across them
    if (Array.isArray(activeBlacklist?.edges)) {
        activeBlacklist.edges.forEach(edge => {
            if (Array.isArray(edge) && edge.length >= 2) {
                const [u, v] = edge;
                if (u && v && u !== v && allowed.has(u) && allowed.has(v)) {
                    pairKeys.add([u, v].sort().join("~"));
                }
            }
        });
    }

    return Array.from(pairKeys).sort().map(key => {
        const [a, b] = key.split("~");
        return {
            key,
            a,
            b,
            aListensB: directLinkReport(a, b),
            bListensA: directLinkReport(b, a),
            blacklisted: isBlacklisted(a, b),
        };
    });
}