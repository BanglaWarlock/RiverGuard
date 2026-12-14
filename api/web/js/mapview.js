// Live Geographic & Campus Virtual GPS Map:
// - Pixel-calibrated bidirectional half-links (constant 4px gap across drag & zoom)
// - High-zIndex divIcon packet marker with clamped rAF clock (never buried or broken)

var mapObj, mapTileLayer, mapNodeLayer, mapEdgeLayer, mapHaloLayer;
var mapHalfLines = [];   // [{ a, b, polyA, polyB, blLine, blMarker, link }]
var mapMarkers = {};     // id -> marker
var mapHalos = {};       // id -> circle
var mapPacketMarker = null;
var mapPacketAnimFrame = null;

function mapInit() {
    mapObj = L.map("map").setView(MAP_CENTER, MAP_ZOOM);
    mapTileLayer = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 19,
        attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
    }).addTo(mapObj);

    mapHaloLayer = L.layerGroup().addTo(mapObj);
    mapEdgeLayer = L.layerGroup().addTo(mapObj);
    mapNodeLayer = L.layerGroup().addTo(mapObj);

    mapObj.on("zoomend", updateMapLinksDuringDrag);

    mapObj.on("click", function (e) {
        if (!placementPending) return;
        const placedId = placementPending;
        nodePositions[placedId] = {
            lat: Number(e.latlng.lat.toFixed(6)),
            lng: Number(e.latlng.lng.toFixed(6)),
        };
        savePositions();
        placementPending = null;
        updatePlacementBanner();
        mapRender();
        renderSideCard();
        renderFloodList();
    });

    document.getElementById("btn-cancel-place").onclick = () => {
        placementPending = null;
        updatePlacementBanner();
    };

    document.getElementById("btn-auto-place").onclick = () => {
        autoPlaceMissingNodes();
        mapRender();
        renderSideCard();
        renderFloodList();
    };

    document.getElementById("btn-toggle-drag").onclick = function () {
        mapDragEnabled = !mapDragEnabled;
        this.textContent = mapDragEnabled ? "Drag: ON" : "Drag: LOCKED";
        this.classList.toggle("active", mapDragEnabled);
        mapRender();
    };

    document.getElementById("btn-toggle-grid").onclick = function () {
        mapGridMode = !mapGridMode;
        this.classList.toggle("active", mapGridMode);
        const mapEl = document.getElementById("map");
        mapEl.classList.toggle("grid-mode", mapGridMode);
        if (mapGridMode) {
            mapObj.removeLayer(mapTileLayer);
        } else {
            mapTileLayer.addTo(mapObj);
        }
    };

    document.getElementById("btn-export-layout").onclick = exportGpsLayout;
    document.getElementById("btn-import-layout").onclick = () =>
        document.getElementById("import-layout-file").click();
    document.getElementById("import-layout-file").onchange = importGpsLayout;
}

function updatePlacementBanner() {
    const banner = document.getElementById("map-placement-banner");
    const label = document.getElementById("placement-node-label");
    if (placementPending) {
        label.textContent = placementPending;
        banner.classList.remove("hidden");
    } else {
        banner.classList.add("hidden");
    }
}

function autoPlaceMissingNodes() {
    const center = mapObj ? mapObj.getCenter() : L.latLng(MAP_CENTER[0], MAP_CENTER[1]);
    const groups = islands();
    let islandOffsetLng = 0;

    groups.forEach(isl => {
        const missing = isl.members.filter(id => !nodePositions[id]);
        if (!missing.length) return;
        const radius = 0.0018 + missing.length * 0.0003;
        missing.forEach((id, idx) => {
            const angle = (idx / Math.max(missing.length, 1)) * Math.PI * 2;
            nodePositions[id] = {
                lat: Number((center.lat + radius * Math.sin(angle)).toFixed(6)),
                lng: Number((center.lng + islandOffsetLng + radius * Math.cos(angle)).toFixed(6)),
            };
        });
        islandOffsetLng += 0.0055;
    });
    savePositions();
}

