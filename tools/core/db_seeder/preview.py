"""
Self-contained HTML preview of a seeded week. No CDN, no network: charts are drawn by hand in SVG.
Built from the same in-memory dataset the seeder writes, so it shows exactly what the database will hold.
"""
import collections
import datetime
import json
import os
import statistics

TEMPLATE = os.path.join(os.path.dirname(__file__), "preview_template.html")
STEP = 2            # keep every 2nd flood/telemetry sample in the preview (full data stays in the database)


def _rel(ds, ts):
    return int((ts - ds.start).total_seconds())


def build_payload(ds):
    sc = ds.scenario
    ids = [n["id"] for n in sc["nodes"]]
    ix = {k: i for i, k in enumerate(ids)}
    span = int(ds.days * 86400)
    interval = 300 / ds.speed

    flood = {i: {"t": [], "wl": [], "rain": [], "temp": [], "hum": [], "gps": []} for i in range(len(ids))}
    for k, f in enumerate(ds.flood):
        i = ix[f["node_id"]]
        flood[i]["_n"] = flood[i].get("_n", 0) + 1
        if flood[i]["_n"] % STEP:
            continue
        s = flood[i]
        s["t"].append(_rel(ds, f["timestamp"])); s["wl"].append(f["wl_mm"]); s["rain"].append(f["rain_mmph"])
        s["temp"].append(f["temp_c"]); s["hum"].append(f["hum_pct"]); s["gps"].append(0 if (f["lat"] == 0 and f["lng"] == 0) else 1)
    for s in flood.values():
        s.pop("_n", None)

    tel = {i: {"t": [], "tx": [], "rx": [], "up": [], "sf": []} for i in range(len(ids))}
    for t_ in ds.telemetry:
        s = tel[ix[t_["node_id"]]]
        s["t"].append(_rel(ds, t_["timestamp"])); s["tx"].append(t_["tx_packets"]); s["rx"].append(t_["rx_packets"])
        s["up"].append(t_["uptime_minute"]); s["sf"].append(t_["sf"])
    for s in tel.values():     # keep every STEP-th point but never drop a counter reset
        keep = [j for j in range(len(s["t"])) if j % STEP == 0 or (j and s["up"][j] < s["up"][j - 1])]
        for k in s:
            s[k] = [s[k][j] for j in keep]

    # first-hop link quality each node reported for its direct neighbours (route entries with h == 1)
    lq = {i: {} for i in range(len(ids))}
    seen = collections.Counter()
    for rr in ds.routes:
        i = ix[rr["node_id"]]
        seen[i] += 1
        if seen[i] % 4:
            continue
        t = _rel(ds, rr["timestamp"])
        for e in rr["r"]:
            if e.get("h") == 1 and e.get("ri") is not None:
                q = lq[i].setdefault(ix[e["d"]], {"t": [], "ri": [], "sn": []})
                q["t"].append(t); q["ri"].append(e["ri"]); q["sn"].append(e["sn"])

    changes = {i: [] for i in range(len(ids))}
    for c in ds.changes:
        i = ix[c["node_id"]]
        pi = lambda p: [ix[x] for x in p.split(">")] if p else []
        changes[i].append({
            "t": _rel(ds, c["timestamp"]), "k": 0 if c["kind"] == "baseline" else 1,
            "m": [[ix[m["d"]], ix[m["n"]], m["h"], pi(m["p"])] for m in c["map"]],
            "a": [ix[d] for d in c["added"]], "r": [ix[d] for d in c["removed"]],
            "x": [[ix[r["d"]], pi(r["from"]["p"]), pi(r["to"]["p"])] for r in c["rerouted"]],
        })

    # GPS-lost spans from the flood stream (full resolution), and first delivered messages
    gps_spans = {i: [] for i in range(len(ids))}
    first_fix, opened = {}, set()
    for f in ds.flood:
        i = ix[f["node_id"]]
        has = not (f["lat"] == 0 and f["lng"] == 0)
        t = _rel(ds, f["timestamp"])
        if has and i not in first_fix:
            first_fix[i] = t
        if not has:
            if i in opened:
                gps_spans[i][-1][1] = t
            else:
                opened.add(i)
                gps_spans[i].append([t, t])
        elif i in opened:
            gps_spans[i][-1][1] = t
            opened.discard(i)

    summary = []
    for i, nid in enumerate(ids):
        fl = [f for f in ds.flood if f["node_id"] == nid]
        wl = [f["wl_mm"] for f in fl]
        peak = max(fl, key=lambda f: f["wl_mm"])
        rain_total = sum(f["rain_mmph"] for f in fl) * interval / 3600
        nochange = [c for c in changes[i] if c["k"] == 1]
        full = next((c["t"] for c in changes[i] if len(c["m"]) >= len(ids) - 1), None)
        nofix_min = sum(b - a for a, b in gps_spans[i]) / 60
        first_msg = min((_rel(ds, m[0]) for m in ds.messages if m[2] == nid), default=None)
        summary.append({
            "profile": ds.profiles[nid], "boot": int(ds.boot_at[nid]), "first_msg": first_msg,
            "first_fix": first_fix.get(i), "full_table": full, "changes": len(nochange),
            "reboots": sum(1 for r in ds.reboots if r["node"] == nid),
            "nofix_min": round(nofix_min), "wl_min": min(wl), "wl_max": peak["wl_mm"], "wl_avg": round(statistics.mean(wl)),
            "wl_peak_t": _rel(ds, peak["timestamp"]), "rain_mm": round(rain_total, 1),
            "msgs": sum(1 for m in ds.messages if m[2] == nid),
        })

    links = [{"a": ix[l["a"]], "b": ix[l["b"]], "d": l["distance_m"]} for l in sc["links"]]
    lk_names = [f"{l['a']}|{l['b']}" for l in sc["links"]]
    return {
        "meta": {"name": sc["name"], "network": sc["network"], "gateway": ix[sc["gateway"]], "seed": sc["seed"],
                 "start_ms": int(ds.start.replace(tzinfo=datetime.timezone.utc).timestamp() * 1000),
                 "span": span, "speed": ds.speed, "interval": interval, "center": sc["center"],
                 "counts": ds.counts, "centre_id": ix[sc["groups"]["centre"]]},
        "nodes": [{"id": n["id"], "role": n["role"], "lat": n["lat"], "lng": n["lng"]} for n in sc["nodes"]],
        "links": links,
        "flood": [flood[i] for i in range(len(ids))],
        "tel": [tel[i] for i in range(len(ids))],
        "lq": [[{"n": n, **q} for n, q in sorted(lq[i].items())] for i in range(len(ids))],
        "changes": [changes[i] for i in range(len(ids))],
        "gps": [gps_spans[i] for i in range(len(ids))],
        "episodes": [{"s": int(e["start"]), "e": int(e["end"]), "edges": [[ix[a], ix[b]] for a, b in e["edges"]],
                      "reason": e["reason"]} for e in ds.episodes],
        "blacklists": [{"seq": b["sequence"], "t": _rel(ds, b["timestamp"]), "active": b["active"], "reason": b["reason"],
                        "edges": [[ix[a], ix[b]] for a, b in b["edges"]]} for b in ds.blacklist_meta],
        "linkev": [{"a": ix[e["a"]], "b": ix[e["b"]], "k": e["kind"], "db": e["db"], "s": int(e["start"]),
                    "e": int(e["end"]), "both": e["both"]} for e in ds.link_events],
        "reboots": [{"n": ix[r["node"]], "off": int(r["off"]), "on": int(r["on"])} for r in ds.reboots],
        "storms": [[int(a), int(a + b), round(c)] for a, b, c in ds.storms],
        "linkq": {"t": [t for t, _ in ds.link_samples],
                  "v": [[row[k] for _, row in ds.link_samples] for k in lk_names]},
        "summary": summary,
    }


def write_preview(ds, out_path):
    with open(TEMPLATE, encoding="utf-8") as f:
        html = f.read()
    payload = json.dumps(build_payload(ds), separators=(",", ":"))
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(html.replace("__DATA__", payload))
    print(f"[preview] wrote {out_path} ({os.path.getsize(out_path) / 1e6:.1f} MB)")
