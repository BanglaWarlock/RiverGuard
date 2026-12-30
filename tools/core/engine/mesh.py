"""
A small distance-vector / path-vector mesh model, shared by the seeder and the simulator.

Every ROUND_SEC each live node broadcasts a "hello" that carries its routing table as it was at the
end of the previous round. Neighbours that receive it (reception is probabilistic, from RSSI) learn the
link quality and the sender's table. Each node then rebuilds its OWN table from what it has heard.

Consequences, on purpose (they mirror the real firmware's behaviour):
  * a node starts with an empty table and learns the mesh gradually;
  * tables are NOT globally consistent: node A can believe the best route to D is A>B>D while B itself
    has already switched to B>C>D, because A has not heard B's newer table yet;
  * banned links are only dropped after the blacklist has propagated to the two nodes concerned;
  * links that fade or are banned disappear from tables only after NEIGH_TIMEOUT rounds of silence.
"""
import math

from engine.radio import cost_from, reception_probability, RSSI_MAX, SNR_MIN, SNR_MAX

ROUND_SEC = 30
NEIGH_TIMEOUT = 11         # rounds of silence before a neighbour is forgotten (5.5 min)
HYSTERESIS = 1.0           # a new route must be this much cheaper to replace a working one
HOP_PENALTY = 0.5
MAX_COST = 40.0
MAX_HOPS = 8


class Route:
    __slots__ = ("dest", "nxt", "path", "cost", "seq", "heard_round")

    def __init__(self, dest, nxt, path, cost, seq, heard_round):
        self.dest, self.nxt, self.path, self.cost, self.seq, self.heard_round = dest, nxt, path, cost, seq, heard_round

    @property
    def hops(self):
        return len(self.path) - 1


class NodeState:
    def __init__(self, nid):
        self.id = nid
        self.up = False
        self.boot_round = None
        self.neigh = {}          # nbr -> {"rssi","snr","cost","round"}
        self.heard = {}          # nbr -> (their advertised table {dest: (cost, path, seq)}, round)
        self.table = {}          # dest -> Route
        self.bans = set()        # neighbours this node currently refuses to use
        self.pending_bans = []   # [(round_effective, full_edge_set)]
        self.topo_seq = 0
        self.tel_seq = 0
        self.flood_seq = 0
        self.tx_packets = self.rx_packets = self.tx_bytes = self.rx_bytes = 0
        self.hello_every = 3     # rounds between this node's hello broadcasts (set by Mesh)
        self.hello_phase = 0


