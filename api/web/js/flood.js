// Dynamic Multi-Stage Flood & Environmental Scenarios + Per-Node History Store

let activeScenarioTimer = null;
let activeScenarioName = null;
let activeScenarioStep = 0;

var floodHistoryByNode = {}; // node_id -> [{ ts, label, waterLevelMm, rainfallMmph, temperatureC, humidityPct }]
const MAX_NODE_HISTORY = 45;

function initFloodControls() {
  document.getElementById("btn-sim-dry").onclick = () => startScenario("dry", "Baseline Dry (Diurnal)");
  document.getElementById("btn-sim-rain").onclick = () => startScenario("monsoon", "Monsoon Squall");
  document.getElementById("btn-sim-wave").onclick = () => startScenario("wave", "Flash Flood Wave");
  document.getElementById("btn-sim-compound").onclick = () => startScenario("compound", "Compound Tide+Rain");
  document.getElementById("btn-sim-stop").onclick = stopScenario;
}

function getNodeFloodHistory(id) {
  if (!floodHistoryByNode[id] || !floodHistoryByNode[id].length) {
    seedNodeFloodHistory(id);
  }
  return floodHistoryByNode[id];
}

function seedNodeFloodHistory(id) {
  const cur = getFloodEntry(id);
  const now = Date.now();
  const list = [];
  for (let i = 9; i >= 1; i--) {
    const jitter = Math.round(Math.sin(i * 0.8 + id.charCodeAt(id.length - 1)) * 28);
    list.push({
      ts: now - i * 120000,
      label: "Baseline",
      waterLevelMm: Math.max(120, cur.waterLevelMm - i * 12 + jitter),
      rainfallMmph: Math.max(0, Number((cur.rainfallMmph - i * 0.15).toFixed(1))),
      temperatureC: cur.temperatureC,
      humidityPct: cur.humidityPct,
    });
  }
  list.push({
    ts: now,
    label: "Current",
    waterLevelMm: cur.waterLevelMm,
    rainfallMmph: cur.rainfallMmph,
    temperatureC: cur.temperatureC,
    humidityPct: cur.humidityPct,
  });
  floodHistoryByNode[id] = list;
}

function recordNodeFloodPoint(id, label = "Update") {
  if (!floodHistoryByNode[id]) seedNodeFloodHistory(id);
  const f = getFloodEntry(id);
  floodHistoryByNode[id].push({
    ts: Date.now(),
    label,
    waterLevelMm: f.waterLevelMm,
    rainfallMmph: f.rainfallMmph,
    temperatureC: f.temperatureC,
    humidityPct: f.humidityPct,
  });
  if (floodHistoryByNode[id].length > MAX_NODE_HISTORY) {
    floodHistoryByNode[id].shift();
  }
}

function startScenario(type, label) {
  stopScenario();
  activeScenarioName = type;
  activeScenarioStep = 0;

  const pill = document.getElementById("sim-status-pill");
  if (pill) {
    pill.textContent = `Running: ${label}`;
    pill.classList.remove("hidden");
  }
  document.getElementById("btn-sim-stop").disabled = false;

  const btnMap = {
    dry: "btn-sim-dry",
    monsoon: "btn-sim-rain",
    wave: "btn-sim-wave",
    compound: "btn-sim-compound",
  };
  Object.entries(btnMap).forEach(([k, btnId]) => {
    const el = document.getElementById(btnId);
    if (el) el.classList.toggle("active", k === type);
  });

  runScenarioTick();
  activeScenarioTimer = setInterval(runScenarioTick, 450);
}

function stopScenario() {
  if (activeScenarioTimer) {
    clearInterval(activeScenarioTimer);
    activeScenarioTimer = null;
  }
  activeScenarioName = null;

  const pill = document.getElementById("sim-status-pill");
  if (pill) pill.classList.add("hidden");

  const stopBtn = document.getElementById("btn-sim-stop");
  if (stopBtn) stopBtn.disabled = true;

  ["btn-sim-dry", "btn-sim-rain", "btn-sim-wave", "btn-sim-compound"].forEach(btnId => {
    const el = document.getElementById(btnId);
    if (el) el.classList.remove("active");
  });
}

