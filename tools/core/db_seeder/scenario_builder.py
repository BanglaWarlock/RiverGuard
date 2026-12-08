"""
RiverGuard Scenario Builder
Generates an 11-node river mesh topology (Batu Kitang river bend):
  - Spur wing: NODE-01 .. NODE-05 connect individually to NODE-X
  - Bridge:    NODE-X joins the spur wing to the dense mesh wing
  - Mesh wing: NODE-06 .. NODE-10 + NODE-X are interconnected
  - Gateway:   1 node is randomly elected per generation as the LoRa->MQTT bridge
"""

import datetime
import heapq
import json
import os
import random

DATA_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "data"))
SCENARIO_FILE = os.path.join(DATA_DIR, "scenario.json")
PREVIEW_FILE = os.path.join(DATA_DIR, "scenario_preview.html")

# Sungai Sarawak Kiri (Batu Kitang bend, distinct from Swinburne campus coordinates)
CENTER_LAT = 1.4460
CENTER_LNG = 110.2840

RSSI_MIN, RSSI_MAX = -105.0, -48.0
SNR_MIN, SNR_MAX = 2.0, 12.0


def cost_from(rssi: float, snr: float) -> float:
    """Unified link cost formula (lower = stronger link)."""
    rssi_norm = max(0.0, min(1.0, (rssi - RSSI_MIN) / (RSSI_MAX - RSSI_MIN)))
    snr_norm = max(0.0, min(1.0, (snr - SNR_MIN) / (SNR_MAX - SNR_MIN)))
    goodness = (rssi_norm + snr_norm) / 2.0
    return round(10.0 * (1.0 - goodness), 1)


def _node_coordinates() -> dict:
    coords = {
        "NODE-X": {"lat": CENTER_LAT, "lng": CENTER_LNG, "role": "bridge"},
    }
    spur_offsets = [
        (-0.0065, -0.0080),
        (-0.0030, -0.0110),
        (0.0010, -0.0120),
        (0.0045, -0.0105),
        (0.0075, -0.0075),
    ]
    for idx, (dlat, dlng) in enumerate(spur_offsets, start=1):
        coords[f"NODE-{idx:02d}"] = {
            "lat": round(CENTER_LAT + dlat, 6),
            "lng": round(CENTER_LNG + dlng, 6),
            "role": "spur",
        }

    mesh_offsets = [
        (0.0015, 0.0135),   # NODE-06 (weak direct link to NODE-X -> forces multi-hop detour)
        (0.0060, 0.0065),   # NODE-07
        (-0.0045, 0.0045),  # NODE-08
        (-0.0035, 0.0095),  # NODE-09
        (0.0055, 0.0115),   # NODE-10
    ]
    for idx, (dlat, dlng) in enumerate(mesh_offsets, start=6):
        coords[f"NODE-{idx:02d}"] = {
            "lat": round(CENTER_LAT + dlat, 6),
            "lng": round(CENTER_LNG + dlng, 6),
            "role": "mesh",
        }
    return coords


def _build_links() -> list:
    raw_specs = [
        # Spur wing: NODE-01..05 connect ONLY to NODE-X
        ("NODE-01", "NODE-X", -68.0, 9.5),
        ("NODE-02", "NODE-X", -72.0, 8.8),
        ("NODE-03", "NODE-X", -76.0, 7.9),
        ("NODE-04", "NODE-X", -70.0, 9.1),
        ("NODE-05", "NODE-X", -81.0, 6.8),

        # Bridge <-> Mesh wing (weak direct NODE-X <-> NODE-06 encourages relay via NODE-08/09)
        ("NODE-X", "NODE-06", -95.0, 3.2),
        ("NODE-X", "NODE-07", -71.0, 8.5),
        ("NODE-X", "NODE-08", -61.0, 10.8),
        ("NODE-X", "NODE-10", -84.0, 6.0),

        # Interconnected mesh wing (NODE-06 .. NODE-10)
        ("NODE-08", "NODE-09", -60.0, 11.0),
        ("NODE-09", "NODE-06", -62.0, 10.5),
        ("NODE-07", "NODE-10", -65.0, 9.8),
        ("NODE-10", "NODE-06", -67.0, 9.2),
        ("NODE-07", "NODE-08", -74.0, 8.0),
        ("NODE-07", "NODE-09", -78.0, 7.2),
        ("NODE-08", "NODE-10", -75.0, 7.8),
        ("NODE-09", "NODE-10", -69.0, 8.9),
        ("NODE-06", "NODE-07", -86.0, 5.5),
        ("NODE-06", "NODE-08", -89.0, 4.8),
    ]

    links = []
    for a, b, rssi, snr in raw_specs:
        rssi_ab = round(rssi, 1)
        snr_ab = round(snr, 1)
        rssi_ba = round(max(RSSI_MIN, min(RSSI_MAX, rssi + random.uniform(-1.5, 1.5))), 1)
        snr_ba = round(max(SNR_MIN, min(SNR_MAX, snr + random.uniform(-0.4, 0.4))), 1)
        links.append({
            "a": a,
            "b": b,
            "ab": {"rssi": rssi_ab, "snr": snr_ab, "cost": cost_from(rssi_ab, snr_ab)},
            "ba": {"rssi": rssi_ba, "snr": snr_ba, "cost": cost_from(rssi_ba, snr_ba)},
        })
    return links


