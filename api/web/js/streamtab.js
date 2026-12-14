// Live SSE Stream Inspector Tab

let streamFilter = "all";

function initStreamTab() {
    const sel = document.getElementById("stream-filter");
    if (sel) {
        sel.onchange = () => {
            streamFilter = sel.value;
            document.querySelectorAll("#stream-feed .stream-line").forEach(row => {
                const ev = row.dataset.ev || "";
                const show = streamFilter === "all" || ev.startsWith(streamFilter);
                row.style.display = show ? "" : "none";
            });
        };
    }

    const clearBtn = document.getElementById("btn-clear-stream");
    if (clearBtn) {
        clearBtn.onclick = () => {
            const feed = document.getElementById("stream-feed");
            if (feed) feed.innerHTML = "";
        };
    }

    const controls = document.querySelector(".stream-controls");
    if (controls && !document.getElementById("stream-status-box")) {
        const statusBox = document.createElement("div");
        statusBox.id = "stream-status-box";
        statusBox.className = "stream-status";
        controls.appendChild(statusBox);
    }
    updateStreamStatus();
}

function updateStreamStatus() {
    const box = document.getElementById("stream-status-box");
    if (!box) return;
    if (streamUp && streamEventCount === 0) {
        box.innerHTML = `<span class="dot live"></span> SSE connected (0 events — verify simulator MQTT_HOST & topic match backend)`;
    } else if (streamUp) {
        box.innerHTML = `<span class="dot live"></span> SSE live · ${streamEventCount} events`;
    } else {
        box.innerHTML = `<span class="dot"></span> SSE disconnected (retrying...)`;
    }
}

function appendStreamLine(msg) {
    const feed = document.getElementById("stream-feed");
    if (!feed) return;

    const ev = msg.event || "event";
    const id = msg.node_id || msg.payload?.node_id || "—";
    const ts = new Date().toLocaleTimeString();
    const summary = JSON.stringify(msg.payload || msg).slice(0, 180);

    const line = document.createElement("div");
    line.className = "stream-line";
    line.dataset.ev = ev;
    if (streamFilter !== "all" && !ev.startsWith(streamFilter)) {
        line.style.display = "none";
    }
    line.innerHTML = `<span style="color:var(--muted)">[${ts}]</span> <span class="chan">${ev}</span> <b>${id}</b> ${summary}`;
    feed.prepend(line);

    while (feed.children.length > 250) {
        feed.removeChild(feed.lastChild);
    }
}