function runScenarioTick() {
  const ordered = getOrderedRiverNodes();
  if (!ordered.length) return;
  activeScenarioStep += 1;
  const s = activeScenarioStep;
  const nCount = ordered.length;

  ordered.forEach((id, idx) => {
    const entry = getFloodEntry(id);
    const normPos = nCount > 1 ? idx / (nCount - 1) : 0.5; // 0 = upstream, 1 = downstream

    if (activeScenarioName === "dry") {
      // Diurnal calm cycle: gentle tide oscillation + daytime heat curve
      const phase = s * 0.25 + idx * 0.4;
      entry.waterLevelMm = Math.round(240 + normPos * 90 + Math.sin(phase) * 45);
      entry.rainfallMmph = 0.0;
      entry.temperatureC = Number((30.2 + Math.sin(phase * 0.6) * 2.1).toFixed(1));
      entry.humidityPct = Math.round(72 - Math.sin(phase * 0.6) * 8);
      recordNodeFloodPoint(id, "Diurnal Dry");
    } else if (activeScenarioName === "monsoon") {
      // Moving rainband: rain spikes first, runoff water level rises 2-3 ticks later, then drains
      const bandCenter = (s * 0.45) % (nCount + 5);
      const dist = Math.abs(bandCenter - idx);
      const rainBurst = Math.max(0, 78 - dist * 22);
      const laggedDist = Math.abs(bandCenter - 2.2 - idx);
      const runoffSurge = Math.max(0, 1450 - laggedDist * 360);

      entry.rainfallMmph = Number((2.0 + rainBurst).toFixed(1));
      entry.waterLevelMm = Math.min(3000, Math.round(320 + runoffSurge));
      entry.temperatureC = Number((28.8 - (rainBurst / 24)).toFixed(1));
      entry.humidityPct = Math.min(99, Math.round(76 + rainBurst * 0.28));
      recordNodeFloodPoint(id, "Monsoon Squall");
    } else if (activeScenarioName === "wave") {
      // Upstream flash-flood crest moving downstream with asymmetric recession tail
      const crestPos = (s * 0.55) % (nCount + 5);
      const delta = idx - crestPos; // negative = behind crest (recession), positive = ahead (rising)
      const surge = delta > 0
        ? Math.max(0, 2450 - delta * 820)
        : Math.max(0, 2450 + delta * 390);

      entry.waterLevelMm = Math.min(3000, Math.round(340 + surge));
      entry.rainfallMmph = surge > 1100 ? Number((48 + surge / 65).toFixed(1)) : 6.5;
      entry.temperatureC = Number((28.4 - surge / 950).toFixed(1));
      entry.humidityPct = Math.min(99, Math.round(77 + surge / 115));
      recordNodeFloodPoint(id, "Flash Surge");
    } else if (activeScenarioName === "compound") {
      // Coastal tidal surge pushing upstream (idx = nCount-1 -> 0) + upstream rain runoff (idx = 0 -> nCount-1)
      const tideWave = (0.5 + 0.5 * Math.sin(s * 0.22)) * normPos * 1650;
      const upstreamRain = (0.5 + 0.5 * Math.sin(s * 0.22 - 0.8)) * (1 - normPos) * 1550;
      const combined = tideWave + upstreamRain;

      entry.waterLevelMm = Math.min(3000, Math.round(380 + combined));
      entry.rainfallMmph = Number(((1 - normPos) * 52 * (0.5 + 0.5 * Math.sin(s * 0.22))).toFixed(1));
      entry.temperatureC = Number((27.6 - combined / 1100).toFixed(1));
      entry.humidityPct = Math.min(98, Math.round(80 + combined / 130));
      recordNodeFloodPoint(id, "Compound Flood");
    }
  });

  saveFlood();
  syncFloodVisualsOnly();
}

function getOrderedRiverNodes() {
  return Object.keys(meshNodes).sort((a, b) => {
    const pa = nodePositions[a];
    const pb = nodePositions[b];
    if (pa && pb && pa.lat !== pb.lat) return pb.lat - pa.lat;
    return a.localeCompare(b);
  });
}

// Lightweight in-place update so running scenarios NEVER reset active multi-hop route traces
function syncFloodVisualsOnly() {
  graphUpdateFloodVisuals();
  mapUpdateFloodVisuals();
  updateFloodCardsInPlace();
  if (sideTab === "flood" && typeof updateSideFloodInPlace === "function") {
    updateSideFloodInPlace();
  }
}

function updateFloodCardsInPlace() {
  document.querySelectorAll("#flood-list .node-card[data-node-id]").forEach(card => {
    const id = card.dataset.nodeId;
    const f = getFloodEntry(id);
    const cls = floodClassMm(f.waterLevelMm);
    const badge = card.querySelector(".flood-class");
    if (badge) {
      badge.textContent = cls.label;
      badge.style.background = cls.color;
    }
    const wlVal = card.querySelector(".val-wl");
    const wlInp = card.querySelector(".inp-wl");
    if (wlVal) wlVal.textContent = `${f.waterLevelMm} mm`;
    if (wlInp) wlInp.value = f.waterLevelMm;

    const rVal = card.querySelector(".val-rain");
    const rInp = card.querySelector(".inp-rain");
    if (rVal) rVal.textContent = `${f.rainfallMmph} mm/h`;
    if (rInp) rInp.value = f.rainfallMmph;

    const tVal = card.querySelector(".val-temp");
    const tInp = card.querySelector(".inp-temp");
    if (tVal) tVal.textContent = `${f.temperatureC} °C`;
    if (tInp) tInp.value = f.temperatureC;

    const hVal = card.querySelector(".val-hum");
    const hInp = card.querySelector(".inp-hum");
    if (hVal) hVal.textContent = `${f.humidityPct}%`;
    if (hInp) hInp.value = f.humidityPct;
  });
}

