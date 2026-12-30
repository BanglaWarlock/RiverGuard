"""
Scenario generator: where the 12 nodes are and which of them can hear each other.

Layout (all names uniform, NODE-01 .. NODE-12; the number says nothing about the role):
  * 1 centre node, always NODE-06, at the cluster centre.
  * 3 "spur" nodes that can only hear the centre.
  * 2 mesh groups of 4 nodes. Inside a group everybody hears everybody, and every group node
    also hears the centre. ONE extra cross-link joins one node of each group.
  * The LoRa -> MQTT gateway is any one of the 12 nodes, chosen at random.
"""
import math
import random
import datetime

import settings
from engine.geo import offset, distance_m
from engine.radio import rssi_at_distance, snr_from_rssi

CENTER_ID = "NODE-06"


def node_name(n: int) -> str:
    return f"NODE-{n:02d}"


def _link(a, b, nodes, rng, rssi_override=None):
    m = distance_m(nodes[a]["lat"], nodes[a]["lng"], nodes[b]["lat"], nodes[b]["lng"])
    base = rssi_override if rssi_override is not None else rssi_at_distance(m) + rng.gauss(0, 2.0)
    base = max(-96.0, min(-62.0, base))
    ab = base + rng.uniform(-1.5, 1.5)
    ba = base + rng.uniform(-1.5, 1.5)
    return {
        "a": a, "b": b, "distance_m": round(m),
        "ab": {"rssi": round(ab, 1), "snr": round(snr_from_rssi(ab), 1)},
        "ba": {"rssi": round(ba, 1), "snr": round(snr_from_rssi(ba), 1)},
        # slow fading of this link (dB amplitude, period in hours, phase in radians)
        "fade": {"amp": round(rng.uniform(1.5, 4.5), 2), "period_h": round(rng.uniform(5, 30), 1),
                 "phase": round(rng.uniform(0, 2 * math.pi), 2)},
    }


def generate_scenario(seed=None, network=None):
    seed = seed if seed is not None else random.SystemRandom().randrange(1, 2**31)
    rng = random.Random(seed)
    clat, clng = settings.CENTER_LAT, settings.CENTER_LNG

    # node numbers other than the centre, shuffled into roles
    others = [n for n in range(1, 13) if node_name(n) != CENTER_ID]
    rng.shuffle(others)
    spur_ids = [node_name(n) for n in sorted(others[:3])]
    mesh_ids = [node_name(n) for n in others[3:]]
    groups = [sorted(mesh_ids[:4]), sorted(mesh_ids[4:])]

    nodes = {CENTER_ID: {"id": CENTER_ID, "role": "centre", "lat": clat, "lng": clng}}

    def place(nid, role, angle_deg, radius):
        a = math.radians(angle_deg)
        lat, lng = offset(clat, clng, radius * math.sin(a), radius * math.cos(a))
        nodes[nid] = {"id": nid, "role": role, "lat": round(lat, 6), "lng": round(lng, 6)}

    # spurs: spread around the west / south half
    start = rng.uniform(170, 210)
    for i, nid in enumerate(spur_ids):
        place(nid, "spur", start + i * 55 + rng.uniform(-8, 8), rng.uniform(450, 1000))
    # mesh groups: north-east / east half, each group a tight cluster
    for gi, grp in enumerate(groups):
        centre_angle = rng.uniform(25, 45) if gi == 0 else rng.uniform(105, 125)
        for j, nid in enumerate(grp):
            place(nid, "mesh", centre_angle + (j - 1.5) * 18 + rng.uniform(-5, 5),
                  rng.uniform(750, 1150) + (j % 2) * rng.uniform(120, 300))

    links = []
    seen = set()

    def add(a, b, rssi=None):
        key = frozenset((a, b))
        if key not in seen:
            seen.add(key)
            links.append(_link(a, b, nodes, rng, rssi))

    for s in spur_ids:                       # spurs hear only the centre
        add(s, CENTER_ID)
    for grp in groups:                       # inside a group everybody hears everybody
        for i in range(len(grp)):
            for j in range(i + 1, len(grp)):
                add(grp[i], grp[j], rng.uniform(-88, -72))
    for grp in groups:                       # every group node also hears the centre (a few only weakly)
        for nid in grp:
            add(nid, CENTER_ID, rng.uniform(-92, -78))
    add(rng.choice(groups[0]), rng.choice(groups[1]), rng.uniform(-93, -88))   # the one cross-link

    gateway = rng.choice(sorted(nodes))
    return {
        "name": settings.CLUSTER_NAME,
        "seed": seed,
        "network": network or settings.SEED_NETWORK,
        "created_at": datetime.datetime.now(datetime.UTC).replace(tzinfo=None).isoformat(timespec="seconds"),
        "center": {"lat": clat, "lng": clng},
        "gateway": gateway,
        "nodes": [nodes[k] for k in sorted(nodes)],
        "groups": {"spurs": spur_ids, "mesh_a": groups[0], "mesh_b": groups[1], "centre": CENTER_ID},
        "links": links,
        "last_seed": None,
    }


def neighbours(scenario):
    out = {n["id"]: set() for n in scenario["nodes"]}
    for l in scenario["links"]:
        out[l["a"]].add(l["b"])
        out[l["b"]].add(l["a"])
    return out


def connected(scenario, banned=()):
    """True if every node can still reach every other with the banned links removed."""
    banned = {frozenset(e) for e in banned}
    adj = {k: [m for m in v if frozenset((k, m)) not in banned] for k, v in neighbours(scenario).items()}
    start = next(iter(adj))
    seen, stack = {start}, [start]
    while stack:
        for m in adj[stack.pop()]:
            if m not in seen:
                seen.add(m)
                stack.append(m)
    return len(seen) == len(adj)
