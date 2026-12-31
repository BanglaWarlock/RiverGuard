"""
Written by Aqib-Al-Mohiuddin
Written as part of a Research Assistant project at Swinburne University of Technology, Sarawak.

The reporter's only memory: the last local day it reported, as a date (YYYY-MM-DD), in state/last_report.txt.
The container mounts reporter/state, so the file survives restarts and rebuilds. It is written only after a
day's email was accepted by the mail server, so a crash or an outage repeats a day instead of losing it.

An old-format file (a time stamp from the previous reporter) is ignored on purpose: the first run then works
out where to start from the data itself.
"""
import datetime
import os
import re


def _path(state_dir):
    return os.path.join(state_dir, "last_report.txt")


def read_last_day(state_dir):
    """The last reported local day, or None (no file, or an old-format file)."""
    try:
        with open(_path(state_dir), encoding="utf-8") as f:
            text = f.read().strip()
    except OSError:
        return None
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return None
    try:
        return datetime.date.fromisoformat(text)
    except ValueError:
        return None


def write_last_day(state_dir, day):
    os.makedirs(state_dir, exist_ok=True)
    tmp = _path(state_dir) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(day.isoformat())
    os.replace(tmp, _path(state_dir))     # atomic: never a half-written file
