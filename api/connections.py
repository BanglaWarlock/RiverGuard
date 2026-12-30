"""
Written by Aqib-Al-Mohiuddin
Written as part of a Research Assistant project at Swinburne University of Technology, Sarawak.

Connect to (and disconnect from): MongoDB and Redis.

  MongoDB is REQUIRED -> retries with backoff until reachable or shutdown
  Redis is OPTIONAL   -> auto-reconnects lazily on /stream

The API also owns the indexes ITS queries need (API_INDEXES below). The parser owns the
collections and its own indexes. See ensure_api_indexes() for the one rule that must not be broken.
"""

import asyncio
import time
from pymongo import MongoClient
from pymongo.errors import OperationFailure
import redis.asyncio as aioredis

import config
import state
import logger

_redis_lock = asyncio.Lock()
_last_redis_attempt = 0.0
_last_redis_error_log = 0.0
_REDIS_RECONNECT_COOLDOWN_SEC = 5.0
_REDIS_LOG_COOLDOWN_SEC = 30.0


# Indexes the API's queries need, on top of the parser's.
# (collection, is it a time-series collection?, index keys)
#
# History collections are time-series. MongoDB already indexes (node_id, timestamp) on them, which serves
# every per-node query. The timestamp index serves queries ACROSS nodes (e.g. /telemetry?last=1h), where
# results are sorted by time alone.
API_INDEXES = (
    ("telemetry",      True,  [("timestamp", -1)]),
    ("flood_readings", True,  [("timestamp", -1)]),
    ("route_reports",  True,  [("timestamp", -1)]),
    ("route_changes",  False, [("node_id", 1), ("kind", 1), ("timestamp", -1)]),    # /route-changes?kind=
    ("blacklists",     False, [("network", 1), ("sequence", 1), ("timestamp", -1)]),  # /blacklists/{network}/{sequence}
)
_INDEX_RETRY_SEC = 30.0


def ensure_api_indexes(db):
    """Create the API's indexes. Returns True when finished, False if the parser has not created
    some collections yet (call again later).

    NEVER create an index on a collection that does not exist yet. MongoDB would silently create it as a
    NORMAL collection, and a normal collection cannot be turned into a time-series one, so the parser
    would refuse to start. Only indexes collections that already exist, and for the time-series ones
    only if they really are time-series.
    """
    pending = False
    for name, expect_timeseries, keys in API_INDEXES:
        info = next(iter(db.list_collections(filter={"name": name})), None)
        if info is None:
            pending = True      # parser has not created it yet, try again later
            continue
        if expect_timeseries and info.get("type") != "timeseries":
            logger.log_error("ensure_api_indexes",
                             f"'{name}' is not a time-series collection (old schema?). Skipped, wipe it and restart the parser.")
            continue
        try:
            db[name].create_index(keys)
        except OperationFailure as e:
            logger.log_error("ensure_api_indexes", f"{name} {keys}: {e}")
    return not pending


async def index_worker():
    """Background task: creates the API's indexes, waiting for the parser to create the collections first.
    Retries every 30 s, ends once everything is done.
    Runs beside the API and never blocks it. A problem is logged (once) and costs at worst slower queries."""
    logged = False
    while not state.stop_event.is_set():
        db = state.state.get("db")
        try:
            if db is not None and await asyncio.to_thread(ensure_api_indexes, db):
                return
        except Exception as e:
            if not logged:      # do not repeat the same line every 30 s during an outage
                logger.log_error("index_worker", f"will retry: {e}")
                logged = True
        await asyncio.sleep(_INDEX_RETRY_SEC)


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
            backoff = min(backoff * 2.0, 10.0) # double retry time caps at 10 seconds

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

    client = state.state.get("redis") # if we are connected nothing to do
    if client is not None:
        return client

    now = time.monotonic()
    if not force and (now - _last_redis_attempt) < _REDIS_RECONNECT_COOLDOWN_SEC:
        return None

    async with _redis_lock: # connect to redis in the background, program will run ahead without redis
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