function computeMapHalfLatLngs(pa, pb) {
    const p1 = mapObj.latLngToLayerPoint([pa.lat, pa.lng]);
    const p2 = mapObj.latLngToLayerPoint([pb.lat, pb.lng]);
    const dx = p2.x - p1.x;
    const dy = p2.y - p1.y;
    const len = Math.hypot(dx, dy) || 1;
    const gap = Math.min(4, len * 0.12);
    const ux = dx / len;
    const uy = dy / len;
    const mx = (p1.x + p2.x) / 2;
    const my = (p1.y + p2.y) / 2;
    return {
        midA: mapObj.layerPointToLatLng(L.point(mx - ux * gap, my - uy * gap)),
        midB: mapObj.layerPointToLatLng(L.point(mx + ux * gap, my + uy * gap)),
        midCenter: mapObj.layerPointToLatLng(L.point(mx, my)),
    };
}

function mapUpdateFloodVisuals() {
    if (!mapObj) return;
    Object.keys(mapMarkers).forEach(id => {
        const flood = getFloodEntry(id);
        const fCls = floodClassMm(flood.waterLevelMm);
        const halo = mapHalos[id];
        if (halo) {
            halo.setRadius(35 + Math.min(220, flood.waterLevelMm * 0.08));
            halo.setStyle({
                color: fCls.color,
                fillColor: fCls.color,
                fillOpacity: flood.waterLevelMm >= 750 ? 0.22 : 0.08,
            });
        }
        const marker = mapMarkers[id];
        const el = marker?.getElement()?.querySelector(".map-node-pin");
        if (el) {
            el.style.background = fCls.color;
        }
        if (marker) {
            marker.setTooltipContent(
                `<b>${id}</b> · ${fCls.label} (${flood.waterLevelMm} mm)<br>Rain ${flood.rainfallMmph} mm/h · ${flood.temperatureC}°C`
            );
        }
    });
}

function stopMapPacketAnimation() {
    if (mapPacketAnimFrame) {
        cancelAnimationFrame(mapPacketAnimFrame);
        mapPacketAnimFrame = null;
    }
    if (mapPacketMarker && mapObj) {
        mapObj.removeLayer(mapPacketMarker);
        mapPacketMarker = null;
    }
}

function startMapPacketAnimation() {
    stopMapPacketAnimation();
    if (!mapObj || !activeTrace || activeTrace.path.length < 2) return;

    const pts = activeTrace.path.map(id => nodePositions[id]).filter(Boolean);
    if (pts.length < 2) return;
    if (!traceAnimStartTs) traceAnimStartTs = performance.now();

    const packetIcon = L.divIcon({
        className: "",
        iconSize: [14, 14],
        iconAnchor: [7, 7],
        html: `<div class="map-packet-pin"></div>`,
    });

    mapPacketMarker = L.marker([pts[0].lat, pts[0].lng], {
        icon: packetIcon,
        interactive: false,
        zIndexOffset: 2500,
    }).addTo(mapObj);

    const msPerHop = 750;

    const tick = (now) => {
        if (!mapPacketMarker || !activeTrace || activeTrace.path.length < 2) {
            stopMapPacketAnimation();
            return;
        }
        const livePts = activeTrace.path.map(id => nodePositions[id]).filter(Boolean);
        if (livePts.length < 2) {
            stopMapPacketAnimation();
            return;
        }
        const segCount = livePts.length - 1;
        const totalCycle = segCount * msPerHop;
        const elapsed = Math.max(0, now - traceAnimStartTs) % totalCycle;
        const segIdx = Math.min(segCount - 1, Math.floor(elapsed / msPerHop));
        const t = (elapsed - segIdx * msPerHop) / msPerHop;
        const p0 = livePts[segIdx];
        const p1 = livePts[segIdx + 1];

        if (p0 && p1) {
            mapPacketMarker.setLatLng([
                p0.lat + (p1.lat - p0.lat) * t,
                p0.lng + (p1.lng - p0.lng) * t,
            ]);
        }
        mapPacketAnimFrame = requestAnimationFrame(tick);
    };
    mapPacketAnimFrame = requestAnimationFrame(tick);
}

