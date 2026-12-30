import math


def offset(lat0, lng0, east_m, north_m):
    """Lat/lng of a point east_m / north_m metres from (lat0, lng0)."""
    return (lat0 + north_m / 111_320.0,
            lng0 + east_m / (111_320.0 * math.cos(math.radians(lat0))))


def distance_m(lat1, lng1, lat2, lng2):
    dy = (lat2 - lat1) * 111_320.0
    dx = (lng2 - lng1) * 111_320.0 * math.cos(math.radians((lat1 + lat2) / 2))
    return math.hypot(dx, dy)
