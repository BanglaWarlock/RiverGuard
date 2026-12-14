# RiverGuard - Parser and Database Design

Source material for the M3 report (system architecture, algorithm descriptions,
code structure). Describes the code in `parser/` as it is now.

## 1. Purpose

The parser is the adapter between the MQTT broker and everything else. It
subscribes to the node and gateway messages, validates and stores them in
MongoDB, and tells the API through Redis that something new arrived. Nothing
downstream knows MQTT exists.

```
 LoRa mesh --> gateway --> MQTT broker --> PARSER --> MongoDB   (truth)
                                              \-----> Redis     (notification) --> API --> SSE --> browser
```

Design rules:
1. **MongoDB is the truth, Redis is only a tap on the shoulder.** A lost Redis message loses nothing.
2. **Store before notify.** An event is published only after the database write succeeded and live state really moved forward.
3. **Never block the receiver.** paho's network thread only hands messages to a worker pool.
4. **Keep everything.** No TTL on any collection (retention and roll-ups are future work, section 10).
5. **Hardware contract untouched.** Extensions (flood data, per-network blacklist) use separate topics.

## 2. MQTT inputs

| Topic | Source | QoS | Retained | Parser action |
|---|---|---|---|---|
| `mesh/{node}/telemetry` | hardware contract | 1 | no | telemetry history + node counters |
| `mesh/route/{node}` | hardware contract | 0 | no | raw route report + topology change log + node routing view |
| `mesh/control/blacklist` | hardware contract | 0 | yes | policy stored under network `default` |
| `flood/{node}/data` | **our extension** | 1 | no | flood history + node flood state + location |
| `mesh/control/{network}/blacklist` | **proposed extension** | 0 | yes | policy stored under that network |

Node identity always comes from the **topic**, never the payload.
Timestamps are the parser's **MQTT arrival time** (UTC). The nodes send no
trustworthy clock, so measurement time is unknown.

### 2.1 Flood message (extension)

`flood/{node}/data`, QoS 1, about every 5 minutes. All readings of one sample
travel together; unavailable values are `null`.

```json
{"node":"0123ABCD","sequence":12,"wl_mm":1480,"rain_mmph":22.5,
 "temp_c":27.4,"hum_pct":91,"lat":1.4460,"lng":110.2840}
```

| Field | Meaning |
|---|---|
| `sequence` | flood message counter (ordering and duplicate detection) |
| `wl_mm` | water level in mm; the reference (what 0 means) must be defined per site |
| `rain_mmph` | rainfall rate, mm per hour |
| `temp_c`, `hum_pct` | air temperature (C), relative humidity (%) |
| `lat`, `lng` | GPS position; `null` until the receiver has a fix. (0, 0) is also treated as "no fix". |

The mesh topics are not touched: the gateway is assumed to forward sensor data
to `flood/...` and network data to `mesh/...`. Units are in the field names so
they cannot be misread.

### 2.2 Why these QoS levels (for the report)

QoS only protects the hop between the gateway and the broker (not the LoRa hops).

- **Flood data and telemetry: QoS 1.** Rare (about every 5 min) and valuable.
  Delivering twice is cheap; losing a reading during a flood is not. A duplicate
  is harmless because `sequence` identifies it.
- **Route reports: QoS 0.** Frequent and superseded by the next report; a lost
  one costs nothing.
- **Blacklist: QoS 0 + retained** (hardware contract). The retained flag, not the QoS,
  guarantees a new subscriber gets the latest policy.

### 2.3 Multi-network blacklist (proposed)

