"""
RiverGuard Generative Live MQTT Simulator
Continues seamlessly from scenario.json's simulator_handoff counters and streams
live telemetry, dynamic route reports, and generative multi-link blacklist events over MQTT.
"""

import json
import math
import os
import random
import signal
import threading
import time
import paho.mqtt.client as mqtt

from db_seeder.scenario_builder import (
    RSSI_MAX,
    RSSI_MIN,
    SNR_MAX,
    SNR_MIN,
    cost_from,
    dijkstra,
    load_scenario,
)

MQTT_BROKER = os.getenv("MQTT_BROKER", "riverguard-eclipse")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))
BLACKLIST_TOPIC = os.getenv("MQTT_BLACKLIST_TOPIC", "mesh/control/blacklist")

MAX_CONCURRENT_BANS = int(os.getenv("SIM_MAX_BANS", "3"))
FAULT_SPAWN_CHANCE = float(os.getenv("SIM_FAULT_CHANCE", "0.45"))

stop_event = threading.Event()


def _handle_sig(signum, frame):
    stop_event.set()


signal.signal(signal.SIGINT, _handle_sig)
signal.signal(signal.SIGTERM, _handle_sig)


def _make_client():
    try:
        # both files: replace the try/except client factory with
        return mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    except AttributeError:
        return mqtt.Client()


def _candidate_pairs(links: list) -> list[frozenset]:
    seen = []
    for link in links:
        pair = frozenset((link["a"], link["b"]))
        if len(pair) == 2 and pair not in seen:
            seen.append(pair)
    return seen


def _live_route_table(
    node_id: str,
    links: list,
    ban_ttl: dict[frozenset, int],
    fading_edges: dict[frozenset, float],
    tick: int,
) -> list:
    adj = {}
    for idx, link in enumerate(links):
        pair = frozenset((link["a"], link["b"]))
        if pair in ban_ttl:
            continue

        wave = math.sin(tick * 0.7 + idx * 1.3) * 7.0 + math.cos(tick * 0.35 - idx) * 3.5
        fade_dbm = fading_edges.get(pair, 0.0)
        fade_snr = fade_dbm * 0.32

        for src, dst, base in (
            (link["a"], link["b"], link["ab"]),
            (link["b"], link["a"], link["ba"]),
        ):
            raw_ri = base["rssi"] + wave - fade_dbm + random.gauss(0, 2.5)
            raw_sn = base["snr"] + (wave * 0.35) - fade_snr + random.gauss(0, 0.8)
            ri = round(max(RSSI_MIN, min(RSSI_MAX, raw_ri)), 1)
            sn = round(max(SNR_MIN, min(SNR_MAX, raw_sn)), 1)
            adj.setdefault(src, []).append((dst, cost_from(ri, sn), ri, sn))

    routes = dijkstra(adj, node_id)
    table = []
    for dest in sorted(routes.keys()):
        info = routes[dest]
        fh = info["next_hop"]
        edge = next((e for e in adj.get(node_id, []) if e[0] == fh), None)
        table.append({
            "d": dest,
            "n": fh,
            "h": info["hops"],
            "c": info["cost"],
            "l": edge[1] if edge else None,
            "ri": edge[2] if edge else None,
            "sn": edge[3] if edge else None,
            "p": ">".join(info["path"]),
            "a": random.randint(100, 1800),
            "q": random.randint(10, 40),
        })
    return table


def _publish_blacklist(client, ban_ttl: dict[frozenset, int], reason: str, seq: int):
    edges_list = [sorted(list(pair)) for pair in sorted(ban_ttl.keys(), key=lambda p: sorted(list(p)))]
    payload = {
        "v": 1,
        "active": len(edges_list) > 0,
        "edges": edges_list,
        "sequence": seq,
        "reason": reason,
    }
    client.publish(BLACKLIST_TOPIC, json.dumps(payload), qos=0, retain=True)


def _step_generative_faults(
    tick: int,
    candidates: list[frozenset],
    base_banned: set[frozenset],
    ban_ttl: dict[frozenset, int],
) -> tuple[bool, str]:
    """Decrement active ban TTLs, expire old bans, and generatively spawn 1..3 new link faults."""
    changed = False
    reasons = []

    # 1. Tick down temporary bans
    expired = []
    for pair, ttl in list(ban_ttl.items()):
        if pair in base_banned:
            continue
        next_ttl = ttl - 1
        if next_ttl <= 0:
            expired.append(pair)
        else:
            ban_ttl[pair] = next_ttl

    if expired:
        changed = True
        for pair in expired:
            del ban_ttl[pair]
            a, b = sorted(pair)
            reasons.append(f"recovered {a}<->{b}")

    # 2. Generatively inject 1..3 new faults when below cap
    available = [p for p in candidates if p not in ban_ttl and p not in base_banned]
    if available and len(ban_ttl) < MAX_CONCURRENT_BANS and random.random() < FAULT_SPAWN_CHANCE:
        spawn_count = min(len(available), MAX_CONCURRENT_BANS - len(ban_ttl), random.randint(1, 3))
        picked = random.sample(available, k=spawn_count)
        for pair in picked:
            ban_ttl[pair] = random.randint(3, 7)
            a, b = sorted(pair)
            reasons.append(f"banned {a}<->{b} (ttl={ban_ttl[pair]})")
        changed = True

    summary = f"Tick {tick}: " + (", ".join(reasons) if reasons else "nominal")
    return changed, summary