function mapRender(fitView = false) {
    if (!mapObj) return;
    mapHaloLayer.clearLayers();
    mapEdgeLayer.clearLayers();
    mapNodeLayer.clearLayers();
    mapHalfLines = [];
    mapMarkers = {};
    mapHalos = {};

    const positioned = Object.keys(meshNodes).sort().filter(id => nodePositions[id] != null);

    document.getElementById("map-empty").classList
        .toggle("hidden", positioned.length > 0 || Boolean(placementPending));
    updatePlacementBanner();

    const hasTrace = activeTrace && activeTrace.path.length >= 2;
    const links = buildBidirectionalLinks(positioned);

    links.forEach(link => {
        const pa = nodePositions[link.a];
        const pb = nodePositions[link.b];
        const { midA, midB, midCenter } = computeMapHalfLatLngs(pa, pb);

        const onTrace = hasTrace && traceHasEdge(link.a, link.b);
        const weight = onTrace ? 6 : 4;
        const opacity = hasTrace ? (onTrace ? 1 : 0.22) : 0.9;

        const polyA = L.polyline(
            [[pa.lat, pa.lng], midA],
            { color: linkColor(link.aListensB?.ri), weight, opacity }
        ).addTo(mapEdgeLayer);

        const polyB = L.polyline(
            [[pb.lat, pb.lng], midB],
            { color: linkColor(link.bListensA?.ri), weight, opacity }
        ).addTo(mapEdgeLayer);

        let blLine = null;
        let blMarker = null;
        if (link.blacklisted) {
            blLine = L.polyline(
                [[pa.lat, pa.lng], [pb.lat, pb.lng]],
                { color: "#dc2626", weight: 2.5, dashArray: "6 5", interactive: false }
            ).addTo(mapEdgeLayer);

            const blIcon = L.divIcon({
                className: "",
                iconSize: [16, 16],
                iconAnchor: [8, 8],
                html: `<div class="map-bl-badge" title="Blacklisted Link">✕</div>`,
            });
            blMarker = L.marker(midCenter, { icon: blIcon, interactive: false }).addTo(mapEdgeLayer);
        }

        const bindLinkHover = (poly, side) => {
            poly.on("mouseover", ev => {
                const fmt = rt => rt
                    ? `${rt.ri ?? "—"} dBm · SNR ${rt.sn ?? "—"} dB`
                    : "no direct report";
                L.popup({ closeButton: false, offset: [0, -4] })
                    .setLatLng(ev.latlng)
                    .setContent(
                        `<div style="${side === "a" ? "font-weight:700" : ""}">${link.b} → ${link.a} (at ${link.a}): ${fmt(link.aListensB)}</div>` +
                        `<div style="${side === "b" ? "font-weight:700" : ""}">${link.a} → ${link.b} (at ${link.b}): ${fmt(link.bListensA)}</div>` +
                        (link.blacklisted ? `<div style="color:#dc2626;font-weight:700">✕ BLACKLISTED BY LINK POLICY</div>` : "")
                    )
                    .openOn(mapObj);
            });
            poly.on("click", () => highlightMapRoutes(side === "a" ? link.a : link.b));
        };

        bindLinkHover(polyA, "a");
        bindLinkHover(polyB, "b");
        mapHalfLines.push({ a: link.a, b: link.b, polyA, polyB, blLine, blMarker, link });
    });

    positioned.forEach(id => {
        const p = nodePositions[id];
        const flood = getFloodEntry(id);
        const fCls = floodClassMm(flood.waterLevelMm);
        const haloRadius = 35 + Math.min(220, flood.waterLevelMm * 0.08);

        const halo = L.circle([p.lat, p.lng], {
            radius: haloRadius,
            color: fCls.color,
            weight: 1,
            fillColor: fCls.color,
            fillOpacity: flood.waterLevelMm >= 750 ? 0.22 : 0.08,
            interactive: false,
        }).addTo(mapHaloLayer);
        mapHalos[id] = halo;

        const icon = L.divIcon({
            className: "",
            iconSize: [28, 28],
            iconAnchor: [14, 14],
            html: `<div class="map-node-pin${selectedNode === id ? " selected" : ""}" style="background:${fCls.color}">${id.slice(-3)}</div>`,
        });

        const marker = L.marker([p.lat, p.lng], {
            icon,
            draggable: mapDragEnabled,
        }).addTo(mapNodeLayer);

        marker.bindTooltip(
            `<b>${id}</b> · ${fCls.label} (${flood.waterLevelMm} mm)<br>Rain ${flood.rainfallMmph} mm/h · ${flood.temperatureC}°C`,
            { direction: "top", offset: [0, -12] }
        );

        marker.on("click", () => {
            selectedNode = id;
            setActiveTrace(null, null);
            mapRender(false);
            highlightMapRoutes(id);
            renderSideCard();
            graphRender();
        });

        marker.on("drag", ev => {
            const ll = ev.target.getLatLng();
            nodePositions[id] = { lat: Number(ll.lat.toFixed(6)), lng: Number(ll.lng.toFixed(6)) };
            halo.setLatLng(ll);
            updateMapLinksDuringDrag();
        });

        marker.on("dragend", () => {
            savePositions();
            renderSideCard();
            renderFloodList();
        });

        mapMarkers[id] = marker;
    });

    startMapPacketAnimation();

    if (fitView && positioned.length) {
        snapMapToIsland(selectedIslandId);
    }
}

