"""
Written by Aqib-Al-Mohiuddin
Written as part of a Research Assistant project at Swinburne University of Technology, Sarawak.

One handle_* function per message type. Each follows the same recipe:

    1. archive the message in history          (retried until MongoDB accepts it)
    2. update the node's live state            (guarded by sequence number)
    3. notify the API through Redis            (ONLY if live state really advanced)

Each step is retried on its own, so a failure in step 2 never repeats step 1
(which would store the same message twice).

Database writes are guaranteed with exponential retry backoff and automatic
index/collection re-creation. Redis is best-effort: it can never block or
roll back a database write.
"""
import threading
import time
from pymongo.errors import PyMongoError

import config
import connections
import database_helper as db_helper
import redis_helper
import state
import logger

_last_db_error_log = 0.0
_db_log_lock = threading.Lock()
_index_lock = threading.Lock()


def _log_db_retry(source, err, backoff):
    """Rate-limited: during a DB outage every worker would otherwise log constantly."""
    global _last_db_error_log
    now = time.monotonic()
    with _db_log_lock:
        if now - _last_db_error_log >= 15.0:
            _last_db_error_log = now
            logger.log_error(source, f"MongoDB write failed (retrying in {backoff:.1f}s): {err}")


def _run_db_with_retry(source, operation):
    """Run one MongoDB operation until it succeeds or the parser is shutting down.
    Returns the operation's result, or None if shutdown interrupted it."""
    backoff = 0.5
    while not state.stop_event.is_set():
        try:
            if state.state.get("indexes_dirty"):
                with _index_lock:
                    if state.state.get("indexes_dirty"):
                        connections.ensure_indexes()
            return operation()
        except PyMongoError as e:
            state.state["indexes_dirty"] = True
            _log_db_retry(source, e, backoff)
            state.stop_event.wait(timeout=backoff)
            backoff = min(backoff * 2.0, 5.0)
    return None


def _notify(node_id, data, now):
    """Publish one event on the single Redis channel. Never raises."""
    redis_helper.publish(config.REDIS_CHANNEL, {
        "node_id": node_id,
        "data": data,
        "ts": now.isoformat(),
    })


# mesh/{node}/telemetry - node health report (QoS 1)
def handle_mesh_telemetry(node_id, payload, received_at=None):
    now = received_at or db_helper.utcnow()
    try:
        _run_db_with_retry("handle_mesh_telemetry",
                           lambda: db_helper.insert_telemetry(node_id, payload, now))
        advanced = _run_db_with_retry("handle_mesh_telemetry",
                                      lambda: db_helper.update_node_telemetry(node_id, payload, now))
        if advanced:
            _notify(node_id, {"event": "telemetry", "payload": payload}, now)
    except Exception as e:
        logger.log_error("handle_mesh_telemetry", e)


# mesh/route/{node} - one node's routing table (QoS 0). Stored raw, plus a
# change log entry whenever the routing TOPOLOGY differs from the previous report.
def handle_mesh_route(node_id, payload, received_at=None):
    now = received_at or db_helper.utcnow()
    try:
        _run_db_with_retry("handle_mesh_route",
                           lambda: db_helper.insert_route_report(node_id, payload, now))
        result = _run_db_with_retry("handle_mesh_route",
                                    lambda: db_helper.update_node_route(node_id, payload, now))
        if result is None:      # parser is shutting down
            return
        advanced, change = result
        if change is not None:
            _run_db_with_retry("handle_mesh_route",
                               lambda: db_helper.insert_route_change(change))
        if advanced:
            # Route reports are large and frequent: notify with a summary only;
            # consumers re-fetch through the API when they care.
            _notify(node_id, {"event": "route", "s": payload.get("s")}, now)
    except Exception as e:
        logger.log_error("handle_mesh_route", e)


# flood/{node}/data - water level, rainfall, temperature, humidity, GPS (QoS 1)
def handle_flood_data(node_id, payload, received_at=None):
    now = received_at or db_helper.utcnow()
    try:
        _run_db_with_retry("handle_flood_data",
                           lambda: db_helper.insert_flood_reading(node_id, payload, now))
        advanced = _run_db_with_retry("handle_flood_data",
                                      lambda: db_helper.update_node_flood(node_id, payload, now))
        if advanced:
            _notify(node_id, {"event": "flood", "payload": payload}, now)
    except Exception as e:
        logger.log_error("handle_flood_data", e)


# mesh/control/blacklist and mesh/control/{network}/blacklist - link policy
def handle_mesh_blacklist(network, payload, received_at=None):
    now = received_at or db_helper.utcnow()
    try:
        if payload.get("sequence") is None:
            # Without a sequence every later policy would look like a duplicate.
            logger.log_error("handle_mesh_blacklist", f"policy for network '{network}' has no sequence - ignored")
            return
        inserted = _run_db_with_retry("handle_mesh_blacklist",
                                      lambda: db_helper.insert_blacklist(network, payload, now))
        if inserted:    # only genuinely new versions reach the browser
            _notify(None, {"event": "blacklist", "network": network, "payload": payload}, now)
    except Exception as e:
        logger.log_error("handle_mesh_blacklist", e)