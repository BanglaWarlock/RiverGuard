"""
Written by Aqib-Al-Mohiuddin
Written as part of a Research Assistant project at Swinburne University of Technology, Sarawak.

The SSE (Server-Sent Events) stream: how live updates reach the website.

How REST and SSE work together:
  REST, called on page load, display current info in db.
  SSE, pushed continuously, dynamically sends update.

The stream forwards everything the parser publishes to Redis:
1. Every browser that opens /stream gets its OWN Redis subscription
     (PSUBSCRIBE riverguard:*).
2. Each Redis message becomes one SSE event.
3. If Redis goes down, the browser's connection stays open and the stream re-subscribes by itself.

Optional filters, applied here so the browser is not sent what it did not ask for:
  /stream?node_id=n1&node_id=n2     only events of these nodes (policy events have no node, so they are skipped)
  /stream?event=flood&event=route   only these event types: telemetry, route, flood, blacklist

Event shape (one JSON object per 'data:' line):
  {"node_id": "n1", "data": {"event": "flood", "payload": {...}}, "ts": "2026-12-23T14:05:00.123456", "channel": "events"}
Note: 'ts' is UTC, written by the parser without a 'Z'. The browser must append 'Z' when parsing it.
"""

import asyncio
import json
import time

from fastapi import APIRouter, Query, Request
from fastapi.responses import StreamingResponse
from redis.exceptions import RedisError

import config
import connections
import logger
import web_build

router = APIRouter(tags=["live"])


def wanted(envelope, node_ids, events):
    """ Does this event pass the browser's filters? Empty filter = everything passes. """
    if not isinstance(envelope, dict):
        return False
    if node_ids and envelope.get("node_id") not in node_ids:
        return False
    if events:
        data = envelope.get("data")
        if not isinstance(data, dict) or data.get("event") not in events:
            return False
    return True


@router.get("/stream")
async def stream(request: Request,
                 node_id: list[str] | None = Query(None, description="Only these nodes (repeat for several)"),
                 event: list[str] | None = Query(None, description="Only these event types (repeat for several)")):
    """Live feed of everything the parser publishes to Redis.
    The stream opens even if Redis is down at that moment and starts delivering once Redis is back."""
    return StreamingResponse(
        event_generator(request, set(node_id or []), set(event or [])),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",    # never cache a live stream
            "X-Accel-Buffering": "no",     # tell nginx not to buffer, if proxied
        },
    )


async def _subscribe():
    """ (client, pubsub) subscribed to riverguard:*, or (None, None) if Redis is not reachable right now. """
    client = await connections.ensure_redis()
    if client is None:
        return None, None
    pubsub = client.pubsub()
    try:
        await pubsub.psubscribe("riverguard:*")
        return client, pubsub
    except (RedisError, OSError) as e:
        logger.log_error("stream", f"Redis subscribe failed: {e}")
        await connections.invalidate_redis(client)
        try:
            await pubsub.aclose()
        except Exception:
            pass
        return None, None


async def event_generator(request, node_ids=frozenset(), events=frozenset()):
    """
    Yields SSE events forever. One generator runs per connected browser.

    The browser's connection is never closed because of Redis. If Redis drops (or is down when the
    browser connects) the generator keeps the connection open with keepalives and re-subscribes by itself.
    Events published while Redis was down are lost, so after a re-subscribe it sends one
    {"data": {"event": "resync"}} event: the website should re-fetch its data from the REST endpoints.
    """
    client = pubsub = None
    was_down = False
    yield ": connected\n\n"      # lets browsers and proxies see the stream is open straight away
    yield "data: " + json.dumps({"node_id": None, "data": {"event": "hello", "build": web_build.current()}, "channel": "api"}) + "\n\n"
    last_keepalive = time.monotonic()

    try:
        while True:
            if await request.is_disconnected():
                return

            if pubsub is None:                          # (re)connect to Redis
                client, pubsub = await _subscribe()
                if pubsub is None:
                    was_down = True
                    await asyncio.sleep(1.0)
                elif was_down:
                    was_down = False
                    yield 'data: {"node_id": null, "data": {"event": "resync"}, "channel": "api"}\n\n'
                    last_keepalive = time.monotonic()
            else:
                try:
                    message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
                except (RedisError, OSError) as e:
                    logger.log_error("stream", f"Redis connection lost mid-stream (will reconnect): {e}")
                    await connections.invalidate_redis(client)
                    try:
                        await pubsub.aclose()
                    except Exception:
                        pass
                    pubsub = None
                    was_down = True
                    continue

                if message is not None and message["type"] == "pmessage":
                    raw = message["data"]
                    if isinstance(raw, bytes):
                        raw = raw.decode("utf-8", errors="replace")
                    try:
                        envelope = json.loads(raw)
                    except json.JSONDecodeError:
                        continue
                    if wanted(envelope, node_ids, events):
                        channel = message["channel"]
                        if isinstance(channel, bytes):
                            channel = channel.decode()
                        envelope["channel"] = channel.split(":", 1)[-1]
                        yield f"data: {json.dumps(envelope)}\n\n"
                        last_keepalive = time.monotonic()

            # Nothing sent for a while (quiet network, filtered out, or Redis down): keep the connection alive.
            if time.monotonic() - last_keepalive >= config.KEEPALIVE_SECONDS:
                yield ": keepalive\n\n"
                last_keepalive = time.monotonic()

    finally:
        if pubsub is not None:
            try:
                await pubsub.aclose()
            except Exception:
                pass