def run_simulator(interval_sec: float = 3.0):
    scenario = load_scenario()
    nodes = scenario["nodes"]
    links = scenario["links"]
    gateway = scenario.get("gateway")
    handoff = scenario.get("simulator_handoff", {})

    timeline = scenario.get("blacklist_timeline", [])
    latest_bl = max(timeline, key=lambda x: x["sequence"]) if timeline else None
    base_banned = {frozenset(e) for e in (latest_bl["edges"] if latest_bl else [])}
    bl_seq = latest_bl["sequence"] if latest_bl else 1

    # Map active banned edge -> remaining ticks
    ban_ttl: dict[frozenset, int] = {pair: 999999 for pair in base_banned}
    candidates = _candidate_pairs(links)

    counters = {}
    for nid in nodes:
        h = handoff.get(nid, {})
        counters[nid] = {
            "telemetry_seq": h.get("telemetry_seq", 0),
            "topology_seq": h.get("topology_seq", 0),
            "uptime_minute": h.get("uptime_minute", 10),
            "tx_packets": h.get("tx_packets", 20),
            "rx_packets": h.get("rx_packets", 18),
            "tx_bytes": h.get("tx_bytes", 800),
            "rx_bytes": h.get("rx_bytes", 720),
            "sf": h.get("sf", 7),
        }

    client = _make_client()
    client.connect(MQTT_BROKER, MQTT_PORT, 60)
    client.loop_start()

    print(f"[sim] Connected to MQTT {MQTT_BROKER}:{MQTT_PORT} (Gateway: {gateway})")
    print(f"[sim] Generative mode across {len(nodes)} nodes, {len(candidates)} links (max bans={MAX_CONCURRENT_BANS}).")

    tick = 0
    try:
        while not stop_event.is_set():
            bl_changed, summary = _step_generative_faults(tick, candidates, base_banned, ban_ttl)
            if bl_changed:
                bl_seq += 1
                _publish_blacklist(client, ban_ttl, reason=summary, seq=bl_seq)
                print(f"[sim] {summary} (active_bans={len(ban_ttl)}, seq={bl_seq})")

            # Apply heavy fade on banned links and partial fade on links touching affected nodes
            affected_nodes = set()
            fading_edges: dict[frozenset, float] = {}
            for pair in ban_ttl:
                fading_edges[pair] = 28.0
                affected_nodes.update(pair)

            for link in links:
                pair = frozenset((link["a"], link["b"]))
                if pair not in fading_edges and (link["a"] in affected_nodes or link["b"] in affected_nodes):
                    if random.random() < 0.5:
                        fading_edges[pair] = random.uniform(8.0, 16.0)

            for nid in nodes:
                if stop_event.is_set():
                    break
                st = counters[nid]
                st["telemetry_seq"] += 1
                st["topology_seq"] += 1
                st["uptime_minute"] += 1
                sent = random.randint(2, 6)
                st["tx_packets"] += sent
                st["rx_packets"] += sent
                st["tx_bytes"] += sent * 42
                st["rx_bytes"] += sent * 42

                route_rows = _live_route_table(nid, links, ban_ttl, fading_edges, tick)
                first_row = route_rows[0] if route_rows else {}

                client.publish(f"mesh/{nid}/telemetry", json.dumps({
                    "node": nid,
                    "uptime_minute": st["uptime_minute"],
                    "sequence": st["telemetry_seq"],
                    "tx_packets": st["tx_packets"],
                    "rx_packets": st["rx_packets"],
                    "tx_bytes": st["tx_bytes"],
                    "rx_bytes": st["rx_bytes"],
                    "sf": 10 if nid in affected_nodes else st["sf"],
                    "first_hop_rssi": first_row.get("ri"),
                    "first_hop_snr": first_row.get("sn"),
                }), qos=1)

                client.publish(f"mesh/route/{nid}", json.dumps({
                    "s": st["topology_seq"],
                    "g": st["uptime_minute"] * 60000,
                    "r": route_rows,
                }), qos=0)

                time.sleep(min(0.15, interval_sec / max(len(nodes), 1)))

            tick += 1
            if tick % 5 == 0:
                active_names = [f"{a}-{b}({ttl})" for pair, ttl in ban_ttl.items() for a, b in [sorted(pair)]]
                print(f"[sim] Heartbeat tick={tick}: bans={active_names or 'none'}")

            remaining = max(0.2, interval_sec - 0.15 * len(nodes))
            stop_event.wait(remaining)
    finally:
        client.loop_stop()
        client.disconnect()
        print("[sim] Stopped cleanly.")


if __name__ == "__main__":
    run_simulator()