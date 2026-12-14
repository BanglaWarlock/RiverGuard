// Unified Resizable 2-Tab Right Inspector:
// - Tab 1 ("network"): Live LoRa radio stats + KPI summary + Clickable Multi-Hop Routing Table
//                      + 3 Separate Interactive Historical Charts (RSSI, SNR, Link Quality) + Link Policy
// - Tab 2 ("flood"):   Selected Node Telemetry + 3 Separate Historical Charts (Water Level, Rainfall, Temperature)

var routeHistoryCache = {}; // node_id -> array of route report docs from /mesh/routes
var lastRouteChartsHtml = {}; // node_id -> last rendered chart stack HTML
var chartReadoutStore = {}; // cardId -> array of hover readout strings
var isBlacklistBoxOpen = true; // Remembers user open/collapsed toggle across full re-renders
var renderedSideNode = null;   // Tracks which node's skeleton is currently mounted in #side-content
var renderedSideTab = null;

function computeLinkQualityScore(rssi, snr) {
  if (typeof rssi !== "number") return null;
  const rssiNorm = Math.min(1, Math.max(0, (rssi + 120) / 80)); // -120..-40 dBm -> 0..1
  const snrVal = typeof snr === "number" ? snr : 0;
  const snrNorm = Math.min(1, Math.max(0, (snrVal + 20) / 35)); // -20..+15 dB -> 0..1
  return Math.round((rssiNorm * 0.6 + snrNorm * 0.4) * 100);
}

function buildNetworkRowsAndTraceHtml(nodeId) {
  const routes = routesByNode[nodeId]?.r || [];
  const tracedDest = (activeTrace && activeTrace.src === nodeId) ? activeTrace.dest : null;

  const routeRows = routes.map(r => {
    const isTraced = tracedDest === r.d;
    const q = computeLinkQualityScore(r.ri, r.sn);
    return `<tr class="route-row${isTraced ? " traced" : ""}" data-dest="${r.d}" title="Click to trace and animate multi-hop path to ${r.d}">
      <td><b>${r.d}</b></td>
      <td>${r.n}</td>
      <td>${r.h ?? "—"}</td>
      <td style="color:${linkColor(r.ri)};font-weight:700">${r.ri ?? "—"}</td>
      <td>${r.sn ?? "—"}</td>
      <td>${q != null ? q + "%" : "—"}</td>
    </tr>`;
  }).join("");

  const tableHtml = routes.length
    ? `<table class="mini">
        <tr><th>Dest</th><th>Next</th><th>Hops</th><th>RSSI</th><th>SNR</th><th>Qual</th></tr>
        ${routeRows}
      </table>`
    : `<p class="none">No route reports received yet.</p>`;

  let traceHtml = "";
  if (activeTrace && activeTrace.src === nodeId && activeTrace.path.length >= 2) {
    const chainBadges = activeTrace.path.map((hopId, idx) =>
      `<span class="hop-pill">${hopId}</span>${idx < activeTrace.path.length - 1 ? `<span class="hop-arrow">→</span>` : ""}`
    ).join("");

    const stepLines = activeTrace.hops.map((h, i) => {
      const hq = computeLinkQualityScore(h.rssi, h.snr);
      return `<div>Hop ${i + 1}: <b>${h.from} → ${h.to}</b> · ${h.rssi ?? "—"} dBm · SNR ${h.snr ?? "—"} dB${hq != null ? ` · Q ${hq}%` : ""}${h.blacklisted ? ` <span style="color:var(--level3)">(blacklisted)</span>` : ""}</div>`;
    }).join("");

    const statusNote = activeTrace.complete
      ? ""
      : `<div style="color:var(--level2);margin-top:4px">Partial path (missing route report from ${activeTrace.path[activeTrace.path.length - 1]})</div>`;

    traceHtml = `
      <div class="trace-card">
        <div class="trace-head">
          <span>Multi-Hop Path (${activeTrace.hops.length} hop${activeTrace.hops.length === 1 ? "" : "s"})</span>
          <button type="button" class="tool-btn" id="btn-side-stop-trace">Stop</button>
        </div>
        <div class="hop-chain">${chainBadges}</div>
        <div class="hop-step-list">${stepLines}${statusNote}</div>
      </div>`;
  }

  return { routes, tracedDest, tableHtml, traceHtml };
}

