"""
Written by Aqib-Al-Mohiuddin
Written as part of a Research Assistant project at Swinburne University of Technology, Sarawak.

Connect to (and disconnect from) the three external systems:
MongoDB, the MQTT broker, and Redis. Also owns the database SCHEMA SETUP:
which collections are time-series, and which indexes exist.

Schema summary (full explanation in docs/PARSER_AND_DATABASE_DESIGN.md):

  time-series (append-only history, metaField = node_id, timeField = timestamp)
      telemetry, flood_readings, route_reports
  normal collections
      nodes            one live-state document per node (overwritten in place)
      route_changes    log of routing-table changes (append-only)
      blacklists       one document per policy version, per network
"""
import paho.mqtt.client as mqtt
from pymongo import MongoClient
from pymongo.errors import CollectionInvalid, OperationFailure
import redis

import config
import state
import mqtt_handlers
import logger

# History collections that MongoDB stores as time-series (bucketed + compressed).
TIMESERIES_COLLECTIONS = ("telemetry", "flood_readings", "route_reports")
TIMESERIES_OPTIONS = {
    "timeField": "timestamp",   # when the parser received the message (UTC)
    "metaField": "node_id",     # one bucket stream per node
    "granularity": "minutes",   # nodes report every ~5 min
}


def _collection_info(db, name):
    """The listing entry for a collection (includes its type), or None."""
    return next(iter(db.list_collections(filter={"name": name})), None)


def ensure_collections(db):
    """Create the time-series collections if missing.

    A collection cannot be converted between normal and time-series in place.
    If an old NORMAL collection with the same name exists, fail loudly: the
    caller (setup_database) logs the message and keeps retrying until the
    database is wiped (tools: 0100_clear_database), after which this succeeds.
    """
    for name in TIMESERIES_COLLECTIONS:
        info = _collection_info(db, name)
        if info is None:
            try:
                db.create_collection(name, timeseries=dict(TIMESERIES_OPTIONS))
                continue
            except (CollectionInvalid, OperationFailure):
                # Another parser instance may have created it a moment ago.
                info = _collection_info(db, name)
                if info is None:
                    raise
        if info.get("type") != "timeseries":
            raise RuntimeError(
                f"collection '{name}' exists as a normal collection but this version "
                f"needs a time-series collection. Wipe the database "
                f"(clear-db --mode all) so it can be recreated."
            )


def _ensure_index(coll, keys, **options):
    """Create one index. If an index on the same keys exists with different
    options (e.g. an old non-unique one), replace it once. Failures are logged,
    never fatal: a missing optional index must not stop message processing."""
    try:
        coll.create_index(keys, **options)
        return True
    except OperationFailure as e:
        if e.code in (85, 86):   # IndexOptionsConflict / IndexKeySpecsConflict
            try:
                for name, spec in coll.index_information().items():
                    if [tuple(k) for k in spec["key"]] == [tuple(k) for k in keys]:
                        coll.drop_index(name)
                coll.create_index(keys, **options)
                return True
            except OperationFailure as e2:
                e = e2
        logger.log_error("ensure_indexes", f"{coll.name} {keys}: {e}")
        return False


def ensure_indexes(db=None):
    """Idempotently create collections and indexes. Safe to call after DB recovery."""
    target_db = db if db is not None else state.state.get("db")
    if target_db is None:
        return False

    ensure_collections(target_db)

    # nodes - live state, one document per node
    _ensure_index(target_db.nodes, [("node_id", 1)], unique=True)
    _ensure_index(target_db.nodes, [("last_seen", -1)])
    # is_seeded exists ONLY on seeded nodes -> sparse keeps this index tiny
    _ensure_index(target_db.nodes, [("is_seeded", 1)], sparse=True)

    # route_changes - topology change log
    _ensure_index(target_db.route_changes, [("node_id", 1), ("timestamp", -1)])
    _ensure_index(target_db.route_changes, [("timestamp", -1)])

    # blacklists - one document per (network, version, sequence)
    bl = target_db.blacklists
    if "v_1_sequence_1" in bl.index_information():   # obsolete pre-network index
        bl.drop_index("v_1_sequence_1")
    _ensure_index(bl, [("network", 1), ("v", 1), ("sequence", 1)], unique=True)
    _ensure_index(bl, [("network", 1), ("timestamp", -1)])

    # time-series: MongoDB maintains a (node_id, timestamp) index itself.
    # This extra one serves "all nodes in a time window" scans (reporter, API ranges).
    for name in TIMESERIES_COLLECTIONS:
        _ensure_index(target_db[name], [("timestamp", -1)])

    state.state["indexes_dirty"] = False
    return True


def setup_database():
    """Connect to MongoDB, retrying until reachable or stop_event is set."""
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
                retryWrites=True,
            )
            client.admin.command("ping")
            db = client[config.DB_NAME]
            ensure_indexes(db)
            state.state["database_client"] = client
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
                logger.log_error("setup_database", f"MongoDB unreachable or schema not ready, retrying: {e}")
                logged_waiting = True
            state.stop_event.wait(timeout=backoff)
            backoff = min(backoff * 2.0, 10.0)
    return False


def cleanup_database():
    client = state.state.get("database_client")
    if client is not None:
        try:
            client.close()
        except Exception:
            pass
    state.state["database_client"] = None
    state.state["db"] = None


def setup_mqtt():
    """Connect to MQTT and start paho's background network loop, retrying on startup."""
    backoff = 1.0
    logged_waiting = False
    while not state.stop_event.is_set():
        client = None
        try:
            client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
            client.reconnect_delay_set(min_delay=1, max_delay=15)
            client.on_connect = mqtt_handlers.on_connect
            client.on_message = mqtt_handlers.on_message
            client.on_disconnect = mqtt_handlers.on_disconnect
            client.connect(config.MQTT_BROKER, config.MQTT_PORT, keepalive=60)
            mqtt_handlers.mqtt_client = client
            client.loop_start()
            if logged_waiting:
                logger.log_error("setup_mqtt", "MQTT broker connection established")
            return True
        except Exception as e:
            if client is not None:
                try:
                    client.disconnect()
                except Exception:
                    pass
            if not logged_waiting:
                logger.log_error("setup_mqtt", f"MQTT broker unreachable, retrying: {e}")
                logged_waiting = True
            state.stop_event.wait(timeout=backoff)
            backoff = min(backoff * 2.0, 10.0)
    return False


def cleanup_mqtt():
    client = mqtt_handlers.mqtt_client
    if client:
        try:
            client.loop_stop()
            client.disconnect()
        except Exception:
            pass
    mqtt_handlers.mqtt_client = None


def create_redis_client():
    """Build a Redis client with short timeouts so Redis lag never stalls DB writes."""
    client = redis.from_url(
        config.REDIS_URL,
        socket_connect_timeout=1.0,
        socket_timeout=0.5,
        retry_on_timeout=False,
    )
    client.ping()
    return client


def setup_redis():
    """Initial Redis connection (non-blocking if down; redis_helper auto-reconnects later)."""
    try:
        state.state["redis"] = create_redis_client()
    except Exception as e:
        state.state["redis"] = None
        logger.log_error("setup_redis", f"Redis unavailable at startup (will auto-reconnect): {e}")
    return True


def cleanup_redis():
    redis_client = state.state.get("redis")
    if redis_client:
        try:
            redis_client.close()
        except Exception:
            pass
    state.state["redis"] = None