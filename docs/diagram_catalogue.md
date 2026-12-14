# RiverGuard - Diagram Catalogue

A plan for the visual documentation (M3 report and the GitHub Pages architecture site).
Five levels, from the whole system down to one function. Status: DONE = generated,
TODO = still to draw. Style: light mode, one colour per layer, function names exactly as in the code.

Colour key: grey = external system, blue = transport (MQTT side), green = logic,
amber = storage, purple = start-up / infrastructure.

## Level 0 - Context (whole system)
| # | Diagram | Shows | Status |
|---|---|---|---|
| 0.1 | System context | LoRa mesh, gateway, broker, parser, MongoDB, Redis, API, browser, reporter, email | TODO |
| 0.2 | Deployment | Docker containers, ports, volumes, networks on the campus PC, ZeroTier access | TODO |
| 0.3 | Repository structure | folders and what lives in each, one-click scripts by OS | TODO |

## Level 1 - Services
| # | Diagram | Shows | Status |
|---|---|---|---|
| 1.1 | Data flow | one message from node to browser, with the store/notify split | TODO |
| 1.2 | Service interaction | which service talks to which, protocol and direction | TODO |
| 1.3 | Start-up and dependency order | compose order, health waits, retry loops | TODO |
| 1.4 | Failure behaviour | what happens when Mongo, Redis or the broker is down | TODO |

## Level 2 - Modules (inside one service)
| # | Diagram | Shows | Status |
|---|---|---|---|
| 2.1 | **Parser module map** | every file, its functions, and the calls between files | **DONE** (`parser_modules.svg`) |
| 2.2 | API module map | routes, SSE manager, Redis subscriber, DB access | TODO (after API revamp) |
| 2.3 | Reporter module map | scheduler, query, report builder, mailer | TODO (after reporter revamp) |
| 2.4 | Tools module map | seeder, simulator, clear-db, scenario | TODO (after tools revamp) |
| 2.5 | Parser file dependency graph | which file imports which (generated from the code) | TODO |

## Level 3 - Processes (sequence of calls for one event)
| # | Diagram | Shows | Status |
|---|---|---|---|
| 3.1 | **Route report** | topic to MongoDB and Redis, step by step | **DONE** (`route_flow.svg`) |
| 3.2 | Telemetry message | archive, guarded update, notify | TODO |
| 3.3 | Flood data message | adds GPS validation and location rule | TODO |
| 3.4 | Blacklist message | network name from topic, idempotent insert | TODO |
| 3.5 | Parser start-up | main(): database, Redis, pool, MQTT, wait | TODO |
| 3.6 | Parser shutdown | signal, MQTT stop, pool drain, close | TODO |
| 3.7 | Database outage and recovery | retry loop, indexes_dirty, ensure_indexes | TODO |
| 3.8 | Redis outage and recovery | publish failure, cooldown, reconnect | TODO |
| 3.9 | Worker pool | submit, partition by node, bounded queue, drop-oldest | TODO |
| 3.10 | API: SSE stream | Redis subscription to browser event | TODO |
| 3.11 | API: range query and CSV export | request to file | TODO (new feature) |
| 3.12 | Reporter run | schedule, query, build, send email | TODO |
| 3.13 | One-click update | zip download, extract, restart (Windows and Linux) | TODO |

## Level 4 - Algorithms (decision logic)
| # | Diagram | Shows | Status |
|---|---|---|---|
| 4.1 | Stale-update guard | `_is_newer_or_reboot` flowchart: newer / equal / older / reboot | TODO |
| 4.2 | Route change detection | `_route_map` and `_build_route_change`: baseline, added, removed, rerouted | TODO |
| 4.3 | GPS validation | `_valid_gps`: null, range, (0, 0) | TODO |
| 4.4 | Partition key routing | topic to key to `crc32 % N` | TODO |
| 4.5 | Topic routing | `process_message` decision tree over topic parts | TODO |
| 4.6 | Retry with backoff | `_run_db_with_retry` timing | TODO |

## Level 5 - Data
| # | Diagram | Shows | Status |
|---|---|---|---|
| 5.1 | Collection map | the six collections, type, who writes them | TODO |
| 5.2 | Document anatomy | fields of `nodes` and each history document | TODO |
| 5.3 | Time-series bucketing | normal vs time-series storage, one bucket per node | TODO |
| 5.4 | Which message updates which collection | topic by collection matrix | TODO |
| 5.5 | Seeded-data cleanup | find `is_seeded` nodes, delete by node id, nodes last | TODO |
| 5.6 | MQTT topic tree | topics, QoS, retained flag, owner (hardware or ours) | TODO |

## Suggested order for the report
Start with 0.1, 1.1, 2.1 (done), 3.1 (done), then 5.1 and 4.1. Those six cover
architecture, a module view, a process view, the data model and the one non-obvious
algorithm, and are enough for a first draft of the M3 report.

## Notes
- Every function name in a diagram must match the code. When code changes, regenerate.
- Source files are SVG so they stay sharp on the website and in Word/PDF; PNGs are for quick preview.
- The module map and file dependency graph can be generated from the code by parsing imports and calls, so they cannot drift. Do that once the API and reporter are final.