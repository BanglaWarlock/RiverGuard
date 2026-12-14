"""
Written by Aqib-Al-Mohiuddin
Written as part of a Research Assistant project at Swinburne University of Technology, Sarawak.

All configuration in one place.
Defaults assume localhosted service and port.

Precedence (highest wins):
1. a real environment variable
2. a line in parser/.env
3. the default written here
"""
import os
from dotenv import load_dotenv

# Reads .env if it exists; harmless if it doesn't
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"), override=False)

# database
DB_URI = os.getenv("DB_URI", "mongodb://localhost:27017")
DB_NAME = os.getenv("DB_NAME", "RiverGuard")

# mqtt
MQTT_BROKER = os.getenv("MQTT_BROKER", "localhost")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))
MQTT_SHARE_GROUP = os.getenv("MQTT_SHARE_GROUP", "riverguard-parsers").strip()

# redis: ONE channel for every event type (telemetry, route, flood, blacklist).
# The API is the only subscriber and tells event types apart by data.event.
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379")
REDIS_CHANNEL = os.getenv("REDIS_CHANNEL", "riverguard:events")

# network name recorded for blacklist policies that arrive without a network
# (the hardware contract's original topic mesh/control/blacklist has none)
DEFAULT_NETWORK = os.getenv("DEFAULT_NETWORK", "default").strip() or "default"

# worker pool (fixed thread count + bounded per-worker buffer)
PARSER_WORKERS = max(1, int(os.getenv("PARSER_WORKERS", "4")))
PARSER_QUEUE_MAX = max(50, int(os.getenv("PARSER_QUEUE_MAX", "500")))