function bindNetworkTableEvents(container) {
  if (!container) return;
  container.querySelectorAll("tr.route-row").forEach(row => {
    row.onclick = () => {
      const dest = row.dataset.dest;
      if (activeTrace && activeTrace.src === selectedNode && activeTrace.dest === dest) {
        setActiveTrace(null, null);
      } else {
        setActiveTrace(selectedNode, dest);
      }
      renderSideCard();
      graphRender();
      mapRender(false);
    };
  });

  const stopTraceBtn = document.getElementById("btn-side-stop-trace");
  if (stopTraceBtn) {
    stopTraceBtn.onclick = () => {
      setActiveTrace(null, null);
      renderSideCard();
      graphRender();
      mapRender(false);
    };
  }
}

// Surgical live update: updates numbers, routing table, and charts WITHOUT wiping DOM or scrollTop
function updateSideNetworkInPlace(updateCharts = false) {
  if (!selectedNode || sideTab !== "network") return;
  if (renderedSideNode !== selectedNode || renderedSideTab !== "network") {
    renderSideCard();
    return;
  }

  const n = meshNodes[selectedNode];
  if (!n) return;
  const ts = parseTs(n?.last_seen);
  const routes = routesByNode[selectedNode]?.r || [];
  const tx = n?.tx_packets ?? 0;
  const rx = n?.rx_packets ?? 0;
  const rxTxRatio = tx > 0 ? `${Math.round((rx / tx) * 100)}%` : "—";
  const firstHopQual = computeLinkQualityScore(n?.first_hop_rssi, n?.first_hop_snr);

  const setTxt = (id, val) => {
    const node = document.getElementById(id);
    if (node && node.textContent !== val) node.textContent = val;
  };

  setTxt("net-kpi-qual", firstHopQual != null ? firstHopQual + "%" : "—");
  setTxt("net-kpi-rxtx", rxTxRatio);
  setTxt("net-kpi-reach", `${routes.length} nodes`);
  setTxt("net-dd-seen", ts ? ts.toLocaleString() : "—");
  setTxt("net-dd-uptime", `${n?.uptime_minute ?? "—"} min`);
  setTxt("net-dd-sf", n?.sf != null ? "SF" + n.sf : "—");
  setTxt("net-dd-rssi", `${n?.first_hop_rssi ?? "—"} dBm / ${n?.first_hop_snr ?? "—"} dB`);
  setTxt("net-dd-pkts", `${n?.tx_packets ?? "—"} / ${n?.rx_packets ?? "—"}`);
  setTxt("net-dd-bytes", `${n?.tx_bytes ?? "—"} / ${n?.rx_bytes ?? "—"}`);
  setTxt("net-dd-seq", `${n?.telemetry_seq ?? "—"} / ${n?.topology_seq ?? "—"}`);
  setTxt("net-route-count", `Routing Table (${routes.length})`);

  const tableHost = document.getElementById("net-route-table-host");
  const traceHost = document.getElementById("net-trace-host");
  if (tableHost && traceHost) {
    const { tracedDest, tableHtml, traceHtml } = buildNetworkRowsAndTraceHtml(selectedNode);
    tableHost.innerHTML = tableHtml;
    traceHost.innerHTML = traceHtml;
    bindNetworkTableEvents(tableHost);
    bindNetworkTableEvents(traceHost);

    if (updateCharts) {
      loadAndRenderNodeRouteHistory(selectedNode, tracedDest);
    }
  }
}

