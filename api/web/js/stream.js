// Live Server-Sent Events (/stream) listener:
// Unwraps FastAPI SSE envelope and preserves inspector scroll position on updates.

var streamEventCount = 0;

function connectStream() {
    const es = new EventSource("/stream");

    es.onopen = () => {
        streamUp = true;
        refreshStats();
        if (typeof updateStreamStatus === "function") updateStreamStatus();
    };

    es.onerror = () => {
        streamUp = false;
        refreshStats();
        if (typeof updateStreamStatus === "function") updateStreamStatus();
    };

    const onIncoming = (fallbackEvent, rawEvent) => {
        if (!rawEvent?.data) return;
        let envelope;
        try {
            envelope = JSON.parse(rawEvent.data);
        } catch {
            return;
        }
        if (!envelope || typeof envelope !== "object") return;

        const inner = (envelope.data && typeof envelope.data === "object") ? envelope.data : envelope;
        const resolvedEvent = inner.event || inner.type || (envelope.event !== "message" ? envelope.event : fallbackEvent);
        const resolvedNodeId = envelope.node_id || inner.node_id || inner.node || inner.payload?.node || inner.payload?.node_id;

        const normalized = {
            ...envelope,
            event: resolvedEvent,
            node_id: resolvedNodeId,
            payload: inner.payload || inner,
        };

        streamEventCount += 1;
        if (typeof updateStreamStatus === "function") updateStreamStatus();
        handleMeshEvent(normalized);
    };

    es.onmessage = e => onIncoming("message", e);
    ["telemetry", "route", "routes", "blacklist"].forEach(evtName => {
        es.addEventListener(evtName, e => onIncoming(evtName, e));
    });
}

async function renderSideCardPreservingScroll() {
    const scroller = document.getElementById("side-content");
    const prevScroll = scroller ? scroller.scrollTop : 0;
    const wasAtBottom = scroller
        ? (scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight) < 24
        : false;

    renderSideCard();

    // Wait two frames so synchronous + cached chart DOM heights settle before restoring scroll
    await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
    const nextScroller = document.getElementById("side-content");
    if (nextScroller) {
        nextScroller.scrollTop = wasAtBottom ? nextScroller.scrollHeight : prevScroll;
    }
}

function handleMeshEvent(msg) {
    appendStreamLine(msg);

    const ev = msg.event;
    const id = msg.node_id;

    if (ev === "telemetry" && id) {
        api("/mesh/nodes").then(nodes => {
            nodes.forEach(n => { meshNodes[n.node_id] = n; });
            syncIslandSelects();
            graphRender();
            mapRender(false);
            if (selectedNode === id && sideTab === "network") {
                updateSideNetworkInPlace(false);
            }
            renderFloodList();
        }).catch(() => { });
    } else if ((ev === "route" || ev === "routes") && id) {
        if (typeof routeHistoryCache !== "undefined") delete routeHistoryCache[id];
        const url = "/mesh/routes?node_id=" + encodeURIComponent(id) + "&limit=1";
        api(url).then(rs => {
            if (rs[0]) {
                routesByNode[id] = rs[0].payload;
                if (activeTrace) {
                    setActiveTrace(activeTrace.src, activeTrace.dest);
                }
                syncIslandSelects();
                graphRender();
                mapRender(false);
                if (selectedNode === id && sideTab === "network") {
                    updateSideNetworkInPlace(true);
                }
                renderFloodList();
            }
        }).catch(() => { });
    } else if (ev === "blacklist") {
        api("/mesh/blacklists/current").then(bl => {
            activeBlacklist = bl;
            if (activeTrace) {
                setActiveTrace(activeTrace.src, activeTrace.dest);
            }
            graphRender();
            mapRender(false);
            renderBlacklistPanel(true);
            refreshStats();
        }).catch(() => { });
    }
}