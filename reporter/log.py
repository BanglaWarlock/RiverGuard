"""
Written by Aqib-Al-Mohiuddin
Written as part of a Research Assistant project at Swinburne University of Technology, Sarawak.

One-line logging with a UTC time stamp, flushed at once so `docker logs` shows it live.
Never log passwords: callers pass only messages, not the config object.
"""
import datetime


def log(message):
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    print(f"{stamp} UTC [reporter] {message}", flush=True)