function renderSideCard() {
  const el = document.getElementById("side-content");
  if (!el) return;

  if (!selectedNode || !meshNodes[selectedNode]) {
    renderedSideNode = null;
    renderedSideTab = null;
    el.innerHTML = `<p class="none">Click any node in the graph or map to inspect LoRa telemetry, multi-hop routes, and flood history.</p>`;
    return;
  }

  renderedSideNode = selectedNode;
  renderedSideTab = sideTab;

  const n = meshNodes[selectedNode];
  const isl = nodeIsland(selectedNode);
  const ts = parseTs(n?.last_seen);
  const headerHtml = `
    <div class="side-head">
      <div>
        <div class="side-title">${selectedNode}</div>
        <span class="pill">${isl ? isl.label : "No Island"}</span>
      </div>
      <button type="button" class="tool-btn" id="btn-side-focus-map">Locate on Map</button>
    </div>`;

  if (sideTab === "network") {
    const tx = n?.tx_packets ?? 0;
    const rx = n?.rx_packets ?? 0;
    const rxTxRatio = tx > 0 ? `${Math.round((rx / tx) * 100)}%` : "—";
    const firstHopQual = computeLinkQualityScore(n?.first_hop_rssi, n?.first_hop_snr);
    const { routes, tracedDest, tableHtml, traceHtml } = buildNetworkRowsAndTraceHtml(selectedNode);

    const curBlHtml = typeof lastBlacklistCurrentHtml !== "undefined" ? lastBlacklistCurrentHtml : "";
    const histBlHtml = typeof lastBlacklistHistoryHtml !== "undefined" ? lastBlacklistHistoryHtml : "";

    el.innerHTML = `${headerHtml}
      <div class="kpi-strip">
        <div class="kpi-cell">
          <div class="kpi-lbl">1st-Hop Quality</div>
          <div class="kpi-val" id="net-kpi-qual">${firstHopQual != null ? firstHopQual + "%" : "—"}</div>
        </div>
        <div class="kpi-cell">
          <div class="kpi-lbl">Rx / Tx Ratio</div>
          <div class="kpi-val" id="net-kpi-rxtx">${rxTxRatio}</div>
        </div>
        <div class="kpi-cell">
          <div class="kpi-lbl">Reachable</div>
          <div class="kpi-val" id="net-kpi-reach">${routes.length} nodes</div>
        </div>
      </div>

      <dl style="margin-top:8px">
        <dt>Last seen</dt><dd id="net-dd-seen">${ts ? ts.toLocaleString() : "—"}</dd>
        <dt>Uptime</dt><dd id="net-dd-uptime">${n?.uptime_minute ?? "—"} min</dd>
        <dt>Spreading factor</dt><dd id="net-dd-sf">${n?.sf != null ? "SF" + n.sf : "—"}</dd>
        <dt>1st-hop RSSI / SNR</dt><dd id="net-dd-rssi">${n?.first_hop_rssi ?? "—"} dBm / ${n?.first_hop_snr ?? "—"} dB</dd>
        <dt>Tx / Rx packets</dt><dd id="net-dd-pkts">${n?.tx_packets ?? "—"} / ${n?.rx_packets ?? "—"}</dd>
        <dt>Tx / Rx bytes</dt><dd id="net-dd-bytes">${n?.tx_bytes ?? "—"} / ${n?.rx_bytes ?? "—"}</dd>
        <dt>Seq (Tel / Route)</dt><dd id="net-dd-seq">${n?.telemetry_seq ?? "—"} / ${n?.topology_seq ?? "—"}</dd>
      </dl>

      <div class="sec-title">
        <span id="net-route-count">Routing Table (${routes.length})</span>
        <span style="font-weight:500;text-transform:none">Click row to animate path</span>
      </div>
      <div id="net-route-table-host">${tableHtml}</div>
      <div id="net-trace-host">${traceHtml}</div>

      <div class="sec-title">
        <span>Historical Link Telemetry</span>
        <span id="route-hist-target" style="font-weight:500;text-transform:none">${tracedDest ? `to ${tracedDest}` : "basin avg"}</span>
      </div>
      <div id="side-route-history" class="chart-stack">
        ${lastRouteChartsHtml[selectedNode] || `<p class="none">Loading historical route reports...</p>`}
      </div>

      <details class="bl-box" id="bl-details-box"${isBlacklistBoxOpen ? " open" : ""}>
        <summary>Link Policy (Blacklist)</summary>
        <div id="blacklist-current">${curBlHtml}</div>
        <div id="blacklist-history">${histBlHtml}</div>
      </details>`;

    const blDetails = document.getElementById("bl-details-box");
    if (blDetails) {
      blDetails.addEventListener("toggle", () => {
        isBlacklistBoxOpen = blDetails.open;
      });
    }

    bindNetworkTableEvents(el);
    renderBlacklistPanel(false);
    loadAndRenderNodeRouteHistory(selectedNode, tracedDest);
  } else {
    const f = getFloodEntry(selectedNode);
    const cls = floodClassMm(f.waterLevelMm);
    const p = nodePositions[selectedNode];
    const hist = getNodeFloodHistory(selectedNode);

    el.innerHTML = `${headerHtml}
      <dl>
        <dt>Flood Status</dt>
        <dd><span id="side-flood-badge" class="flood-class" style="background:${cls.color}">${cls.label}</span></dd>
        <dt>Water Level</dt><dd id="side-flood-wl">${f.waterLevelMm} mm</dd>
        <dt>Rainfall Rate</dt><dd id="side-flood-rain">${f.rainfallMmph} mm/h</dd>
        <dt>Air Temp / Hum</dt><dd id="side-flood-env">${f.temperatureC} °C · ${f.humidityPct}%</dd>
        <dt>Coordinates</dt><dd>${p ? `${p.lat}, ${p.lng}` : "Unplaced"}</dd>
      </dl>

      <div class="sec-title">
        <span>${selectedNode} Individual Hydrographs</span>
        <span id="side-flood-samples" style="font-weight:500;text-transform:none">${hist.length} samples</span>
      </div>
      <div id="side-node-hydrograph" class="chart-stack"></div>

      <div style="display:flex;gap:6px;margin-top:12px">
        <button type="button" class="tool-btn primary" id="btn-open-sandbox" style="flex:1">Open in Flood Sandbox</button>
        <button type="button" class="tool-btn" id="btn-side-reset-node-hist">Clear Log</button>
      </div>`;

    renderNodeSideHydrographs(selectedNode);

    document.getElementById("btn-open-sandbox").onclick = () => {
      switchTab("flood");
      renderFloodList();
    };
    document.getElementById("btn-side-reset-node-hist").onclick = () => {
      delete floodHistoryByNode[selectedNode];
      seedNodeFloodHistory(selectedNode);
      renderSideCard();
    };
  }

  document.getElementById("btn-side-focus-map").onclick = () => {
    if (!nodePositions[selectedNode]) {
      autoPlaceMissingNodes();
    }
    switchTab("map");
    mapRender(false);
    const p = nodePositions[selectedNode];
    if (p && mapObj) mapObj.setView([p.lat, p.lng], 16);
  };
}

