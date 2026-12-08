"""
Written by Aqib-Al-Mohiuddin
Written as part of a Research Assistant project at Swinburne University of Technology, Sarawak.

Publish to Redis - best-effort notification to the API.
Auto-reconnects when Redis recovers, uses short socket timeouts, and never blocks
MongoDB persistence.
"""

import json
import threading
import time
import connections
import state
import logger

_lock = threading.Lock()
_last_connect_attempt = 0.0
_last_error_log = 0.0
_RECONNECT_COOLDOWN_SEC = 5.0
_LOG_COOLDOWN_SEC = 30.0


def _get_client():
    global _last_connect_attempt
    client = state.state.get("redis")
    if client is not None:
        return client

    now = time.monotonic()
    with _lock:
        client = state.state.get("redis")
        if client is not None:
            return client
        if now - _last_connect_attempt < _RECONNECT_COOLDOWN_SEC:
            return None
        _last_connect_attempt = now
        try:
            client = connections.create_redis_client()
            state.state["redis"] = client
            return client
        except Exception:
            return None


def publish(channel, message):
    """Publish one JSON message on a channel. Never raises or blocks DB workers."""
    global _last_error_log
    client = _get_client()
    if client is None:
        return

    try:
        client.publish(channel, json.dumps(message))
    except Exception as e:
        state.state["redis"] = None
        try:
            client.close()
        except Exception:
            pass
        now = time.monotonic()
        if now - _last_error_log >= _LOG_COOLDOWN_SEC:
            _last_error_log = now
            logger.log_error(f"redis publish {channel}", f"Redis unavailable (will auto-reconnect): {e}")