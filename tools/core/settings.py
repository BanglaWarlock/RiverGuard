"""
Shared settings for the RiverGuard tools. Environment variables win, then the defaults below.
A blank value (VAR=) counts as unset.
"""
import os


def env(name, default):
    return os.getenv(name, "").strip() or default


DB_URI = env("DB_URI", "mongodb://riverguard-mongo:27017")
DB_NAME = env("DB_NAME", "RiverGuard")
MQTT_BROKER = env("MQTT_BROKER", "riverguard-eclipse")
MQTT_PORT = int(env("MQTT_PORT", "1883"))

# All seeded / simulated nodes belong to this network, so clear-seeded can remove its blacklists.
SEED_NETWORK = env("SEED_NETWORK", "demo-batu-kitang")
CLUSTER_NAME = "BATU-KITANG-BASIN"

# Centre of the demo cluster (the middle node, NODE-06)
CENTER_LAT = float(env("SEED_CENTER_LAT", "1.449556"))
CENTER_LNG = float(env("SEED_CENTER_LNG", "110.499617"))

DATA_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "data"))
SCENARIO_FILE = os.path.join(DATA_DIR, "scenario.json")
PREVIEW_FILE = os.path.join(DATA_DIR, "scenario_preview.html")
