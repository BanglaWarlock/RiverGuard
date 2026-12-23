"""
Written by Aqib-Al-Mohiuddin
Written as part of a Research Assistant project at Swinburne University of Technology, Sarawak.

Minimal error logger: appends timestamped lines to logs/parser_errors.log.
Console output is removed for deployment. Thread-safe across worker pool threads,
and self-healing if the log file or directory is deleted while running.
"""

import datetime
import os
import threading

LOG_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs") # directory relative path
LOG_FILE = os.path.join(LOG_DIR, "parser_errors.log") # file name
_log_lock = threading.Lock()

def log_error(source, error):
    """Append one timestamped error line. Never raises."""
    try:
        with _log_lock:
            os.makedirs(LOG_DIR, exist_ok=True)
            with open(LOG_FILE, "a", encoding="utf-8") as f:
                f.write(f"{datetime.datetime.now(datetime.timezone.utc).isoformat()} [{source}] {error}\n")
    except Exception:
        pass   # logging must never be the thing that crashes the program