function renderFloodList() {
  const el = document.getElementById("flood-list");
  if (!el) return;
  const groups = islands();
  if (!groups.length) {
    el.innerHTML = `<p class="none">No mesh nodes discovered yet.</p>`;
    return;
  }

  el.innerHTML = "";
  groups.forEach(group => {
    const head = document.createElement("h3");
    head.className = "island-head";
    head.textContent = `${group.label} — ${group.members.join(", ")}`;
    el.appendChild(head);

    const grid = document.createElement("div");
    grid.className = "flood-grid";
    group.members.forEach(id => grid.appendChild(buildFloodNodeCard(id)));
    el.appendChild(grid);
  });
}

function buildFloodNodeCard(id) {
  const f = getFloodEntry(id);
  const cls = floodClassMm(f.waterLevelMm);
  const p = nodePositions[id];

  const card = document.createElement("div");
  card.className = "node-card" + (selectedNode === id ? " selected" : "");
  card.dataset.nodeId = id;
  card.innerHTML = `
      <div class="row-head">
        <span><b>${id}</b>${selectedNode === id ? ` <span class="mini-tag">inspecting</span>` : ""}</span>
        <span class="flood-class" style="background:${cls.color}">${cls.label}</span>
      </div>
      <div class="sim-field">
        <label><span>Water Level</span><span class="val-wl">${f.waterLevelMm} mm</span></label>
        <input type="range" class="inp-wl" min="0" max="3000" step="10" value="${f.waterLevelMm}">
      </div>
      <div class="sim-field">
        <label><span>Rainfall</span><span class="val-rain">${f.rainfallMmph} mm/h</span></label>
        <input type="range" class="inp-rain" min="0" max="120" step="0.5" value="${f.rainfallMmph}">
      </div>
      <div class="gps-grid">
        <div class="sim-field">
          <label><span>Temp</span><span class="val-temp">${f.temperatureC} °C</span></label>
          <input type="range" class="inp-temp" min="18" max="42" step="0.1" value="${f.temperatureC}">
        </div>
        <div class="sim-field">
          <label><span>Humidity</span><span class="val-hum">${f.humidityPct}%</span></label>
          <input type="range" class="inp-hum" min="25" max="100" step="1" value="${f.humidityPct}">
        </div>
      </div>
      <div class="pos-row">
        <input type="number" step="any" class="pos-lat" placeholder="Lat" value="${p?.lat ?? ""}">
        <input type="number" step="any" class="pos-lng" placeholder="Lng" value="${p?.lng ?? ""}">
        <button type="button" class="tool-btn place-btn">${p ? "Move on Map" : "Place on Map"}</button>
      </div>`;

  card.addEventListener("click", (ev) => {
    if (ev.target.tagName === "INPUT" || ev.target.tagName === "BUTTON") return;
    selectedNode = id;
    setSideTab("flood");
    renderFloodList();
  });

  const bindRange = (sel, key, labelSel, suffix, parser) => {
    const inp = card.querySelector(sel);
    inp.addEventListener("input", () => {
      selectedNode = id;
      f[key] = parser(inp.value);
      card.querySelector(labelSel).textContent = `${f[key]}${suffix}`;
      const updatedCls = floodClassMm(f.waterLevelMm);
      const badge = card.querySelector(".flood-class");
      badge.textContent = updatedCls.label;
      badge.style.background = updatedCls.color;
      saveFlood();
      graphUpdateFloodVisuals();
      mapUpdateFloodVisuals();
      if (sideTab === "flood") updateSideFloodInPlace();
    });
    inp.addEventListener("change", () => {
      recordNodeFloodPoint(id, "Manual Slider");
      if (sideTab === "flood") updateSideFloodInPlace();
    });
  };

  bindRange(".inp-wl", "waterLevelMm", ".val-wl", " mm", v => parseInt(v, 10));
  bindRange(".inp-rain", "rainfallMmph", ".val-rain", " mm/h", v => parseFloat(v));
  bindRange(".inp-temp", "temperatureC", ".val-temp", " °C", v => parseFloat(v));
  bindRange(".inp-hum", "humidityPct", ".val-hum", "%", v => parseInt(v, 10));

  const commitPos = () => {
    const lat = parseFloat(card.querySelector(".pos-lat").value);
    const lng = parseFloat(card.querySelector(".pos-lng").value);
    if (isFinite(lat) && isFinite(lng)) {
      nodePositions[id] = { lat, lng };
      savePositions();
      mapRender(false);
      renderSideCard();
    }
  };
  card.querySelector(".pos-lat").addEventListener("change", commitPos);
  card.querySelector(".pos-lng").addEventListener("change", commitPos);

  card.querySelector(".place-btn").addEventListener("click", () => {
    placementPending = id;
    switchTab("map");
    updatePlacementBanner();
  });

  return card;
}