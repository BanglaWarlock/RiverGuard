"""
Written by Aqib-Al-Mohiuddin
Written as part of a Research Assistant project at Swinburne University of Technology, Sarawak.

All API configuration in one place.

Values priority:
1. Environment variable values into the operating system (e.g. Docker container environment variables, system environment variables).
2. api/.env if ran from terminal without environment variables set.
3. The default written here (assumes locally hosted services).
"""

import os
from dotenv import load_dotenv

# Reads api/.env if it exists; harmless if it doesn't
# Doesn't override existing environment variables (OS environment variables)
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"), override=False)

def _env(name, default):
    """ Value of an environment variable, or the default if it is unset OR blank.
        A blank line such as 'API_PORT=' counts as set-but-empty, so os.getenv alone
        would return '' instead of the default.
    """
    return os.getenv(name, "").strip() or default


# database (must be the same database the parser writes to)
DB_URI = _env("DB_URI", "mongodb://localhost:27017")
DB_NAME = _env("DB_NAME", "RiverGuard")

# redis (the live stream's backend)
REDIS_URL = _env("REDIS_URL", "redis://localhost:6379")

# where to host the api
API_HOST = _env("API_HOST", "0.0.0.0")
API_PORT = int(_env("API_PORT", "8000"))

# SSE keepalive: browsers and proxies drop connections that stay silent too long.
# Every N seconds of silence an SSE comment line (": keepalive") is sent.
# Browsers ignore it, but it resets those timers.
KEEPALIVE_SECONDS = max(1, int(_env("KEEPALIVE_SECONDS", "15")))

# where the website files live (web/ inside the api folder)
WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")

# CORS: the website may be served from elsewhere. Comma separated, '*' = any.
CORS_ORIGINS = [o.strip() for o in _env("CORS_ORIGINS", "*").split(",") if o.strip()]

# History endpoints: rows returned when ?limit= is not given, and the hard cap.
DEFAULT_LIMIT = max(1, int(_env("DEFAULT_LIMIT", "500")))
MAX_LIMIT = max(DEFAULT_LIMIT, int(_env("MAX_LIMIT", "5000")))
