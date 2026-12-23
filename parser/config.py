"""
Written by Aqib-Al-Mohiuddin
Written as part of a Research Assistant project at Swinburne University of Technology, Sarawak.

All configuration in one place.
Defaults assume localhosted service and port.

Values priority:
1. Environment variable values into the operating system (e.g. Docker container environment variables, system environment variables).
2. parser/.env if ran from terminal without environment variables set.
3. The default written here
"""
import os
from dotenv import load_dotenv

# Reads .env if it exists; harmless if it doesn't
# Doesn't override existing environment variables (OS environment variables)
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"), override=False)

def _env(name, default):
    """ Value of an environment variable, or the default if it is unset OR blank.
        A blank line such as 'MQTT_PORT=' counts as set-but-empty, so os.getenv alone
        would return '' instead of the default.
    """
    return os.getenv(name, "").strip() or default

# database
DB_URI = _env("DB_URI", "mongodb://localhost:27017")
DB_NAME = _env("DB_NAME", "RiverGuard")

# mqtt
MQTT_BROKER = _env("MQTT_BROKER", "localhost")
MQTT_PORT = int(_env("MQTT_PORT", "1883"))
# Unset -> default group. Set but blank -> no shared subscription (single parser instance).
MQTT_SHARE_GROUP = os.getenv("MQTT_SHARE_GROUP", "riverguard-parsers").strip()

# Redis
REDIS_URL = _env("REDIS_URL", "redis://localhost:6379")
REDIS_CHANNEL = _env("REDIS_CHANNEL", "riverguard:events")

# Network name to use when blacklist topic without a network name is received.
DEFAULT_NETWORK = _env("DEFAULT_NETWORK", "default")

# worker pool (fixed thread count + bounded per-worker buffer)
# max() sets a minimum, the pool clamps the same values again.
PARSER_WORKERS = max(1, int(_env("PARSER_WORKERS", "4")))
PARSER_QUEUE_MAX = max(50, int(_env("PARSER_QUEUE_MAX", "500")))