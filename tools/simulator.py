"""
RiverGuard Live MQTT Simulator
Picks up where seed_db.py left off (reading scenario.json's
simulator_handoff counters/sequences) and publishes live MQTT messages
for every node at a configurable fast cadence (default: every 3s)
so the live stream and network graph update in real time.
"""

import json
import os
import random
import signal
import threading
import time
import paho.mqtt.client as mqtt

from scenario_builder import (
    RSSI_MIN,
    RSSI_MAX,
    SNR_MIN,
    SNR_MAX,
    cost_from,
    dijkstra,
    load_scenario,
)

MQTT_BROKER = os.getenv("MQTT_BROKER", "riverguard-eclipse")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))

stop_event = threading.Event()


def _handle_sig(signum, frame):
    stop_event.set()


signal.signal(signal.SIGINT, _handle_sig)
signal.signal(signal.SIGTERM, _handle_sig)


def _make_client():
    try:
        return mqtt.Client(mqtt.CallbackAPIVersion.VERSION1)
    except AttributeError:
        return mqtt.Client()


def _live_route_table(node_id: str, links: list, banned_edges: set) -> list:
    """Recompute Dijkstra routes with small live RSSI/SNR fluctuations."""
    adj = {}
    for link in links:
        if frozenset((link["a"], link["b"])) in banned_edges:
            continue
        for src, dst, base in (
            (link["a"], link["b"], link["ab"]),
            (link["b"], link["a"], link["ba"]),
        ):
            ri = round(max(RSSI_MIN, min(RSSI_MAX, base["rssi"] + random.gauss(0, 1.5))), 1)
            sn = round(max(SNR_MIN, min(SNR_MAX, base["snr"] + random.gauss(0, 0.4))), 1)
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


def run_simulator(interval_sec: float = 3.0):
    scenario = load_scenario()
    nodes = scenario["nodes"]
    links = scenario["links"]
    handoff = scenario.get("simulator_handoff", {})

    # Determine latest blacklist from scenario timeline
    timeline = scenario.get("blacklist_timeline", [])
    latest_bl = max(timeline, key=lambda x: x["sequence"]) if timeline else None
    banned = {frozenset(e) for e in (latest_bl["edges"] if latest_bl else [])}

    # Initialize node counters from handoff (or sensible defaults if unseeded)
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

    print(f"[sim] Connected to MQTT {MQTT_BROKER}:{MQTT_PORT}")
    print(f"[sim] Simulating {len(nodes)} nodes ({nodes[0]}..{nodes[-1]}) every {interval_sec}s.")
    print("[sim] Press Ctrl+C to stop.")

    tick = 0
    try:
        while not stop_event.is_set():
            # Stagger publishes slightly across nodes so the UI stream looks natural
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

                # 1. Publish Telemetry (QoS 1)
                tel_payload = {
                    "node": nid,
                    "uptime_minute": st["uptime_minute"],
                    "sequence": st["telemetry_seq"],
                    "tx_packets": st["tx_packets"],
                    "rx_packets": st["rx_packets"],
                    "tx_bytes": st["tx_bytes"],
                    "rx_bytes": st["rx_bytes"],
                    "sf": st["sf"],
                }
                client.publish(f"mesh/{nid}/telemetry", json.dumps(tel_payload), qos=1)

                # 2. Publish Route Report (QoS 0)
                route_payload = {
                    "s": st["topology_seq"],
                    "g": st["uptime_minute"] * 60000,
                    "r": _live_route_table(nid, links, banned),
                }
                client.publish(f"mesh/route/{nid}", json.dumps(route_payload), qos=0)

                time.sleep(min(0.15, interval_sec / max(len(nodes), 1)))

            tick += 1
            if tick % 5 == 0:
                print(f"[sim] Heartbeat: {tick} cycles published across {len(nodes)} nodes.")

            remaining = max(0.2, interval_sec - 0.15 * len(nodes))
            stop_event.wait(remaining)
    finally:
        client.loop_stop()
        client.disconnect()
        print("[sim] Stopped cleanly.")