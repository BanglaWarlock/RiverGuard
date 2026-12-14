"""
Written by Aqib-Al-Mohiuddin
Written as part of a Research Assistant project at Swinburne University of Technology, Sarawak.

Connect to (and disconnect from): MongoDB and Redis.

  MongoDB is REQUIRED -> retries with backoff until reachable or shutdown
  Redis is OPTIONAL   -> auto-reconnects lazily on /stream and /health
"""

import asyncio
import time
from pymongo import MongoClient
import redis.asyncio as aioredis

import config
import state
import logger

_redis_lock = asyncio.Lock()
_last_redis_attempt = 0.0
_last_redis_error_log = 0.0
_REDIS_RECONNECT_COOLDOWN_SEC = 5.0
_REDIS_LOG_COOLDOWN_SEC = 30.0


def setup_database():
    """Connect to MongoDB, retrying with exponential backoff until reachable or stop_event."""
    backoff = 1.0
    logged_waiting = False

    while not state.stop_event.is_set():
        client = None
        try:
            client = MongoClient(
                config.DB_URI,
                serverSelectionTimeoutMS=5000,
                connectTimeoutMS=5000,
                socketTimeoutMS=10000,
            )
            db = client[config.DB_NAME]
            db.command("ping")
            state.state["mongo"] = client
            state.state["db"] = db
            if logged_waiting:
                logger.log_error("setup_database", "MongoDB connection established")
            return True
        except Exception as e:
            if client is not None:
                try:
                    client.close()
                except Exception:
                    pass
            if not logged_waiting:
                logger.log_error("setup_database", f"MongoDB unreachable, retrying: {e}")
                logged_waiting = True
            state.stop_event.wait(timeout=backoff)
            backoff = min(backoff * 2.0, 10.0)

    return False


def cleanup_database():
    client = state.state.get("mongo")
    if client is not None:
        try:
            client.close()
        except Exception:
            pass
    state.state["mongo"] = None
    state.state["db"] = None


async def invalidate_redis(broken_client=None):
    """Close and clear the shared Redis client so the next check triggers a fresh connect."""
    async with _redis_lock:
        current = state.state.get("redis")
        if broken_client is not None and current is not broken_client:
            return
        state.state["redis"] = None
        if current is not None:
            try:
                await current.aclose()
            except Exception:
                pass


async def ensure_redis(force=False):
    """Return a live async Redis client, reconnecting lazily if currently disconnected."""
    global _last_redis_attempt, _last_redis_error_log

    client = state.state.get("redis")
    if client is not None:
        return client

    now = time.monotonic()
    if not force and (now - _last_redis_attempt) < _REDIS_RECONNECT_COOLDOWN_SEC:
        return None

    async with _redis_lock:
        client = state.state.get("redis")
        if client is not None:
            return client

        now = time.monotonic()
        if not force and (now - _last_redis_attempt) < _REDIS_RECONNECT_COOLDOWN_SEC:
            return None

        _last_redis_attempt = now
        candidate = None
        try:
            candidate = aioredis.from_url(
                config.REDIS_URL,
                socket_connect_timeout=2.0,
            )
            await candidate.ping()
            state.state["redis"] = candidate
            return candidate
        except Exception as e:
            if candidate is not None:
                try:
                    await candidate.aclose()
                except Exception:
                    pass
            if (now - _last_redis_error_log) >= _REDIS_LOG_COOLDOWN_SEC:
                _last_redis_error_log = now
                logger.log_error("setup_redis", f"Redis unavailable (will auto-reconnect): {e}")
            return None


async def setup_redis():
    """Initial Redis connection on startup (non-blocking if down)."""
    await ensure_redis(force=True)


async def cleanup_redis():
    await invalidate_redis()