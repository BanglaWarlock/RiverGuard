"""
Written by Aqib-Al-Mohiuddin
Written as part of a Research Assistant project at Swinburne University of Technology, Sarawak.

Every read from MongoDB for the report, one small function each. The reporter only READS; the parser owns the collections.
Cursors are returned (not lists) so a heavy day streams to disk instead of filling memory.

Time stamps in the database are MQTT arrival time, naive UTC. Ranges are [start, end).
"""

HISTORY = ("telemetry", "flood_readings", "route_reports")


def _window(start, end):
    return {"timestamp": {"$gte": start, "$lt": end}}


def history(db, name, start, end):
    """Rows of a history collection in the window, oldest first. `_id` is left out."""
    return db[name].find(_window(start, end), {"_id": 0}).sort("timestamp", 1).batch_size(2000)


def route_changes(db, start, end):
    return history(db, "route_changes", start, end)


def blacklists(db, start, end):
    return history(db, "blacklists", start, end)






def nodes(db):
    """Every node's live document, by node id."""
    return list(db.nodes.find({}, {"_id": 0}).sort("node_id", 1))


def earliest_data(db, since):
    """The oldest time stamp at or after `since` in any history collection, or None if there is none."""
    best = None
    for name in HISTORY:
        row = db[name].find_one({"timestamp": {"$gte": since}}, {"timestamp": 1, "_id": 0}, sort=[("timestamp", 1)])
        if row and (best is None or row["timestamp"] < best):
            best = row["timestamp"]
    return best
