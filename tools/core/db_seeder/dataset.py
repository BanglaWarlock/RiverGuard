"""
Builds a complete, deterministic week of history for one scenario, in memory.

The same dataset feeds the database seeder AND the preview, so what you preview is what gets seeded.
Nothing here talks to MongoDB or MQTT.

Story it tells: every node is switched on for the first time (staggered over ~10 min), finds its
neighbours, learns routes gradually, gets a GPS fix some minutes later, and then reports at about
SPEED x the real rate. Links fade, a few bans are published (and later lifted) by the station, a few
nodes lose power and cold-start again. A node's reports reach the database only while it has a route
to the gateway, and a small fraction is lost on the way (so sequence numbers have gaps).
"""
import random
import datetime

from engine.mesh import Mesh, ROUND_SEC
from engine.sensors import Weather, FloodSensor, GpsModule
from engine.scenario import connected

REAL_INTERVAL_SEC = 300          # the hardware contract: a report at least every 5 minutes
CATEGORY_SPUR = "spur"


# ---- copied from the parser's database_helper so the seeded change log has the identical shape ----
def _route_map(routes):
    out = {}
    for r in routes or []:
        if isinstance(r, dict) and isinstance(r.get("d"), str):
            out[r["d"]] = {"n": r.get("n"), "h": r.get("h"), "p": r.get("p")}
    return out


def build_route_change(node_id, seq, new_routes, prev_routes, now):
    new_map = _route_map(new_routes)
    if prev_routes is None:
        kind, added, removed, rerouted = "baseline", sorted(new_map), [], []
    else:
        old_map = _route_map(prev_routes)
        added = sorted(set(new_map) - set(old_map))
        removed = sorted(set(old_map) - set(new_map))
        rerouted = [{"d": d, "from": old_map[d], "to": new_map[d]}
                    for d in sorted(set(new_map) & set(old_map)) if new_map[d] != old_map[d]]
        if not (added or removed or rerouted):
            return None
        kind = "change"
    return {"node_id": node_id, "timestamp": now, "s": seq, "kind": kind,
            "map": [{"d": d, **new_map[d]} for d in sorted(new_map)],
            "added": added, "removed": removed, "rerouted": rerouted}


def _plan_faults(scenario, rng, span):
    """Ban episodes: [{start, end, edges, reason}] in seconds from the start of history."""
    roles = {n["id"]: n["role"] for n in scenario["nodes"]}
    cands = [[l["a"], l["b"]] for l in scenario["links"]
             if roles[l["a"]] != CATEGORY_SPUR and roles[l["b"]] != CATEGORY_SPUR]
    reasons = ["link quality degraded", "interference on this link", "operator maintenance", "forced re-route test"]
    out, t = [], 4 * 3600.0
    while True:
        t += rng.uniform(8, 20) * 3600
        if t > span - 7 * 3600:
            break
        for _ in range(10):
            edges = rng.sample(cands, 1 if rng.random() < 0.7 else min(2, len(cands)))
            if connected(scenario, edges):
                out.append({"start": t, "end": t + rng.uniform(1, 6) * 3600, "edges": edges,
                            "reason": rng.choice(reasons)})
                break
    return out


def _plan_link_events(scenario, rng, span, storms):
    """Physical link changes (not policy): cuts, rain fades during storms, links that get better."""
    roles = {n["id"]: n["role"] for n in scenario["nodes"]}
    links = scenario["links"]
    inner = [l for l in links if roles[l["a"]] != CATEGORY_SPUR and roles[l["b"]] != CATEGORY_SPUR]
    spur = [l for l in links if l not in inner]
    out = []

    def ev(kind, l, db, start, end, ramp=0, both=True):
        out.append({"kind": kind, "a": l["a"], "b": l["b"], "db": round(db, 1), "start": start, "end": end,
                    "ramp": ramp, "both": both})
    for _ in range(rng.randint(3, 5)):                       # abrupt cuts between two nodes
        t = rng.uniform(5 * 3600, span - 8 * 3600)
        ev("cut", rng.choice(inner), -40, t, t + rng.uniform(20 * 60, 6 * 3600), 0, rng.random() < 0.75)
    if spur and rng.random() < 0.7:                          # a spur node loses the centre for a while
        t = rng.uniform(5 * 3600, span - 4 * 3600)
        ev("cut", rng.choice(spur), -40, t, t + rng.uniform(15 * 60, 60 * 60))
    for start, dur, peak in storms:                          # heavy rain attenuates several links
        if peak >= 40:
            for l in rng.sample(inner, min(len(inner), rng.randint(3, 5))):
                ev("degrade", l, -rng.uniform(13, 22), max(0, start - 1800), min(span, start + dur + 1800), 1200)
    weakest = sorted(inner, key=lambda l: min(l["ab"]["rssi"], l["ba"]["rssi"]))[:4]
    for _ in range(2):                                       # a weak link gets much better for a while
        t = rng.uniform(6 * 3600, span - 20 * 3600)
        ev("boost", rng.choice(weakest), rng.uniform(6, 10), t, t + rng.uniform(6, 18) * 3600, 1800)
    return out


