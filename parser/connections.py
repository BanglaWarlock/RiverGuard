"""
Written by Aqib-Al-Mohiuddin
Written as part of a Research Assistant project at Swinburne University of Technology, Sarawak.

Connect to and disconnect from:
- Database (MongoDB)
- MQTT broker (eclipse-mosquitto)
- Redis (docker redis:alpine)
"""

import paho.mqtt.client as mqtt
from pymongo import MongoClient
from pymongo.errors import CollectionInvalid, OperationFailure
import redis

import config
import state
import mqtt_handlers
import logger

# History collections that MongoDB stores as time-series.
TIMESERIES_COLLECTIONS = ("telemetry", "flood_readings", "route_reports")
TIMESERIES_OPTIONS = {
    "timeField": "timestamp",   # when the parser received the message (UTC)
    "metaField": "node_id",     # one bucket stream per node
    "granularity": "minutes",   # nodes report every ~5 min
}


def _collection_info(db, name):
    """ Check if a collection exists else returns None.
        Existing collection returns a dictionary.
    """
    return next(iter(db.list_collections(filter={"name": name})), None)

def ensure_collections(db):
    """ Creates missing time-series collection type only.
        Normal collections auto generate if it is missing.
        
        Collection cannot convert between normal and time-series.
        If a supposed time-series collection exists as a normal collection, raises error and retries.
        One method to fix this is to wipe the database (or only relevant collections) and restart the parser service.
    """
    for name in TIMESERIES_COLLECTIONS:
        info = _collection_info(db, name)
        if info is None: # collection doesn't exist, create it
            try:
                db.create_collection(name, timeseries=dict(TIMESERIES_OPTIONS))
                continue
            except (CollectionInvalid, OperationFailure):
                # Another parser instance may have created it a moment ago.
                info = _collection_info(db, name)
                if info is None: #investigate why collection creation failed
                    logger.log_error("ensure_collections", f"Failed to create collection '{name}'")
                    raise
        if info.get("type") != "timeseries": # collection exists but is not a time-series collection, raise error
            raise RuntimeError(
                f"collection '{name}' exists as a normal collection type. "
                f"Wipe the database or collection and restart the parser service."
            )

def _ensure_index(collection, keys, **options):
    """ Creates an index. Replaces old index. 
        If creation fails doesn't end the program, but logs an error.
    """
    try:
        collection.create_index(keys, **options) 
        return True
    except OperationFailure as e:
        if e.code in (85, 86):   # IndexOptionsConflict / IndexKeySpecsConflict
            try:
                # Most likely old index pattern from older code. Drop it and create the new one.
                for name, spec in collection.index_information().items():
                    if [tuple(k) for k in spec["key"]] == [tuple(k) for k in keys]:
                        collection.drop_index(name)
                collection.create_index(keys, **options)
                return True
            except OperationFailure as e2:
                e = e2
        logger.log_error("ensure_indexes", f"{collection.name} {keys}: {e}")
        return False


def ensure_indexes(db=None):
    """ Ensures relevant indexes and collections for parser program. """
    # Db should be passed otherwise check global state.
    target_db = db if db is not None else state.state.get("db")
    if target_db is None:
        return False

    # Make sure the collections are properly created.
    ensure_collections(target_db) 

    # nodes document
    nodes_collection = target_db.nodes
    _ensure_index(nodes_collection, [("node_id", 1)], unique=True)
    _ensure_index(nodes_collection, [("last_seen", -1)])
    # is_seeded exists ONLY on seeded nodes -> sparse keeps this index tiny
    _ensure_index(nodes_collection, [("is_seeded", 1)], sparse=True)

    # route_changes
    route_changes_collection = target_db.route_changes
    _ensure_index(route_changes_collection, [("node_id", 1), ("timestamp", -1)])
    _ensure_index(route_changes_collection, [("timestamp", -1)])

    # blacklists
    blacklists_collection = target_db.blacklists
    _ensure_index(blacklists_collection, [("network", 1), ("v", 1), ("sequence", 1)], unique=True)
    _ensure_index(blacklists_collection, [("network", 1), ("timestamp", -1)])

    state.state["indexes_dirty"] = False
    return True

def setup_database():
    """ Connect to database (MongoDB), retrying until reachable.
        If program closes before connection is established, returns False.
    """
    backoff = 1.0 # seconds before retrying connection. 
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
            
            client.admin.command("ping") # Check if the server is reachable. Raises exception if not.
            db = client[config.DB_NAME]
            ensure_indexes(db)
            state.state["database_client"] = client
            state.state["db"] = db
            
            if logged_waiting: # If this is more than the first time trying to connect, log that the connection is now established.
                logger.log_error("setup_database", "MongoDB connection established")
            return True
        except Exception as e:
            if client is not None: # something went wrong after creating the client, close it to avoid resource leaks.
                try:
                    client.close()
                except Exception:
                    pass
            if not logged_waiting: # we are now waiting for the database to be reachable, log it once.
                logger.log_error("setup_database", f"MongoDB unreachable or schema not ready, retrying: {e}")
                logged_waiting = True
            state.stop_event.wait(timeout=backoff)
            backoff = min(backoff + 1.0, 5.0) # add the backoff time for the next retry, up to a maximum of 5 seconds.
    return False

def cleanup_database():
    """ Closes database connection and clears state. """
    client = state.state.get("database_client")
    if client is not None:
        try:
            client.close()
        except Exception:
            pass
    state.state["database_client"] = None
    state.state["db"] = None

def setup_mqtt():
    """ Connect to MQTT.
        If program closes before connection is established, returns False.
    """
    backoff = 1.0 # seconds before retrying connection.
    logged_waiting = False
    while not state.stop_event.is_set():
        client = None
        try:
            client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
            client.reconnect_delay_set(min_delay=1, max_delay=5)
            
            client.on_connect = mqtt_handlers.on_connect
            client.on_message = mqtt_handlers.on_message
            client.on_disconnect = mqtt_handlers.on_disconnect
            
            client.connect(config.MQTT_BROKER, config.MQTT_PORT, keepalive=60) 
            mqtt_handlers.mqtt_client = client
            client.loop_start()
            
            if logged_waiting: # If this is more than the first time trying to connect, log that the connection is now established.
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
    """ Disconnect from MQTT broker and clear state. """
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
    """Initial Redis connection (non-blocking if down redis_helper auto-reconnects later)."""
    try:
        state.state["redis"] = create_redis_client()
    except Exception as e:
        state.state["redis"] = None
        logger.log_error("setup_redis", f"Redis unavailable at startup (will auto-reconnect): {e}")
    return True

def cleanup_redis():
    """Disconnect from Redis and clear state."""
    redis_client = state.state.get("redis")
    if redis_client:
        try:
            redis_client.close()
        except Exception:
            pass
    state.state["redis"] = None