A topic holds one retained message, and `sequence` counters are per station.
With several networks sharing one `mesh/control/blacklist`, one network's policy
would overwrite another's and equal sequence numbers would collide. The network
name therefore belongs in the **topic**: `mesh/control/{network}/blacklist`.
Compatibility: the original topic is still accepted and recorded as network
`default` (or the payload's optional `network` field if present). An empty
network segment also falls back to `default`.

## 3. Parser architecture

| Module | Responsibility |
|---|---|
| `main.py` | start-up order, shutdown on signals |
| `config.py` | all settings (env var > `.env` > default) |
| `state.py` | shared handles: db, redis, worker pool, stop event |
| `connections.py` | connect/disconnect MongoDB, MQTT, Redis; creates time-series collections and indexes |
| `mqtt_handlers.py` | subscriptions, topic routing, JSON validation, hand-off to the pool |
| `worker_pool.py` | fixed threads, one bounded queue each, keyed by node id |
| `message_handler.py` | one handler per message type; retry loop; Redis notification |
| `database_helper.py` | every database operation, stale-update guard, route diff |
| `redis_helper.py` | best-effort publish with automatic reconnect |
| `logger.py` | error log file |

Call structure:

```
paho network thread
  mqtt_handlers.on_connect()  -> subscribe to the five topic filters
  mqtt_handlers.on_message()  -> worker_pool.submit(partition_key, (topic, payload, arrival_time))   never blocks

worker thread (one of N; same node id -> always the same thread -> per-node order preserved)
  mqtt_handlers.process_message()
     |- handle_mesh_telemetry -> insert_telemetry, update_node_telemetry
     |- handle_mesh_route     -> insert_route_report, update_node_route, insert_route_change
     |- handle_flood_data     -> insert_flood_reading, update_node_flood
     '- handle_mesh_blacklist -> insert_blacklist
        every database call runs inside _run_db_with_retry();  then  _notify() -> redis_helper.publish()
```

Failure handling:
- **MongoDB down at start:** `setup_database` retries with exponential backoff (1 s up to 10 s).
- **MongoDB down while running:** `_run_db_with_retry` retries each write (0.5 s up to 5 s) and flags indexes for re-creation. Each step retries on its own, so a failed live-state update never stores the history row twice.
- **Queue full during a long outage:** the bounded per-worker queue drops the oldest messages and logs it (rate limited).
- **Redis down:** publishing is skipped, reconnect attempts are rate limited, database writes are never affected.
- **Bad input:** empty payloads (retained-clear), invalid JSON, non-object JSON and unknown topics are logged and ignored. Keys starting with `$` or containing `.` are stripped before storing.

## 4. Message flows

Each handler does the same three steps: (1) archive in history, (2) update the
node's live state, (3) notify only if live state advanced.

**Telemetry:** insert history row; update `nodes` counters if the sequence is newer; publish `telemetry`.
**Route report:** insert raw report; update `nodes` routing view; if the topology differs from the node's previous table, insert a `route_changes` row; publish `route` (summary only).
**Flood data:** insert history row; update `nodes.flood`; update `nodes.location` only if the fix is valid; publish `flood`.
**Blacklist:** upsert `(network, v, sequence)`; publish `blacklist` only if it was new.

## 5. Ordering, duplicates and reboots

History is **append-only and unconditional**: a late or duplicated message is
still recorded, so the archive is complete. Live state must never go backwards,
so each `nodes` update is guarded by the message's sequence number:

| Incoming vs stored sequence | Result |
|---|---|
| higher (or no sequence, or nothing stored) | accepted |
| equal | ignored (duplicate) |
| lower | ignored, **unless the node rebooted**: silent for more than 90-120 s, or uptime went backwards, or counter restarted (<= 2 after >= 10) |

The check is repeated inside the MongoDB update filter (`seq < incoming`), so
two workers or two parser instances cannot race each other. Duplicates in
history remain possible (time-series collections cannot have unique indexes);
readers can de-duplicate on `(node_id, sequence)`.

## 6. Database design

| Collection | Type | One document is | Written by |
|---|---|---|---|
| `nodes` | normal | the current state of one node | all node messages (overwritten in place) |
| `telemetry` | time-series | one telemetry message | telemetry |
| `flood_readings` | time-series | one flood message | flood data |
| `route_reports` | time-series | one raw route report | route report |
| `route_changes` | normal | one change in a node's routing topology | route report |
| `blacklists` | normal | one policy version of one network | blacklist |

### 6.1 Documents

```
nodes
 { node_id*, first_seen, last_seen,
   is_seeded: true,                       <- ONLY on seeded/test nodes
   telemetry_seq, uptime_minute, sf, tx_packets, rx_packets, tx_bytes, rx_bytes,
   topology_seq, link_count, first_hop_rssi, first_hop_snr,
   routes_latest: { s, g, r:[ {d,n,h,c,l,ri,sn,p,a,q}, ... ], at },
   flood:    { sequence, wl_mm, rain_mmph, temp_c, hum_pct, at },
   location: { lat, lng, at } }

telemetry       (time-series: timeField=timestamp, metaField=node_id)
 { timestamp, node_id, sequence, uptime_minute, tx_packets, rx_packets, tx_bytes, rx_bytes, sf }

flood_readings  (time-series)
 { timestamp, node_id, sequence, wl_mm, rain_mmph, temp_c, hum_pct, lat, lng }

route_reports   (time-series)
 { timestamp, node_id, s, g, r:[ {d,n,h,c,l,ri,sn,p,a,q}, ... ] }        <- raw, verbatim

route_changes
 { node_id, timestamp, s, kind:"baseline"|"change",
   map:[ {d,n,h,p}, ... ],                                                  <- table after the change
   added:[dest], removed:[dest],
   rerouted:[ {d, from:{n,h,p}, to:{n,h,p}} ] }

blacklists      (unique key: network + v + sequence)
 { network, v, sequence, edges:[[nodeA,nodeB],...], timestamp }
```

The current blacklist of a network is its newest row by `timestamp`; there is no
separate "current" collection. History rows keep the payload as received, minus
the redundant `node` field, so new firmware fields are kept without a parser change.

### 6.2 Time-series collections

A normal collection stores one document per message, each with its own `_id`,
repeated field names and its own index entries. A time-series collection is
used the same way (insert and query individual documents) but MongoDB stores
readings of the same `node_id` together in **buckets** and compresses them
column by column, so a day of `tx_packets` becomes a run of small differences.
Gains: much smaller storage, faster time-range queries. Limits: no unique
indexes, restricted updates and deletes, and a collection cannot be converted
to or from time-series after creation. They therefore hold only append-only
history, never live state.

### 6.3 Why route reports are split

A route report mixes two kinds of information:
- **Topology** (destination, next hop, hops, path): changes only when the network changes.
- **Measurements** (RSSI, SNR, costs, "ms since heard"): change on every report.

Comparing whole reports never finds a match, so the parser compares only the
topology part with the node's previous table and logs a `route_changes` row
when it differs. This makes the research question "when and why did the mesh
re-route, and when did a node lose contact with another?" a direct query
instead of a scan of thousands of raw reports. Raw reports are kept as well
(verbatim, no TTL). The first report ever seen from a node is stored as a
`baseline`. An incomplete table is fine: a missing destination is itself
recorded as `removed`.

### 6.4 Indexes

| Collection | Index | Serves |
|---|---|---|
| `nodes` | `node_id` unique | node identity, upsert target |
| `nodes` | `last_seen` | liveness queries |
| `nodes` | `is_seeded` sparse | finding seeded nodes (index only contains seeded ones) |
| time-series (3) | `(node_id, timestamp)` | maintained automatically by MongoDB |
| time-series (3) | `timestamp` | all-node time windows (reports, API ranges) |
| `route_changes` | `(node_id, timestamp)`, `timestamp` | per-node and global change history |
| `blacklists` | `(network, v, sequence)` unique | idempotent insert |
| `blacklists` | `(network, timestamp)` | newest policy per network |

### 6.5 Seeded (test) data

Seeded nodes carry `is_seeded: true` on their `nodes` document, and nothing else
is marked, so hardware messages need no live/seed field. Clearing seeded data:
find those nodes, delete their rows from the history collections by `node_id`
(the time-series metaField, which is a delete filter MongoDB supports), then
delete the node documents **last**, so an interrupted cleanup can simply be run
again. The parser never touches `is_seeded`. Blacklists are network-wide, so the
seeder uses its own network name to find and remove them.

### 6.6 Storage estimate (for the report)

One route report is about 1.5 KB. Eleven nodes reporting every 5 minutes is
roughly 5 MB per day, under 2 GB per year before compression, so storage is not a
problem at current scale. The design matters when nodes or rates increase.
To measure the real saving, seed the same data into a normal and a time-series
collection and compare `db.<collection>.stats()` (`storageSize`).

## 7. Redis events

One channel, `riverguard:events` (setting `REDIS_CHANNEL`). Event types are told apart by `data.event`:

```
{"node_id":"0123ABCD","data":{"event":"telemetry","payload":{...}},"ts":"..."}
{"node_id":"0123ABCD","data":{"event":"route","s":23},"ts":"..."}
{"node_id":"0123ABCD","data":{"event":"flood","payload":{...}},"ts":"..."}
{"node_id":null,"data":{"event":"blacklist","network":"default","payload":{...}},"ts":"..."}
```

Large, frequent route reports carry a summary only; consumers re-fetch through the API.

## 8. Configuration

| Setting | Default | Meaning |
|---|---|---|
| `DB_URI`, `DB_NAME` | `mongodb://localhost:27017`, `RiverGuard` | database |
| `MQTT_BROKER`, `MQTT_PORT` | `localhost`, `1883` | broker |
| `MQTT_SHARE_GROUP` | `riverguard-parsers` | shared-subscription group for several parser instances |
| `REDIS_URL`, `REDIS_CHANNEL` | `redis://localhost:6379`, `riverguard:events` | notification |
| `DEFAULT_NETWORK` | `default` | network for policies without one |
| `PARSER_WORKERS`, `PARSER_QUEUE_MAX` | `4`, `500` | worker threads, buffer per worker |

## 9. Migration note

Time-series collections cannot be created over existing normal ones. On a
database created by an earlier version, wipe it once (`0100_clear_database`).
The parser then creates the new collections itself. Until it can, it logs the
reason and keeps retrying.

## 10. Known limitations and future work

- **Retention:** no TTL by decision. Options: TTL on history, hourly roll-ups kept longer.
- **Timestamps:** arrival time only. A buffering gateway makes arrival later than measurement; an optional `age_s` field ("seconds since measured") would fix this without a hardware clock.
- **History duplicates:** QoS 1 can store a message twice (no unique index on time-series).
- **Blacklists:** simulator-generated policies arrive without an `is_seeded` mark and must be cleaned by network name.
- **Security:** the broker allows anonymous connections and there is no TLS. Recommended: broker authentication, TLS on 8883, HTTPS in front of the API.
- **Not yet verified against a real MongoDB:** time-series creation and delete-by-metaField should be confirmed on the deployed `mongo:7.0`.