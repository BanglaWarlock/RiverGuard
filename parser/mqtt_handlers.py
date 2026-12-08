"""
Written by Aqib-Al-Mohiuddin
Written as part of a Research Assistant project at Swinburne University of Technology, Sarawak.

MQTT message handling logic:
Subscribes using MQTT shared subscriptions ($share/<group>/<topic>) so multiple
parser instances can scale horizontally across containers or lab machines,
and routes incoming messages into the partitioned worker pool by node_id.
"""

import datetime
import json
import config
import message_handler
import state
import logger

mqtt_client = None

# Base (topic pattern, QoS) subscriptions
BASE_SUBSCRIPTIONS = [
    ("mesh/+/telemetry", 1),
    ("mesh/route/+", 1),
    ("mesh/control/blacklist", 1),
]


def _format_topic(topic):
    if config.MQTT_SHARE_GROUP:
        return f"$share/{config.MQTT_SHARE_GROUP}/{topic}"
    return topic


def on_connect(client, userdata, flags, rc, props=None):
    global mqtt_client
    mqtt_client = client

    if rc == 0:
        for topic, qos in BASE_SUBSCRIPTIONS:
            client.subscribe(_format_topic(topic), qos=qos)
    else:
        logger.log_error("on_connect", f"MQTT connect refused (rc={rc})")


def on_disconnect(client, userdata, rc, props=None):
    if rc != 0:
        logger.log_error("on_disconnect", f"Unexpected disconnect (rc={rc}) - paho will auto-reconnect")


def _extract_partition_key(topic):
    """Route messages for the same node_id to the same worker thread."""
    parts = topic.split("/")
    if len(parts) == 3 and parts[0] == "mesh" and parts[2] == "telemetry":
        return parts[1]
    if len(parts) == 3 and parts[0] == "mesh" and parts[1] == "route":
        return parts[2]
    return "__control__"


def on_message(client, userdata, msg):
    """Fast, non-blocking handoff from paho network thread to partitioned worker pool."""
    try:
        payload = msg.payload.decode("utf-8", errors="replace").strip()
        received_at = datetime.datetime.utcnow()
        pool = state.state.get("worker_pool")
        if pool is not None:
            pool.submit(_extract_partition_key(msg.topic), (msg.topic, payload, received_at))
        else:
            process_message(msg.topic, payload, received_at)
    except Exception as e:
        logger.log_error("on_message", e)


def process_message(topic, payload, received_at=None):
    """Decode JSON and dispatch to the matching message_handler function."""
    parts = topic.split("/")

    try:
        data = json.loads(payload)
    except json.JSONDecodeError as e:
        logger.log_error("json_loader", e)
        return

    try:
        # mesh/{node}/telemetry
        if len(parts) == 3 and parts[0] == "mesh" and parts[2] == "telemetry":
            message_handler.handle_mesh_telemetry(parts[1], data, received_at)

        # mesh/route/{node}
        elif len(parts) == 3 and parts[0] == "mesh" and parts[1] == "route":
            message_handler.handle_mesh_route(parts[2], data, received_at)

        # mesh/control/blacklist
        elif len(parts) == 3 and parts[0] == "mesh" and parts[1] == "control" and parts[2] == "blacklist":
            message_handler.handle_mesh_blacklist(data, received_at)

        else:
            logger.log_error("no route", topic)

    except Exception as e:
        logger.log_error("mqtt_handler", e)