function updateSideFloodInPlace() {
  if (!selectedNode || sideTab !== "flood") return;
  const f = getFloodEntry(selectedNode);
  const cls = floodClassMm(f.waterLevelMm);
  const badge = document.getElementById("side-flood-badge");
  if (badge) {
    badge.textContent = cls.label;
    badge.style.background = cls.color;
  }
  const wl = document.getElementById("side-flood-wl");
  if (wl) wl.textContent = `${f.waterLevelMm} mm`;
  const rain = document.getElementById("side-flood-rain");
  if (rain) rain.textContent = `${f.rainfallMmph} mm/h`;
  const env = document.getElementById("side-flood-env");
  if (env) env.textContent = `${f.temperatureC} °C · ${f.humidityPct}%`;

  const hist = getNodeFloodHistory(selectedNode);
  const samp = document.getElementById("side-flood-samples");
  if (samp) samp.textContent = `${hist.length} samples`;

  renderNodeSideHydrographs(selectedNode);
}

function buildSingleSeriesChartCard({ title, unit, color, fillArea = false, minVal, maxVal, points }) {
  const valid = points.filter(p => typeof p.val === "number" && isFinite(p.val));
  if (!valid.length) {
    return `<div class="mini-chart-box"><div class="mini-chart-head"><span>${title}</span></div><p class="none">No samples recorded.</p></div>`;
  }

  const W = 320;
  const H = 88;
  const padL = 34;
  const padR = 10;
  const padT = 8;
  const padB = 16;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;

  const span = Math.max(0.001, maxVal - minVal);
  const xFor = i => padL + (valid.length === 1 ? plotW / 2 : (i / (valid.length - 1)) * plotW);
  const yFor = v => padT + plotH - ((Math.min(maxVal, Math.max(minVal, v)) - minVal) / span) * plotH;

  const linePath = valid.map((pt, i) => `${i === 0 ? "M" : "L"}${xFor(i).toFixed(1)},${yFor(pt.val).toFixed(1)}`).join(" ");
  const areaPath = fillArea
    ? `<path d="${linePath} L${xFor(valid.length - 1).toFixed(1)},${(padT + plotH).toFixed(1)} L${xFor(0).toFixed(1)},${(padT + plotH).toFixed(1)} Z" fill="${color}" fill-opacity="0.12"/>`
    : "";

  const latest = valid[valid.length - 1];
  const minObs = Math.min(...valid.map(p => p.val));
  const maxObs = Math.max(...valid.map(p => p.val));
  const firstLbl = valid[0].timeStr || "";
  const lastLbl = latest.timeStr || "";
  const cardId = "mc_" + Math.random().toString(36).slice(2, 9);

  chartReadoutStore[cardId] = valid.map(pt =>
    `${pt.val}${unit}${pt.extra ? " · " + pt.extra : ""}${pt.timeStr ? " (" + pt.timeStr + ")" : ""}`
  );

  const circles = valid.map((pt, i) => {
    const cx = xFor(i).toFixed(1);
    const cy = yFor(pt.val).toFixed(1);
    return `<circle cx="${cx}" cy="${cy}" r="3.2" fill="${color}" class="pt-hit" data-idx="${i}"/>`;
  }).join("");

  return `
    <div class="mini-chart-box" id="${cardId}">
      <div class="mini-chart-head">
        <span style="color:${color}">${title}</span>
        <span class="mini-chart-readout" data-default="Latest: ${latest.val}${unit}">Latest: ${latest.val}${unit}</span>
      </div>
      <svg viewBox="0 0 ${W} ${H}">
        <line x1="${padL}" y1="${padT}" x2="${padL}" y2="${padT + plotH}" stroke="var(--border)"/>
        <line x1="${padL}" y1="${padT + plotH}" x2="${W - padR}" y2="${padT + plotH}" stroke="var(--border)"/>
        <text x="${padL - 4}" y="${padT + 4}" text-anchor="end" font-size="8" fill="var(--muted)">${maxVal}</text>
        <text x="${padL - 4}" y="${padT + plotH}" text-anchor="end" font-size="8" fill="var(--muted)">${minVal}</text>
        ${areaPath}
        <path d="${linePath}" fill="none" stroke="${color}" stroke-width="2"/>
        ${circles}
        <text x="${padL}" y="${H - 2}" text-anchor="start" font-size="8" fill="var(--muted)">${firstLbl}</text>
        <text x="${W - padR}" y="${H - 2}" text-anchor="end" font-size="8" fill="var(--muted)">${lastLbl}</text>
      </svg>
      <div class="mini-chart-meta">
        <span>Min: ${minObs}${unit}</span>
        <span>Max: ${maxObs}${unit}</span>
      </div>
    </div>`;
}