function updateMapLinksDuringDrag() {
    if (!mapObj) return;
    mapHalfLines.forEach(item => {
        const pa = nodePositions[item.a];
        const pb = nodePositions[item.b];
        if (!pa || !pb) return;
        const { midA, midB, midCenter } = computeMapHalfLatLngs(pa, pb);
        item.polyA.setLatLngs([[pa.lat, pa.lng], midA]);
        item.polyB.setLatLngs([[pb.lat, pb.lng], midB]);
        if (item.blLine) {
            item.blLine.setLatLngs([[pa.lat, pa.lng], [pb.lat, pb.lng]]);
        }
        if (item.blMarker) {
            item.blMarker.setLatLng(midCenter);
        }
    });
}

function highlightMapRoutes(nodeId) {
    mapHalfLines.forEach(item => {
        const connected = item.a === nodeId || item.b === nodeId;
        item.polyA.setStyle({ weight: connected ? 6 : 3, opacity: connected ? 1 : 0.2 });
        item.polyB.setStyle({ weight: connected ? 6 : 3, opacity: connected ? 1 : 0.2 });
    });
}

function snapMapToIsland(islandId) {
    if (!mapObj) return;
    const targetIsl = islands().find(i => i.id === islandId);
    const candidateIds = targetIsl ? targetIsl.members : Object.keys(meshNodes);
    const pts = candidateIds
        .map(id => nodePositions[id])
        .filter(Boolean)
        .map(p => [p.lat, p.lng]);

    if (!pts.length) return;
    if (pts.length === 1) {
        mapObj.setView(pts[0], Math.max(mapObj.getZoom(), 15));
    } else {
        mapObj.fitBounds(L.latLngBounds(pts).pad(0.28));
    }
}

function exportGpsLayout() {
    const payload = {
        exported_at: new Date().toISOString(),
        positions: nodePositions,
        flood_sandbox: floodData,
    };
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "riverguard_layout.json";
    a.click();
    URL.revokeObjectURL(a.href);
}

function importGpsLayout(ev) {
    const file = ev.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
        try {
            const parsed = JSON.parse(reader.result);
            if (parsed.positions) {
                nodePositions = parsed.positions;
                savePositions();
            }
            if (parsed.flood_sandbox) {
                floodData = parsed.flood_sandbox;
                saveFlood();
            }
            mapRender(true);
            graphRender();
            renderSideCard();
            renderFloodList();
        } catch (err) {
            alert("Invalid layout JSON file: " + err.message);
        }
    };
    reader.readAsText(file);
    ev.target.value = "";
}