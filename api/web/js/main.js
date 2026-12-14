const SIDEBAR_WIDTH_KEY = "rg_sidebar_width";

function switchTab(name) {
    document.querySelectorAll(".tab").forEach(t =>
        t.classList.toggle("active", t.dataset.tab === name));
    document.querySelectorAll(".tab-panel").forEach(p =>
        p.classList.toggle("active", p.id === `tab-${name}`));
    if (name === "map" && typeof mapObj !== "undefined" && mapObj) {
        setTimeout(() => {
            mapObj.invalidateSize();
            mapRender(false);
        }, 50);
    }
    if (name === "network") graphRender();
    if (name === "flood") renderFloodList();
}

function setSideTab(name) {
    sideTab = name;
    document.querySelectorAll(".side-tab").forEach(s =>
        s.classList.toggle("active", s.dataset.side === name));
    setDrawerOpen(true);
    renderSideCard();
}

function syncIslandSelects() {
    const groups = islands();
    const optsHtml = `<option value="all">All Islands (${groups.length})</option>` +
        groups.map(g => `<option value="${g.id}">${g.label}</option>`).join("");

    document.querySelectorAll(".island-select").forEach(sel => {
        sel.innerHTML = optsHtml;
        sel.value = groups.some(g => g.id === selectedIslandId) ? selectedIslandId : "all";
    });
}

function initSidebarResizer() {
    const card = document.getElementById("side-card");
    const resizer = document.getElementById("side-resizer");
    if (!card || !resizer) return;

    const savedW = parseInt(localStorage.getItem(SIDEBAR_WIDTH_KEY) || "380", 10);
    if (isFinite(savedW) && savedW >= 300 && savedW <= 760) {
        card.style.width = savedW + "px";
    }

    resizer.addEventListener("mousedown", ev => {
        ev.preventDefault();
        const startX = ev.clientX;
        const startW = card.getBoundingClientRect().width;
        card.classList.add("resizing");
        document.body.style.userSelect = "none";
        document.body.style.cursor = "ew-resize";

        const onMove = e2 => {
            const maxW = Math.min(760, Math.max(340, window.innerWidth - 260));
            const nextW = Math.min(maxW, Math.max(300, Math.round(startW + (startX - e2.clientX))));
            card.style.width = nextW + "px";
        };

        const onUp = () => {
            window.removeEventListener("mousemove", onMove);
            window.removeEventListener("mouseup", onUp);
            card.classList.remove("resizing");
            document.body.style.userSelect = "";
            document.body.style.cursor = "";
            const finalW = Math.round(card.getBoundingClientRect().width);
            if (finalW >= 300) {
                localStorage.setItem(SIDEBAR_WIDTH_KEY, String(finalW));
            }
            if (typeof mapObj !== "undefined" && mapObj) {
                mapObj.invalidateSize();
            }
        };

        window.addEventListener("mousemove", onMove);
        window.addEventListener("mouseup", onUp);
    });
}

async function boot() {
    loadLocal();
    initSidebarResizer();

    document.documentElement.dataset.theme = localStorage.getItem("rg_theme") || "light";
    document.getElementById("theme-btn").onclick = () => {
        const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
        document.documentElement.dataset.theme = next;
        localStorage.setItem("rg_theme", next);
        graphRender();
    };

    document.querySelectorAll(".tab").forEach(t =>
        t.onclick = () => switchTab(t.dataset.tab));

    document.querySelectorAll(".side-tab").forEach(t =>
        t.onclick = () => setSideTab(t.dataset.side));

    document.querySelectorAll(".island-select").forEach(sel => {
        sel.onchange = () => {
            selectedIslandId = sel.value;
            syncIslandSelects();
            snapGraphToIsland(selectedIslandId);
            snapMapToIsland(selectedIslandId);
        };
    });

    document.getElementById("refresh-btn").onclick = async () => {
        if (typeof routeHistoryCache !== "undefined") routeHistoryCache = {};
        await loadAll().catch(() => { });
        syncIslandSelects();
        refreshStats();
        graphRender();
        mapRender(false);
        renderSideCard();
        renderFloodList();
    };

    graphInit();
    mapInit();
    initFloodControls();
    initStreamTab();

    await loadAll().catch(e => console.error("initial load failed", e));
    syncIslandSelects();
    refreshStats();
    graphRender();
    snapGraphToIsland("all");
    mapRender(true);
    renderSideCard();
    renderFloodList();
    connectStream();

    setInterval(refreshStats, 30000);

    document.getElementById("btn-toggle-drawer").onclick = () => {
        const isClosed = document.getElementById("side-card").classList.contains("collapsed");
        setDrawerOpen(isClosed);
    };
    document.getElementById("btn-close-drawer").onclick = () => setDrawerOpen(false);
}

async function refreshStats() {
    const s = await api("/stats").catch(() => null);
    if (!s) return;
    document.getElementById("stats-line").innerHTML =
        `${s.nodes_recent}/${s.node_count} active · ` +
        `avg ${s.avg_rssi ?? "?"} dBm · max SF ${s.max_sf ?? "?"} · ` +
        `${s.blacklist_active_edges} blocked · ` +
        `<span class="dot ${streamUp ? "live" : ""}"></span>`;
}

function setDrawerOpen(open) {
    const card = document.getElementById("side-card");
    const btn = document.getElementById("btn-toggle-drawer");
    if (!card || !btn) return;
    card.classList.toggle("collapsed", !open);
    btn.classList.toggle("active", open);
    if (typeof mapObj !== "undefined" && mapObj) {
        setTimeout(() => mapObj.invalidateSize(), 200);
    }
}

boot();