class Mesh:
    def __init__(self, scenario, rng):
        self.rng = rng
        self.scenario = scenario
        self.round = 0
        self.nodes = {n["id"]: NodeState(n["id"]) for n in scenario["nodes"]}
        for n in self.nodes.values():
            n.hello_every = rng.choice([3, 3, 4])
            n.hello_phase = rng.randrange(n.hello_every)
        self.links = {}
        for l in scenario["links"]:
            self.links[frozenset((l["a"], l["b"]))] = l
        self.nbrs = {k: set() for k in self.nodes}
        for l in scenario["links"]:
            self.nbrs[l["a"]].add(l["b"])
            self.nbrs[l["b"]].add(l["a"])
        self.adv = {k: {} for k in self.nodes}
        self.events = {}             # frozenset(pair) -> [physical link events], see add_event
        self.gateway = scenario["gateway"]
        self._gw_dist = self._bfs(self.gateway)

    # ---- physical layer
    def _bfs(self, src):
        dist, frontier = {src: 0}, [src]
        while frontier:
            nxt = []
            for u in frontier:
                for v in sorted(self.nbrs[u]):
                    if v not in dist:
                        dist[v] = dist[u] + 1
                        nxt.append(v)
            frontier = nxt
        return dist

    def add_event(self, a, b, db, start, end, ramp=0.0, both=True):
        """A physical change of one link: db is added to its RSSI between start and end (seconds).
        -40 = cut (nothing gets through), -15 = heavy degradation, +8 = the link gets better.
        ramp = seconds to fade in/out (rain fade is gradual, a cut is not). both=False affects only a -> b."""
        self.events.setdefault(frozenset((a, b)), []).append(
            {"a": a, "b": b, "db": db, "start": start, "end": end, "ramp": ramp, "both": both})

    def event_offset(self, a, b, t):
        total = 0.0
        for e in self.events.get(frozenset((a, b)), ()):
            if not (e["start"] <= t < e["end"]):
                continue
            if not e["both"] and (e["a"], e["b"]) != (a, b):
                continue
            f = 1.0
            if e["ramp"]:
                f = min(1.0, (t - e["start"]) / e["ramp"], (e["end"] - t) / e["ramp"])
            total += e["db"] * f
        return total

    def link_quality(self, a, b, t):
        """(rssi, snr) of the directed link a -> b at time t (seconds)."""
        l = self.links[frozenset((a, b))]
        base = l["ab"] if (l["a"] == a) else l["ba"]
        f = l["fade"]
        fade = f["amp"] * math.sin(2 * math.pi * t / (f["period_h"] * 3600.0) + f["phase"])
        ev = self.event_offset(a, b, t) if self.events else 0.0
        rssi = base["rssi"] + fade + ev + self.rng.gauss(0, 1.3)
        snr = base["snr"] + (fade + ev) * 0.25 + self.rng.gauss(0, 0.5)
        return (round(max(-140.0, min(RSSI_MAX, rssi)), 1), round(max(SNR_MIN, min(SNR_MAX, snr)), 1))

    # ---- control
    def boot(self, nid):
        n = self.nodes[nid]
        n.up = True
        n.boot_round = self.round
        n.neigh.clear(); n.heard.clear(); n.table.clear()
        n.topo_seq = n.tel_seq = n.flood_seq = 0
        n.tx_packets = n.rx_packets = n.tx_bytes = n.rx_bytes = 0
        self.adv[nid] = {}

    def power_off(self, nid):
        n = self.nodes[nid]
        n.up = False
        n.neigh.clear(); n.heard.clear(); n.table.clear()
        self.adv[nid] = {}

    def apply_blacklist(self, edges):
        """The station published a new blacklist. Each node learns it after a delay that grows with its
        distance (hops) from the gateway, because the policy travels over the mesh."""
        edge_set = {frozenset(e) for e in edges}
        for nid, n in self.nodes.items():
            delay = 1 + self._gw_dist.get(nid, 3) + self.rng.randint(0, 2)
            n.pending_bans.append((self.round + delay, edge_set))

    def has_route_to_gateway(self, nid):
        return nid == self.gateway or self.gateway in self.nodes[nid].table

    # ---- one round
    def step(self, t):
        self.round += 1
        r = self.round
        # nodes adopt blacklist versions that have reached them
        for n in self.nodes.values():
            while n.pending_bans and n.pending_bans[0][0] <= r:
                _, edge_set = n.pending_bans.pop(0)
                n.bans = {next(iter(e - {n.id})) for e in edge_set if n.id in e and len(e) == 2}
        # everyone broadcasts the table they had at the end of last round
        adv = {nid: {d: (rt.cost, rt.path, rt.seq) for d, rt in n.table.items()}
               for nid, n in self.nodes.items() if n.up}
        for a, a_node in self.nodes.items():
            if not a_node.up or (r + a_node.hello_phase) % a_node.hello_every:
                continue
            a_node.tx_packets += 1
            a_node.tx_bytes += 24 + 5 * len(a_node.table)
            for b in sorted(self.nbrs[a]):
                b_node = self.nodes[b]
                if not b_node.up or a in b_node.bans:
                    continue
                rssi, snr = self.link_quality(a, b, t * 1.0)
                if self.rng.random() >= reception_probability(rssi):
                    continue
                b_node.neigh[a] = {"rssi": rssi, "snr": snr, "cost": cost_from(rssi, snr), "round": r}
                b_node.heard[a] = (adv[a], r)
                b_node.rx_packets += 1
                b_node.rx_bytes += 24 + 5 * len(adv[a])
        for nid, n in self.nodes.items():
            if n.up:
                self._rebuild(n)
        for nid, n in self.nodes.items():
            self.adv[nid] = {d: (rt.cost, rt.path, rt.seq) for d, rt in n.table.items()}

    def _rebuild(self, n):
        r = self.round
        for k in [k for k, v in n.neigh.items() if r - v["round"] > NEIGH_TIMEOUT or k in n.bans]:
            del n.neigh[k]
            n.heard.pop(k, None)
        cands = {}
        for nb, info in n.neigh.items():
            lc = info["cost"] + HOP_PENALTY
            cands.setdefault(nb, []).append(Route(nb, nb, (n.id, nb), lc, self.nodes[nb].topo_seq, info["round"]))
            adv, heard_round = n.heard.get(nb, ({}, r))
            for dest, (c, path, seq) in adv.items():
                if dest == n.id or n.id in path or len(path) >= MAX_HOPS:
                    continue
                cost = lc + c
                if cost <= MAX_COST:
                    cands.setdefault(dest, []).append(Route(dest, nb, (n.id,) + path, cost, seq, heard_round))
        new = {}
        for dest, options in cands.items():
            best = min(options, key=lambda x: (x.cost, x.hops))
            cur = n.table.get(dest)
            if cur is not None:
                same = next((o for o in options if o.nxt == cur.nxt), None)
                if same is not None and best.cost + HYSTERESIS >= same.cost:
                    best = same
            new[dest] = best
        n.table = new

    # ---- what a node would put in its route report
    def route_payload(self, nid, uptime_ms):
        n = self.nodes[nid]
        n.topo_seq += 1
        rows = []
        for dest in sorted(n.table):
            rt = n.table[dest]
            first = n.neigh.get(rt.nxt)
            rows.append({
                "d": dest, "n": rt.nxt, "h": rt.hops,
                "c": round(rt.cost, 2),
                "l": round(first["cost"], 2) if first else None,
                "ri": round(first["rssi"]) if first else None,
                "sn": round(first["snr"], 1) if first else None,
                "p": ">".join(rt.path),
                "a": max(0, (self.round - rt.heard_round) * ROUND_SEC * 1000 + self.rng.randint(0, 900)),
                "q": rt.seq,
            })
        return {"s": n.topo_seq, "g": int(uptime_ms), "r": rows}

    def spreading_factor(self, nid):
        n = self.nodes[nid]
        if not n.neigh:
            return 7
        best = max(v["rssi"] for v in n.neigh.values())
        return 7 if best > -90 else 8 if best > -97 else 9

    def true_rssi(self, a, b, t):
        """Noise-free RSSI of the link a -> b at time t (for charts)."""
        l = self.links[frozenset((a, b))]
        base = l["ab"] if (l["a"] == a) else l["ba"]
        f = l["fade"]
        return base["rssi"] + f["amp"] * math.sin(2 * math.pi * t / (f["period_h"] * 3600.0) + f["phase"]) + self.event_offset(a, b, t)
