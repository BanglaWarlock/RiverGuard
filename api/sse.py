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
3. If Redis was down and recovers, /stream reconnects automatically.
"""

import json
import time

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from redis.exceptions import RedisError

import config
import connections
import logger

router = APIRouter()


@router.get("/stream")
async def stream(request: Request):
    """Live feed of everything the parser publishes to Redis."""
    redis_client = await connections.ensure_redis()
    if redis_client is None:
        raise HTTPException(
            status_code=503,
            detail="Redis not connected - live stream unavailable",
        )

    return StreamingResponse(
        event_generator(request, redis_client),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",    # never cache a live stream
            "X-Accel-Buffering": "no",     # tell nginx not to buffer, if proxied
        },
    )


async def event_generator(request, redis_client):
    """
    Yields SSE events forever. One generator runs per connected browser.

    When the browser disconnects (or Redis drops), the finally-block closes
    the pubsub subscription cleanly so connections never leak.
    """
    pubsub = redis_client.pubsub()
    try:
        await pubsub.psubscribe("riverguard:*")
    except (RedisError, OSError) as e:
        logger.log_error("stream", f"Redis subscribe failed: {e}")
        await connections.invalidate_redis(redis_client)
        try:
            await pubsub.aclose()
        except Exception:
            pass
        return

    last_keepalive = time.monotonic()

    try:
        while True:
            try:
                message = await pubsub.get_message(
                    ignore_subscribe_messages=True, timeout=1.0
                )
            except (RedisError, OSError) as e:
                logger.log_error("stream", f"Redis connection lost mid-stream: {e}")
                await connections.invalidate_redis(redis_client)
                return

            if message is not None and message["type"] == "pmessage":
                raw = message["data"]
                if isinstance(raw, bytes):
                    raw = raw.decode("utf-8", errors="replace")

                try:
                    envelope = json.loads(raw)
                except json.JSONDecodeError:
                    continue

                channel = message["channel"]
                if isinstance(channel, bytes):
                    channel = channel.decode()
                envelope["channel"] = channel.split(":", 1)[-1]

                yield f"data: {json.dumps(envelope)}\n\n"
                last_keepalive = time.monotonic()

            elif time.monotonic() - last_keepalive >= config.KEEPALIVE_SECONDS:
                yield ": keepalive\n\n"
                last_keepalive = time.monotonic()

            if await request.is_disconnected():
                return

    finally:
        try:
            await pubsub.aclose()
        except Exception:
            pass