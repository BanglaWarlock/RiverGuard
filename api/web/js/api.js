async function api(path) {
    const res = await fetch(API_BASE + path);
    if (!res.ok) throw new Error(`${path} -> ${res.status}`);
    return res.json();
}

async function loadAll() {
    const [nodes, routes, currentBl] = await Promise.all([
        api("/mesh/nodes").catch(() => []),
        api("/mesh/routes?limit=300").catch(() => []),
        api("/mesh/blacklists/current").catch(() => null),
    ]);

    meshNodes = {};
    nodes.forEach(n => { meshNodes[n.node_id] = n; });

    // Newest route report per node (API returns newest-first)
    routesByNode = {};
    routes.forEach(r => {
        if (!routesByNode[r.node_id]) {
            routesByNode[r.node_id] = r.payload;
        }
    });

    activeBlacklist = currentBl;
    const ids = Object.keys(meshNodes).sort();
    ids.forEach(id => getFloodEntry(id));

    // Auto-place unpositioned nodes immediately so the map is populated on load
    if (ids.length && typeof autoPlaceMissingNodes === "function") {
        autoPlaceMissingNodes();
    }
    if (!selectedNode && ids.length) {
        selectedNode = ids[0];
    }
}