def build_adjacency(links: list, banned_edges=None) -> dict:
    banned = {frozenset(e) for e in (banned_edges or [])}
    adj = {}
    for link in links:
        if frozenset((link["a"], link["b"])) in banned:
            continue
        adj.setdefault(link["a"], []).append(
            (link["b"], link["ab"]["cost"], link["ab"]["rssi"], link["ab"]["snr"])
        )
        adj.setdefault(link["b"], []).append(
            (link["a"], link["ba"]["cost"], link["ba"]["rssi"], link["ba"]["snr"])
        )
    return adj


def dijkstra(adj: dict, source: str) -> dict:
    dist = {source: 0.0}
    prev = {}
    visited = set()
    pq = [(0.0, source)]

    while pq:
        d, u = heapq.heappop(pq)
        if u in visited:
            continue
        visited.add(u)
        for v, cost, _, _ in adj.get(u, []):
            nd = round(d + cost, 3)
            if v not in dist or nd < dist[v]:
                dist[v] = nd
                prev[v] = u
                heapq.heappush(pq, (nd, v))

    routes = {}
    for dest, total_cost in dist.items():
        if dest == source:
            continue
        path = [dest]
        cur = dest
        while cur in prev:
            cur = prev[cur]
            path.insert(0, cur)
        routes[dest] = {
            "next_hop": path[1],
            "hops": len(path) - 1,
            "cost": round(total_cost, 1),
            "path": path,
        }
    return routes


def build_decision_explanations(links: list, adj: dict, gateway_node: str) -> dict:
    direct_lookup = {}
    for l in links:
        direct_lookup[(l["a"], l["b"])] = l["ab"]
        direct_lookup[(l["b"], l["a"])] = l["ba"]

    all_nodes = sorted(adj.keys())
    gateway_uplinks = []
    detours = []

    for src in all_nodes:
        routes = dijkstra(adj, src)

        if src != gateway_node and gateway_node in routes:
            gw_info = routes[gateway_node]
            direct_gw = direct_lookup.get((src, gateway_node))
            if gw_info["hops"] == 1:
                note = f"Direct 1-hop link to gateway {gateway_node} (cost {gw_info['cost']})."
            elif direct_gw:
                note = (
                    f"Direct link to {gateway_node} is weak (RSSI {direct_gw['rssi']} dBm, "
                    f"cost {direct_gw['cost']}); uplinks via {'>'.join(gw_info['path'])} "
                    f"({gw_info['hops']} hops, cost {gw_info['cost']})."
                )
            else:
                note = (
                    f"No direct RF link to {gateway_node}; uplinks via "
                    f"{'>'.join(gw_info['path'])} ({gw_info['hops']} hops, cost {gw_info['cost']})."
                )
            gateway_uplinks.append({
                "node": src,
                "gateway": gateway_node,
                "uplink_path": ">".join(gw_info["path"]),
                "next_hop": gw_info["next_hop"],
                "hops": gw_info["hops"],
                "total_cost": gw_info["cost"],
                "reason": note,
            })

        for dst, info in sorted(routes.items()):
            if info["hops"] <= 1:
                continue
            direct = direct_lookup.get((src, dst))
            if direct:
                detours.append({
                    "source": src,
                    "destination": dst,
                    "chosen_path": ">".join(info["path"]),
                    "hops": info["hops"],
                    "total_cost": info["cost"],
                    "direct_link": direct,
                    "reason": (
                        f"Direct {src}->{dst} (RSSI {direct['rssi']} dBm, cost {direct['cost']}) "
                        f"beaten by {info['hops']}-hop {'>'.join(info['path'])} (cost {info['cost']})."
                    ),
                })

    return {"gateway_uplinks": gateway_uplinks, "detours": detours}


def generate_scenario() -> dict:
    coords = _node_coordinates()
    links = _build_links()
    adj = build_adjacency(links)
    nodes = sorted(coords.keys())

    # Elect 1 random node as the LoRa->MQTT gateway
    gateway_node = random.choice(nodes)
    coords[gateway_node]["is_gateway"] = True

    blacklist_timeline = [
        {"day_offset": 4, "v": 1, "sequence": 1, "edges": [["NODE-08", "NODE-09"]]},
        {"day_offset": 2, "v": 1, "sequence": 2, "edges": []},
    ]

    scenario = {
        "generated_at": datetime.datetime.utcnow().isoformat() + "Z",
        "cluster_name": "BATU-KITANG-BASIN",
        "gateway": gateway_node,
        "center": {"lat": CENTER_LAT, "lng": CENTER_LNG},
        "nodes": nodes,
        "coordinates": coords,
        "links": links,
        "routing_decisions": build_decision_explanations(links, adj, gateway_node),
        "blacklist_timeline": blacklist_timeline,
        "simulator_handoff": {},
    }

    os.makedirs(DATA_DIR, exist_ok=True)
    with open(SCENARIO_FILE, "w", encoding="utf-8") as f:
        json.dump(scenario, f, indent=2)
    return scenario


def load_scenario() -> dict:
    if not os.path.exists(SCENARIO_FILE):
        return generate_scenario()
    with open(SCENARIO_FILE, "r", encoding="utf-8") as f:
        return json.load(f)