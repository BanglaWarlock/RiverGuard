"""
Written by Aqib-Al-Mohiuddin
Written as part of a Research Assistant project at Swinburne University of Technology, Sarawak.

Shared runtime state - variables that are shared between files.

  "db":     pymongo database handle (REST endpoints)
  "redis":  async redis client (SSE endpoint; auto-reconnected if down)
  "mongo":  the MongoClient (kept so cleanup can close it)
"""

import threading

stop_event = threading.Event()

state = {
    "db": None,
    "redis": None,
    "mongo": None,
}