function bindMiniChartHover(container) {
  if (!container) return;
  container.querySelectorAll(".mini-chart-box").forEach(box => {
    const readout = box.querySelector(".mini-chart-readout");
    const labels = chartReadoutStore[box.id] || [];
    if (!readout) return;
    box.querySelectorAll("circle.pt-hit").forEach(dot => {
      dot.addEventListener("mouseenter", () => {
        const idx = parseInt(dot.dataset.idx, 10);
        if (labels[idx]) readout.textContent = labels[idx];
      });
      dot.addEventListener("mouseleave", () => {
        readout.textContent = readout.dataset.default;
      });
    });
  });
}

function renderNodeSideHydrographs(nodeId) {
  const box = document.getElementById("side-node-hydrograph");
  if (!box) return;
  const hist = getNodeFloodHistory(nodeId);
  if (!hist.length) {
    box.innerHTML = `<p class="none">No historical samples recorded for ${nodeId}.</p>`;
    return;
  }

  const fmtTime = ts => new Date(ts).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });

  const wlPoints = hist.map(h => ({
    val: h.waterLevelMm,
    timeStr: fmtTime(h.ts),
    extra: floodClassMm(h.waterLevelMm).label,
  }));

  const rainPoints = hist.map(h => ({
    val: h.rainfallMmph,
    timeStr: fmtTime(h.ts),
    extra: h.label,
  }));

  const tempPoints = hist.map(h => ({
    val: h.temperatureC,
    timeStr: fmtTime(h.ts),
    extra: `${h.humidityPct}% RH`,
  }));

  box.innerHTML =
    buildSingleSeriesChartCard({
      title: "Water Level (mm)",
      unit: " mm",
      color: "var(--primary)",
      fillArea: true,
      minVal: 0,
      maxVal: 3000,
      points: wlPoints,
    }) +
    buildSingleSeriesChartCard({
      title: "Rainfall Rate (mm/h)",
      unit: " mm/h",
      color: "#3b82f6",
      fillArea: true,
      minVal: 0,
      maxVal: 120,
      points: rainPoints,
    }) +
    buildSingleSeriesChartCard({
      title: "Ambient Temperature (°C)",
      unit: " °C",
      color: "#f59e0b",
      fillArea: false,
      minVal: 18,
      maxVal: 42,
      points: tempPoints,
    });

  bindMiniChartHover(box);
}