class Dataset:
    pass


def build_dataset(scenario, start, days=7, speed=2.0):
    seed = scenario["seed"]
    span = days * 86400
    mesh = Mesh(scenario, random.Random(seed * 7 + 1))
    s_rng, e_rng, m_rng = (random.Random(seed * 7 + k) for k in (2, 3, 4))
    ids = [n["id"] for n in scenario["nodes"]]
    pos = {n["id"]: (n["lat"], n["lng"]) for n in scenario["nodes"]}
    gw = scenario["gateway"]
    interval = REAL_INTERVAL_SEC / speed

    weather = Weather(s_rng, days)
    deal = FloodSensor.deal(s_rng, len(ids))
    sensors = {i: FloodSensor(s_rng, weather, deal[k]) for k, i in enumerate(ids)}
    gps = {i: GpsModule(s_rng, pos[i][0], pos[i][1], days) for i in ids}

    boot_at = {i: e_rng.uniform(0, 600) for i in ids}                      # first power-on, staggered
    reboots = []                                                           # {node, off, on}
    for _ in range(e_rng.randint(4, 7)):
        nid = e_rng.choice(ids)
        off = e_rng.uniform(3 * 3600, span - 4 * 3600)
        on = off + e_rng.uniform(300, 1500)
        if all(not (r["node"] == nid and abs(r["off"] - off) < 3600) for r in reboots):
            reboots.append({"node": nid, "off": off, "on": on})
    episodes = _plan_faults(scenario, e_rng, span)
    link_events = _plan_link_events(scenario, random.Random(seed * 7 + 5), span, weather.storms)
    for e in link_events:
        mesh.add_event(e["a"], e["b"], e["db"], e["start"], e["end"], e["ramp"], e["both"])

    # timeline of discrete events, by round
    ev = []
    for i in ids:
        ev.append((int(boot_at[i] / ROUND_SEC) + 1, "boot", i))
    for r in reboots:
        ev.append((int(r["off"] / ROUND_SEC), "off", r["node"]))
        ev.append((int(r["on"] / ROUND_SEC), "boot", r["node"]))
    seq = 0
    bl_docs = []
    for e in episodes:
        for when, edges, active, why in ((e["start"], e["edges"], True, e["reason"]),
                                         (e["end"], [], False, "recovered: " + e["reason"])):
            seq += 1
            ev.append((int(when / ROUND_SEC), "bl", (seq, edges, active, why)))
    ev.sort(key=lambda x: (x[0], x[1]))
    ev_i = 0

    boot_t = {i: None for i in ids}
    nxt = {i: {} for i in ids}
    first_boot_done = set()
    t0 = start
    msgs = []                                  # (timestamp, kind, node, payload)
    link_samples = []                          # hourly true RSSI per link, for the preview

    def stamp(t_off, hops):
        ts = t0 + datetime.timedelta(seconds=t_off + m_rng.uniform(0, ROUND_SEC) + 0.3 * hops)
        return ts.replace(microsecond=ts.microsecond // 1000 * 1000)      # MongoDB keeps milliseconds

    def deliver(nid, t_off):
        """Does this node's report reach MQTT? Returns the arrival timestamp or None."""
        if not mesh.has_route_to_gateway(nid):
            return None
        path = (nid,) if nid == gw else mesh.nodes[nid].table[gw].path
        hops = len(path) - 1
        if hops and m_rng.random() < 0.012 * hops:
            return None
        size = m_rng.randint(30, 60)
        mesh.nodes[path[0]].tx_packets += 1
        mesh.nodes[path[0]].tx_bytes += size
        for mid in path[1:-1]:
            n = mesh.nodes[mid]
            n.tx_packets += 1; n.rx_packets += 1; n.tx_bytes += size; n.rx_bytes += size
        if hops:
            g = mesh.nodes[path[-1]]
            g.rx_packets += 1; g.rx_bytes += size
        return stamp(t_off, hops)

    total_rounds = int(span / ROUND_SEC)
    for r in range(1, total_rounds + 1):
        t = r * ROUND_SEC
        while ev_i < len(ev) and ev[ev_i][0] <= r:
            _, kind, arg = ev[ev_i]
            ev_i += 1
            if kind == "boot":
                mesh.boot(arg)
                boot_t[arg] = t
                if arg in first_boot_done:
                    gps[arg].reboot(t)
                first_boot_done.add(arg)
                nxt[arg] = {"tel": t + m_rng.uniform(20, 90), "flood": t + m_rng.uniform(20, 120),
                            "route": t + m_rng.uniform(40, 150)}
            elif kind == "off":
                mesh.power_off(arg)
                boot_t[arg] = None
            else:
                sq, edges, active, reason = arg
                bl_docs.append({"network": scenario["network"], "v": 1, "sequence": sq, "edges": edges,
                                "timestamp": stamp(t, 0), "active": active, "reason": reason})
                mesh.apply_blacklist(edges)
        mesh.step(t)
        if r % 120 == 0:                                                   # hourly link-quality sample
            link_samples.append((t, {f"{l['a']}|{l['b']}": round(mesh.true_rssi(l["a"], l["b"], t), 1)
                                     for l in scenario["links"]}))
        for nid in ids:
            node = mesh.nodes[nid]
            if not node.up:
                continue
            up_s = t - boot_t[nid]
            sched = nxt[nid]
            if t >= sched["tel"]:
                sched["tel"] += interval * m_rng.uniform(0.92, 1.08)
                node.tel_seq += 1
                payload = {"node": nid, "uptime_minute": int(up_s // 60), "sequence": node.tel_seq,
                           "tx_packets": node.tx_packets, "rx_packets": node.rx_packets,
                           "tx_bytes": node.tx_bytes, "rx_bytes": node.rx_bytes,
                           "sf": mesh.spreading_factor(nid)}
                ts = deliver(nid, t)
                if ts:
                    msgs.append((ts, "telemetry", nid, payload))
            if t >= sched["flood"]:
                sched["flood"] += interval * m_rng.uniform(0.92, 1.08)
                node.flood_seq += 1
                lat, lng = gps[nid].read(t)
                payload = {"node": nid, "sequence": node.flood_seq, **sensors[nid].sample(t), "lat": lat, "lng": lng}
                ts = deliver(nid, t)
                if ts:
                    msgs.append((ts, "flood", nid, payload))
            if t >= sched["route"]:
                sched["route"] += interval * m_rng.uniform(0.92, 1.08)
                payload = mesh.route_payload(nid, up_s * 1000)
                ts = deliver(nid, t)
                if ts:
                    msgs.append((ts, "route", nid, payload))

    msgs.sort(key=lambda m: m[0])
    return _assemble(scenario, start, days, speed, msgs, bl_docs, sensors, reboots, episodes,
                     boot_at, gps, link_samples, weather, link_events)


def _assemble(scenario, start, days, speed, msgs, bl_docs, sensors, reboots, episodes, boot_at, gps, link_samples, weather, link_events):
    ds = Dataset()
    ds.scenario, ds.start, ds.days, ds.speed = scenario, start, days, speed
    ds.end = start + datetime.timedelta(days=days)
    ds.telemetry, ds.flood, ds.routes, ds.changes = [], [], [], []
    ds.messages = msgs
    ds.blacklists = [{k: v for k, v in b.items() if k not in ("active", "reason")} for b in bl_docs]
    ds.blacklist_meta = [{"sequence": b["sequence"], "active": b["active"], "reason": b["reason"],
                          "timestamp": b["timestamp"], "edges": b["edges"]} for b in bl_docs]
    nodes = {}
    for ts, kind, nid, p in msgs:
        hist = {k: v for k, v in p.items() if k != "node"}
        hist.update(node_id=nid, timestamp=ts)
        doc = nodes.setdefault(nid, {"node_id": nid, "first_seen": ts, "is_seeded": True})
        doc["last_seen"] = ts
        if kind == "telemetry":
            ds.telemetry.append(hist)
            doc.update(telemetry_seq=p["sequence"], uptime_minute=p["uptime_minute"], sf=p["sf"],
                       tx_packets=p["tx_packets"], rx_packets=p["rx_packets"],
                       tx_bytes=p["tx_bytes"], rx_bytes=p["rx_bytes"])
        elif kind == "flood":
            ds.flood.append(hist)
            has_fix = not (p["lat"] == 0 and p["lng"] == 0)
            doc["flood"] = {"sequence": p["sequence"], "wl_mm": p["wl_mm"], "rain_mmph": p["rain_mmph"],
                            "temp_c": p["temp_c"], "hum_pct": p["hum_pct"], "gps_fix": has_fix, "at": ts}
            if has_fix:
                doc["location"] = {"lat": p["lat"], "lng": p["lng"], "at": ts}
        else:
            ds.routes.append(hist)
            first_hop = next((r for r in p["r"] if r.get("ri") is not None), None)
            prev = doc.get("routes_latest", {}).get("r")
            change = build_route_change(nid, p["s"], p["r"], prev, ts)
            if change:
                ds.changes.append(change)
            doc.update(topology_seq=p["s"], link_count=len(p["r"]),
                       first_hop_rssi=first_hop["ri"] if first_hop else None,
                       first_hop_snr=first_hop["sn"] if first_hop else None,
                       routes_latest={"s": p["s"], "g": p["g"], "r": p["r"], "at": ts})
    ds.nodes = [nodes[k] for k in sorted(nodes)]
    ds.profiles = {k: v.profile for k, v in sensors.items()}
    ds.reboots, ds.episodes, ds.boot_at = reboots, episodes, boot_at
    ds.gps_dropouts = {k: g.dropouts for k, g in gps.items()}
    ds.storms = weather.storms
    ds.link_events = link_events
    ds.link_samples = link_samples
    ds.counts = {"telemetry": len(ds.telemetry), "flood_readings": len(ds.flood),
                 "route_reports": len(ds.routes), "route_changes": len(ds.changes),
                 "blacklists": len(ds.blacklists), "nodes": len(ds.nodes)}
    return ds
