"""
Written by Aqib-Al-Mohiuddin
Written as part of a Research Assistant project at Swinburne University of Technology, Sarawak.

Connect to (and disconnect from) the three external systems:
MongoDB, the MQTT broker, and Redis.
"""

import paho.mqtt.client as mqtt
from pymongo import MongoClient
import redis

import config
import state
import mqtt_handlers
import logger


def ensure_indexes(db=None):
    """Idempotently create all required indexes. Safe to call after DB recovery."""
    target_db = db if db is not None else state.state.get("db")
    if target_db is None:
        return False

    # mesh_nodes - current state
    target_db.mesh_nodes.create_index([("node_id", 1)], unique=True)
    target_db.mesh_nodes.create_index([("last_seen", -1)])

    # telemetry - raw history
    target_db.telemetry.create_index([("node_id", 1), ("timestamp", -1)])
    target_db.telemetry.create_index([("timestamp", -1)])

    # route_reports - raw history
    target_db.route_reports.create_index([("node_id", 1), ("timestamp", -1)])
    target_db.route_reports.create_index([("timestamp", -1)])

    # blacklists - policy history
    target_db.blacklists.create_index([("timestamp", -1)])
    target_db.blacklists.create_index([("v", 1), ("sequence", 1)])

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
                logger.log_error("setup_database", f"MongoDB unreachable, retrying: {e}")
                logged_waiting = True
            state.stop_event.wait(timeout=backoff)
            backoff = min(backoff * 2.0, 10.0)

    return False


def cleanup_database():
    client = state.state.get("database_client")
    if client:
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
            client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION1)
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