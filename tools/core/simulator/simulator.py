"""
Live simulator: acts as if every node had just been switched off and on again.

  * all 11 nodes cold-start (staggered over a few rounds): sequences restart at 1, uptime at 0,
    routing tables are empty and fill in as hellos are exchanged, GPS reports (0,0) until it has a fix;
  * messages go to MQTT as if the mesh delivered them (no gateway gating), a few seconds apart;
  * every scheduled action has a small chance of doing nothing (--skip);
  * some messages are held back and published AFTER the next one of the same kind, so a newer
    sequence reaches the parser before an older one (--stale);
  * nodes occasionally power-cycle (--reboots) and links are banned and lifted (blacklist publishes).
"""
import json
import random
import time

import paho.mqtt.client as mqtt

import settings
from engine.mesh import Mesh, ROUND_SEC
from engine.scenario import connected
from engine.sensors import Weather, FloodSensor
from db_seeder.seed_db import load_or_create_scenario

REAL_INTERVAL = 300.0
KINDS = ("telemetry", "flood", "route")


class Simulator:
    def __init__(self, scenario, publish, args, now=None):
        """publish(topic, payload_dict_or_bytes, qos, retain) -> None"""
        self.sc, self.pub, self.a = scenario, publish, args
        self.rng = random.Random(args.seed)
        self.mesh = Mesh(scenario, random.Random(self.rng.randrange(2**31)))
        self.ids = [n["id"] for n in scenario["nodes"]]
        self.pos = {n["id"]: (n["lat"], n["lng"]) for n in scenario["nodes"]}
        self.interval = REAL_INTERVAL / args.rate
        self.weather = Weather(self.rng, 0.5)
        deal = FloodSensor.deal(self.rng, len(self.ids))
        self.sensors = {i: FloodSensor(self.rng, self.weather, deal[k]) for k, i in enumerate(self.ids)}
        self.t0 = now if now is not None else time.monotonic()
        self.next_round = self.t0
        self.round_no = 0
        self.boot_time = {}
        self.sched = {}
        self.gps_until = {}
        self.held = {}
        self.down_until = {}
        self.bans = {}                       # frozenset pair -> lift time (monotonic)
        self.bl_seq = int(time.time())       # always above any seeded sequence
        self.next_fault = self.t0 + 20
        self.next_link_event = self.t0 + 30
        self.link_events_on = getattr(args, "link_events", True)
        self.stats = {"sent": 0, "skipped": 0, "stale": 0, "reboots": 0, "bans": 0, "link_events": 0}
        self.network = args.network
        # candidate links to ban: never a spur link (that would just isolate a node)
        roles = {n["id"]: n["role"] for n in scenario["nodes"]}
        self.ban_candidates = [[l["a"], l["b"]] for l in scenario["links"]
                               if roles[l["a"]] != "spur" and roles[l["b"]] != "spur"]
        for k, nid in enumerate(self.ids):   # cold start, staggered
            self.down_until[nid] = self.t0 + self.rng.uniform(0, 4 * args.round)
        self._publish_blacklist([], "simulator cold start: policy cleared")

    # ---- publishing helpers
    def _send(self, kind, nid, payload):
        topic = {"telemetry": f"mesh/{nid}/telemetry", "flood": f"flood/{nid}/data", "route": f"mesh/route/{nid}"}[kind]
        qos = 0 if kind == "route" else 1
        self.pub(topic, payload, qos, False)
        self.stats["sent"] += 1

    def _emit(self, kind, nid, payload):
        slot = (kind, nid)
        if slot in self.held:                      # newer first, then the older one that was held back
            self._send(kind, nid, payload)
            self._send(kind, nid, self.held.pop(slot))
            self.stats["stale"] += 1
        elif self.rng.random() < self.a.stale:
            self.held[slot] = payload
        else:
            self._send(kind, nid, payload)

    def _publish_blacklist(self, edges, reason):
        self.bl_seq += 1
        payload = {"v": 1, "sequence": self.bl_seq, "edges": edges, "active": bool(edges), "reason": reason}
        self.pub(f"mesh/control/{self.network}/blacklist", payload, 1, True)
        if self.a.legacy_topic:
            self.pub("mesh/control/blacklist", {**payload, "network": self.network}, 1, True)
        self.mesh.apply_blacklist(edges)

    # ---- one pass of the main loop
    def tick(self, now):
        a = self.a
        for nid in self.ids:                                   # boots and power cycles
            n = self.mesh.nodes[nid]
            if not n.up and now >= self.down_until.get(nid, 0):
                self.mesh.boot(nid)
                self.boot_time[nid] = now
                self.gps_until[nid] = now + self.rng.uniform(15, 90) * (a.round / 3)
                self.sched[nid] = {k: now + self.rng.uniform(1, self.interval) for k in KINDS}
                print(f"[sim] {nid} booted (sequences restart at 1)")
        if now >= self.next_round:                             # mesh round
            self.next_round += a.round
            self.round_no += 1
            self.mesh.step(self.round_no * ROUND_SEC)
            for nid in self.ids:
                if self.mesh.nodes[nid].up and self.rng.random() < a.reboots:
                    self.mesh.power_off(nid)
                    self.down_until[nid] = now + self.rng.uniform(40, 150)
                    self.stats["reboots"] += 1
                    print(f"[sim] {nid} lost power")
        if not a.no_faults and now >= self.next_fault:
            self._fault(now)
        if self.link_events_on and now >= self.next_link_event:
            self._link_event(now)
        for nid in self.ids:                                   # message schedules
            n = self.mesh.nodes[nid]
            if not n.up:
                continue
            for kind in KINDS:
                if now < self.sched[nid][kind]:
                    continue
                self.sched[nid][kind] = now + self.interval * self.rng.uniform(0.8, 1.2)
                if self.rng.random() < a.skip:
                    self.stats["skipped"] += 1
                    continue
                self._emit(kind, nid, self._build(kind, nid, now))

    def _build(self, kind, nid, now):
        n = self.mesh.nodes[nid]
        up = now - self.boot_time[nid]
        if kind == "telemetry":
            n.tel_seq += 1
            n.tx_packets += self.rng.randint(1, 4); n.rx_packets += self.rng.randint(2, 7)
            n.tx_bytes += self.rng.randint(60, 200); n.rx_bytes += self.rng.randint(100, 320)
            return {"node": nid, "uptime_minute": int(up // 60), "sequence": n.tel_seq,
                    "tx_packets": n.tx_packets, "rx_packets": n.rx_packets,
                    "tx_bytes": n.tx_bytes, "rx_bytes": n.rx_bytes, "sf": self.mesh.spreading_factor(nid)}
        if kind == "flood":
            n.flood_seq += 1
            sim_t = (now - self.t0) * self.a.rate
            if now < self.gps_until[nid]:
                lat = lng = 0.0
            else:
                if self.rng.random() < 0.01:           # occasional dropout: 3-8 readings without a fix
                    self.gps_until[nid] = now + self.interval * self.rng.randint(3, 8)
                lat = round(self.pos[nid][0] + self.rng.gauss(0, 1.0) / 111_320.0, 6)
                lng = round(self.pos[nid][1] + self.rng.gauss(0, 1.0) / 111_320.0, 6)
            return {"node": nid, "sequence": n.flood_seq, **self.sensors[nid].sample(sim_t % 43200),
                    "lat": lat, "lng": lng}
        return self.mesh.route_payload(nid, up * 1000)

    def _fault(self, now):
        self.next_fault = now + self.rng.uniform(40, 160)
        for pair, until in list(self.bans.items()):            # lift expired bans
            if now >= until:
                del self.bans[pair]
                self._publish_blacklist([sorted(p) for p in self.bans], f"recovered {'<->'.join(sorted(pair))}")
                print(f"[sim] lifted ban {'<->'.join(sorted(pair))}")
                return
        if len(self.bans) < 2:
            for _ in range(10):
                edge = self.rng.choice(self.ban_candidates)
                pair = frozenset(edge)
                if pair in self.bans:
                    continue
                if connected(self.sc, [sorted(p) for p in self.bans] + [edge]):
                    self.bans[pair] = now + self.rng.uniform(100, 400)
                    self._publish_blacklist([sorted(p) for p in self.bans], f"simulated fault {'<->'.join(sorted(edge))}")
                    self.stats["bans"] += 1
                    print(f"[sim] banned {'<->'.join(sorted(edge))}")
                    return

    def _link_event(self, now):
        """A physical change of one link: cut, heavy fade or improvement. The mesh must re-learn around it."""
        self.next_link_event = now + self.rng.uniform(50, 180)
        kind = self.rng.choices(["cut", "degrade", "boost"], [0.4, 0.4, 0.2])[0]
        spur = self.rng.random() < 0.1 and kind == "cut"
        pool = [[l["a"], l["b"]] for l in self.sc["links"]] if spur else self.ban_candidates
        a, b = self.rng.choice(pool)
        db = {"cut": -40.0, "degrade": -self.rng.uniform(13, 22), "boost": self.rng.uniform(6, 10)}[kind]
        sim_t = self.round_no * ROUND_SEC
        dur_sim = self.rng.uniform(60, 240) / self.a.round * ROUND_SEC
        both = not (kind == "cut" and self.rng.random() < 0.25)
        self.mesh.add_event(a, b, db, sim_t, sim_t + dur_sim, 0 if kind == "cut" else dur_sim / 5, both)
        self.stats["link_events"] += 1
        print(f"[sim] link event: {kind} {a}<->{b} ({db:+.0f} dB{'' if both else ', one direction'}, about {dur_sim / ROUND_SEC * self.a.round:.0f}s)")

    def flush(self):
        for (kind, nid), payload in list(self.held.items()):
            self._send(kind, nid, payload)
        self.held.clear()


def run_simulator(args):
    sc = load_or_create_scenario()
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"riverguard-sim-{random.randrange(10**6)}")
    client.connect(settings.MQTT_BROKER, settings.MQTT_PORT, keepalive=30)
    client.loop_start()

    def publish(topic, payload, qos, retain):
        body = payload if isinstance(payload, (bytes, str)) else json.dumps(payload, separators=(",", ":"))
        client.publish(topic, body, qos=qos, retain=retain)

    sim = Simulator(sc, publish, args)
    print(f"[sim] {len(sim.ids)} nodes cold-starting, a report of each kind about every {sim.interval:.0f}s per node, "
          f"network '{args.network}'. Ctrl-C to stop.")
    start = time.monotonic()
    last_report = start
    try:
        while True:
            now = time.monotonic()
            sim.tick(now)
            if now - last_report >= 10:
                last_report = now
                print(f"[sim] {int(now - start)}s  {sim.stats}  up={sum(n.up for n in sim.mesh.nodes.values())}/{len(sim.ids)}  "
                      f"tables={[len(n.table) for n in sim.mesh.nodes.values()]}")
            if args.duration and now - start >= args.duration:
                break
            time.sleep(0.1)
    except KeyboardInterrupt:
        pass
    finally:
        sim.flush()
        time.sleep(0.5)
        client.loop_stop()
        client.disconnect()
        print(f"[sim] stopped. {sim.stats}")
