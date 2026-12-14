var blacklistHistory = [];
var lastBlacklistCurrentHtml = `<p class="none">Loading policy...</p>`;
var lastBlacklistHistoryHtml = "";

async function renderBlacklistPanel(forceRefresh = false) {
    const cur = document.getElementById("blacklist-current");
    const hist = document.getElementById("blacklist-history");
    if (!cur || !hist) return;

    if (!activeBlacklist) {
        lastBlacklistCurrentHtml = `<p class="none">No policy published.</p>`;
    } else {
        const edges = activeBlacklist.edges || [];
        const reason = activeBlacklist.reason ? ` · ${activeBlacklist.reason}` : "";
        const edgeRows = edges.length
            ? edges.map(e => `<div class="bl-edge">${e[0]} ⇄ ${e[1]}</div>`).join("")
            : `<p class="none">No links disabled.</p>`;
        lastBlacklistCurrentHtml =
            `<div class="bl-current">` +
            `<span class="flood-class" style="background:${edges.length ? "var(--level3)" : "var(--level0)"}">${edges.length} disabled</span>` +
            `<span class="bl-meta">v${activeBlacklist.v ?? 1} · seq ${activeBlacklist.sequence}${reason}</span>` +
            `</div>${edgeRows}`;
    }
    cur.innerHTML = lastBlacklistCurrentHtml;

    if (forceRefresh || !blacklistHistory.length) {
        if (lastBlacklistHistoryHtml && !hist.innerHTML) {
            hist.innerHTML = lastBlacklistHistoryHtml;
        }
        blacklistHistory = await api("/mesh/blacklists?limit=10").catch(() => blacklistHistory);
    }

    const activeSeq = activeBlacklist?.sequence;
    lastBlacklistHistoryHtml = blacklistHistory.length
        ? blacklistHistory.map(b => {
            const isCurrent = b.sequence === activeSeq;
            const edges = (b.edges || []).map(e => `${e[0]}⇄${e[1]}`).join(", ") || "none";
            return `<div class="bl-row${isCurrent ? " current" : ""}">` +
                `<span class="bl-meta">v${b.v ?? 1} · seq ${b.sequence}${isCurrent ? " · active" : ""}</span>` +
                `<span class="bl-edges">${edges}</span></div>`;
        }).join("")
        : `<p class="none">No history.</p>`;
    hist.innerHTML = lastBlacklistHistoryHtml;
}