"""
Written by Aqib-Al-Mohiuddin
Written as part of a Research Assistant project at Swinburne University of Technology, Sarawak.

One handle_* function per message type.
Database writes are guaranteed with exponential retry backoff and automatic index
recreation. Redis is notified ONLY after MongoDB confirms the write AND the
monotonic sequence guard confirms the state moved forward.
"""

import datetime
import threading
import time
from pymongo.errors import PyMongoError

import connections
import database_helper as db_helper
import redis_helper
import state
import logger

_last_db_error_log = 0.0
_db_log_lock = threading.Lock()
_index_lock = threading.Lock()


def utcnow():
    return datetime.datetime.utcnow()


def _log_db_retry(source, err, backoff):
    global _last_db_error_log
    now = time.monotonic()
    with _db_log_lock:
        if now - _last_db_error_log >= 15.0:
            _last_db_error_log = now
            logger.log_error(source, f"MongoDB write failed (retrying in {backoff:.1f}s): {err}")


def _run_db_with_retry(source, operation):
    """Execute a MongoDB write reliably until it succeeds or stop_event is set."""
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


# mesh/{node}/telemetry - node health report
def handle_mesh_telemetry(node_id, payload, received_at=None):
    now = received_at or utcnow()
    try:
        def _persist():
            db_helper.insert_telemetry(node_id, payload, now)
            return db_helper.upsert_mesh_node_from_telemetry(node_id, payload, now)

        advanced = _run_db_with_retry("handle_mesh_telemetry", _persist)
        if advanced:
            redis_helper.publish("riverguard:mesh", {
                "node_id": node_id,
                "data": {"event": "telemetry", "payload": payload},
                "ts": now.isoformat(),
            })
    except Exception as e:
        logger.log_error("handle_mesh_telemetry", e)


# mesh/route/{node} - one node's routing table (stored raw)
def handle_mesh_route(node_id, payload, received_at=None):
    now = received_at or utcnow()
    try:
        def _persist():
            db_helper.insert_route_report(node_id, payload, now)
            return db_helper.upsert_mesh_node_from_route(node_id, payload, now)

        advanced = _run_db_with_retry("handle_mesh_route", _persist)
        if advanced:
            redis_helper.publish("riverguard:mesh", {
                "node_id": node_id,
                "data": {"event": "route", "s": payload.get("s")},
                "ts": now.isoformat(),
            })
    except Exception as e:
        logger.log_error("handle_mesh_route", e)


# mesh/control/blacklist - link policy (retained, QoS 1)
def handle_mesh_blacklist(payload, received_at=None):
    now = received_at or utcnow()
    try:
        def _persist():
            if db_helper.blacklist_exists(payload):
                return False
            db_helper.insert_blacklist(payload, now)
            return True

        inserted = _run_db_with_retry("handle_mesh_blacklist", _persist)
        if inserted:
            redis_helper.publish("riverguard:mesh", {
                "node_id": None,
                "data": {"event": "blacklist", "payload": payload},
                "ts": now.isoformat(),
            })
    except Exception as e:
        logger.log_error("handle_mesh_blacklist", e)