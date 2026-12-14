"""
Written by Aqib-Al-Mohiuddin
Written as part of a Research Assistant project at Swinburne University of Technology, Sarawak.

MQTT side of the parser: subscriptions, topic -> handler routing, and the
hand-off from paho's network thread to the partitioned worker pool.

Topics (see docs/PARSER_AND_DATABASE_DESIGN.md for the full contract):

    mesh/{node}/telemetry              hardware contract    QoS 1  shared
    mesh/route/{node}                  hardware contract    QoS 0  shared
    mesh/control/blacklist             hardware contract    QoS 0  retained  -> network "default"
    flood/{node}/data                  our extension        QoS 1  shared
    mesh/control/{network}/blacklist   proposed extension   QoS 0  retained

Shared subscriptions ($share/<group>/...) let several parser instances split
the load. Retained messages are NOT delivered to shared subscribers, so the
blacklist topics are subscribed normally (every instance receives them; the
unique (network, v, sequence) key in the database makes that harmless).
"""
import json

import config
import database_helper as db_helper
import message_handler
import state
import logger

mqtt_client = None

# (topic filter, QoS, shared?)
BASE_SUBSCRIPTIONS = [
    ("mesh/+/telemetry", 1, True),
    ("mesh/route/+", 1, True),
    ("flood/+/data", 1, True),
    ("mesh/control/blacklist", 1, False),       # retained -> must not be shared
    ("mesh/control/+/blacklist", 1, False),     # retained, one per network
]


def _format_topic(topic, shared):
    if shared and config.MQTT_SHARE_GROUP:
        return f"$share/{config.MQTT_SHARE_GROUP}/{topic}"
    return topic


def on_connect(client, userdata, flags, reason_code, properties=None):
    global mqtt_client
    mqtt_client = client
    if reason_code.is_failure:
        logger.log_error("on_connect", f"MQTT connect refused ({reason_code})")
        return
    for topic, qos, shared in BASE_SUBSCRIPTIONS:
        client.subscribe(_format_topic(topic, shared), qos=qos)


def on_disconnect(client, userdata, disconnect_flags, reason_code, properties=None):
    if reason_code.is_failure:
        logger.log_error("on_disconnect", f"Unexpected disconnect ({reason_code}) - paho will auto-reconnect")


def _extract_partition_key(topic):
    """Messages for the same node always go to the same worker thread, which
    preserves per-node order while different nodes run in parallel."""
    parts = topic.split("/")
    if len(parts) == 3 and parts[0] == "mesh" and parts[2] == "telemetry":
        return parts[1]
    if len(parts) == 3 and parts[0] == "mesh" and parts[1] == "route":
        return parts[2]
    if len(parts) == 3 and parts[0] == "flood" and parts[2] == "data":
        return parts[1]
    return "__control__"


def on_message(client, userdata, msg):
    """Fast, non-blocking handoff from paho's network thread to the worker pool."""
    try:
        payload = msg.payload.decode("utf-8", errors="replace").strip()
        received_at = db_helper.utcnow()
        pool = state.state.get("worker_pool")
        if pool is not None:
            pool.submit(_extract_partition_key(msg.topic), (msg.topic, payload, received_at))
        else:
            process_message(msg.topic, payload, received_at)
    except Exception as e:
        logger.log_error("on_message", e)


def _network_name(topic_parts, data):
    """Which network a blacklist policy belongs to.
    mesh/control/{network}/blacklist -> the topic segment
    mesh/control/blacklist           -> optional payload field 'network', else the default
    An empty segment (mesh/control//blacklist) also falls back to the default."""
    name = topic_parts[2] if len(topic_parts) == 4 else data.get("network")
    if isinstance(name, str) and name.strip():
        return name.strip()[:64]
    return config.DEFAULT_NETWORK


def process_message(topic, payload, received_at=None):
    """Decode JSON and dispatch to the matching message_handler function."""
    if not payload:
        return      # an empty message clears a retained message; it is not data
    parts = topic.split("/")
    try:
        data = json.loads(payload)
    except json.JSONDecodeError as e:
        logger.log_error("json_loader", f"{topic}: {e}")
        return
    if not isinstance(data, dict):
        logger.log_error("json_loader", f"{topic}: payload is not a JSON object")
        return
    try:
        # mesh/{node}/telemetry
        if len(parts) == 3 and parts[0] == "mesh" and parts[2] == "telemetry":
            message_handler.handle_mesh_telemetry(parts[1], data, received_at)
        # mesh/route/{node}
        elif len(parts) == 3 and parts[0] == "mesh" and parts[1] == "route":
            message_handler.handle_mesh_route(parts[2], data, received_at)
        # flood/{node}/data
        elif len(parts) == 3 and parts[0] == "flood" and parts[2] == "data":
            message_handler.handle_flood_data(parts[1], data, received_at)
        # mesh/control/blacklist  or  mesh/control/{network}/blacklist
        elif (parts[:2] == ["mesh", "control"] and parts[-1] == "blacklist"
              and len(parts) in (3, 4)):
            message_handler.handle_mesh_blacklist(_network_name(parts, data), data, received_at)
        else:
            logger.log_error("no route", topic)
    except Exception as e:
        logger.log_error("mqtt_handler", e)