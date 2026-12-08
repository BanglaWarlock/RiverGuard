"""
Written by Aqib-Al-Mohiuddin
Written as part of a Research Assistant project at Swinburne University of Technology, Sarawak.

Shared runtime state across parser modules.
"""

import threading

# Set by main() when Ctrl+C / SIGTERM arrives
stop_event = threading.Event()

state = {
    "db": None,               # active PyMongo database handle
    "database_client": None,  # active MongoClient
    "redis": None,            # active Redis client (lazy-reconnected if down)
    "indexes_dirty": False,   # set True after DB errors so indexes auto-recreate
    "worker_pool": None,      # PartitionedWorkerPool instance
}