async function loadAndRenderNodeRouteHistory(nodeId, targetDest) {
  const box = document.getElementById("side-route-history");
  if (!box) return;

  let reports = routeHistoryCache[nodeId];
  if (!reports) {
    const url = "/mesh/routes?node_id=" + encodeURIComponent(nodeId) + "&limit=25";
    reports = await api(url).catch(() => []);
    routeHistoryCache[nodeId] = reports;
  }

  if (selectedNode !== nodeId || sideTab !== "network") return;

  if (!reports || !reports.length) {
    box.innerHTML = `<p class="none">No historical route reports stored in backend for ${nodeId}.</p>`;
    return;
  }

  const ordered = [...reports].reverse();
  const rssiPts = [];
  const snrPts = [];
  const qualPts = [];

  ordered.forEach(doc => {
    const rList = doc.payload?.r || [];
    const rawTs = doc.ts || doc.created_at || doc.timestamp || doc.payload?.ts;
    const tsObj = parseTs(rawTs);
    const timeStr = tsObj ? tsObj.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "";

    let rssi = null;
    let snr = null;
    let hops = null;

    if (targetDest) {
      const hit = rList.find(x => x.d === targetDest);
      rssi = hit?.ri ?? null;
      snr = hit?.sn ?? null;
      hops = hit?.h ?? null;
    } else if (rList.length) {
      const validRssi = rList.map(x => x.ri).filter(v => typeof v === "number");
      const validSnr = rList.map(x => x.sn).filter(v => typeof v === "number");
      if (validRssi.length) {
        rssi = Number((validRssi.reduce((a, b) => a + b, 0) / validRssi.length).toFixed(1));
      }
      if (validSnr.length) {
        snr = Number((validSnr.reduce((a, b) => a + b, 0) / validSnr.length).toFixed(1));
      }
      hops = Math.max(...rList.map(x => x.h || 0));
    }

    const qual = computeLinkQualityScore(rssi, snr);
    const extraHop = hops != null ? `${hops} hop${hops === 1 ? "" : "s"}` : "";

    if (rssi != null) rssiPts.push({ val: rssi, timeStr, extra: extraHop });
    if (snr != null) snrPts.push({ val: snr, timeStr, extra: extraHop });
    if (qual != null) {
      qualPts.push({
        val: qual,
        timeStr,
        extra: `${rssi} dBm / ${snr ?? "?"} dB`,
      });
    }
  });

  if (!rssiPts.length) {
    box.innerHTML = `<p class="none">No RSSI/SNR values recorded${targetDest ? ` for ${targetDest}` : ""}.</p>`;
    return;
  }

  box.innerHTML =
    buildSingleSeriesChartCard({
      title: "Signal Strength — RSSI (dBm)",
      unit: " dBm",
      color: "var(--primary)",
      fillArea: false,
      minVal: -120,
      maxVal: -40,
      points: rssiPts,
    }) +
    buildSingleSeriesChartCard({
      title: "Signal-to-Noise — SNR (dB)",
      unit: " dB",
      color: "#8b5cf6",
      fillArea: false,
      minVal: -20,
      maxVal: 15,
      points: snrPts,
    }) +
    buildSingleSeriesChartCard({
      title: "Link Quality Index (RSSI × SNR)",
      unit: "%",
      color: "#16a34a",
      fillArea: true,
      minVal: 0,
      maxVal: 100,
      points: qualPts,
    });

  bindMiniChartHover(box);

  lastRouteChartsHtml[nodeId] = box.innerHTML;
}