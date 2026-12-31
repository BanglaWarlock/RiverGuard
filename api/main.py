"""
Written by Aqib-Al-Mohiuddin
Written as part of a Research Assistant project at Swinburne University of Technology, Sarawak.

Start the program by running this file.
Creates the FastAPI app, connects to MongoDB (with startup retry backoff)
and Redis (optional, auto-reconnecting), serves the REST endpoints,
the SSE stream, and the website.

The API only READS. The API adds only the indexes its own queries
need, and only on collections that already exist (connections.ensure_api_indexes).
"""

import asyncio
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pymongo.errors import PyMongoError
import uvicorn

import config
import connections
import logger
import routes_blacklist
import routes_flood
import routes_history
import routes_nodes
import routes_topology
import sse
import state
import routes_radio


@asynccontextmanager
async def lifespan(app):
    """Startup runs before any request; yield runs the service;
    shutdown closes connections cleanly."""
    state.stop_event.clear()
    try:
        connected = await asyncio.to_thread(connections.setup_database)
        if not connected:
            raise RuntimeError("Startup aborted before MongoDB became reachable")
    except Exception as e:
        logger.log_error("lifespan", e)
        raise

    await connections.setup_redis()
    index_task = asyncio.create_task(connections.index_worker())   # waits for the parser's collections

    try:
        yield
    finally:
        state.stop_event.set()
        index_task.cancel()
        await connections.cleanup_redis()
        connections.cleanup_database()


app = FastAPI(
    title="RiverGuard API",
    description="Read-only access to the RiverGuard mesh and flood data. Times are UTC.",
    lifespan=lifespan,
)

# CORS: the website may be served from a different origin.
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_methods=["GET"],   # this service is read-only
    allow_headers=["*"],
)


@app.exception_handler(PyMongoError)
def handle_pymongo_error(request: Request, exc: PyMongoError):
    """Return a clean 503 instead of a 500 traceback during transient DB outages."""
    logger.log_error("mongodb", exc)
    return JSONResponse(
        status_code=503,
        content={"detail": "Database temporarily unavailable"},
    )


# Routers FIRST (order matters): endpoints must be registered before the
# static website mount below, or "/" would swallow them.
app.include_router(routes_nodes.router)
app.include_router(routes_topology.router)
app.include_router(routes_flood.router)
app.include_router(routes_history.router)
app.include_router(routes_blacklist.router)
app.include_router(sse.router)
app.include_router(routes_radio.router)

# # Website LAST: GET / serves web/index.html. Mounted only if the
# # folder exists - a missing website must not stop the API.
# if os.path.isdir(config.WEB_DIR):
#     app.mount("/", StaticFiles(directory=config.WEB_DIR, html=True), name="web")
    
class NoCacheStaticFiles(StaticFiles):
        """Browsers always revalidate the website files (ETag makes that a cheap 304), so a new deployment
        is picked up on the next load without version numbers in file names."""
        async def get_response(self, path, scope):
            response = await super().get_response(path, scope)
            response.headers["Cache-Control"] = "no-cache"
            return response

if os.path.isdir(config.WEB_DIR):
    app.mount("/", NoCacheStaticFiles(directory=config.WEB_DIR, html=True), name="web")
        
        
if __name__ == "__main__":
    uvicorn.run(app, host=config.API_HOST, port=config.API_PORT)