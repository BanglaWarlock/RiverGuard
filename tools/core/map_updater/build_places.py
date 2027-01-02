"""
Written by Aqib-Al-Mohiuddin
Written as part of a Research Assistant project at Swinburne University of Technology, Sarawak.

DEVELOPER TOOL, not needed to run RiverGuard. Rebuilds map_places.json, the built-in list of places the map updater
can make detailed (every country plus about a thousand cities), from the free Natural Earth data:

    python map_places_build.py ne_50m_admin_0_countries.geojson ne_10m_populated_places_simple.geojson

Natural Earth is public domain (naturalearthdata.com). Each place becomes one or more rectangles, because the website
draws rectangles: a country is split into one rectangle per mainland/island group (France gets Europe, French Guiana,
Reunion ... instead of one box across the world), so far-away islands do not make the download huge.
"""
import json
import sys

PAD = 0.05            # degrees added around each rectangle
CITY_HALF = 0.25      # a city is a square 0.5 degrees wide (about 55 km)
MIN_SHARE = 0.005     # an island group smaller than this share of the largest one is left out (still on the world map)
MAX_BOXES = 12
LAT_LIMIT = 85.0


def parts_of(geometry):
    polys = geometry["coordinates"] if geometry["type"] == "MultiPolygon" else [geometry["coordinates"]]
    for poly in polys:
        ring = poly[0]
        xs, ys = [p[0] for p in ring], [p[1] for p in ring]
        yield [min(xs), min(ys), max(xs), max(ys)]


def area(b):
    return max(b[2] - b[0], 0.01) * max(b[3] - b[1], 0.01)


def overlap(a, b):
    return not (a[2] < b[0] or b[2] < a[0] or a[3] < b[1] or b[3] < a[1])


def merge(boxes):
    boxes = [list(b) for b in boxes]
    changed = True
    while changed:
        changed = False
        for i in range(len(boxes)):
            for j in range(i + 1, len(boxes)):
                if overlap(boxes[i], boxes[j]):
                    a, b = boxes[i], boxes[j]
                    boxes[i] = [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]
                    del boxes[j]
                    changed = True
                    break
            if changed:
                break
    return boxes


def pad(b, p=PAD):
    return [round(max(-180.0, b[0] - p), 3), round(max(-LAT_LIMIT, b[1] - p), 3),
            round(min(180.0, b[2] + p), 3), round(min(LAT_LIMIT, b[3] + p), 3)]


def country_boxes(geometry):
    boxes = merge(pad(b) for b in parts_of(geometry))
    boxes.sort(key=area, reverse=True)
    biggest = area(boxes[0])
    keep = [b for b in boxes if area(b) >= biggest * MIN_SHARE][:MAX_BOXES]
    return keep


def main(countries_path, places_path, out="map_places.json"):
    countries, by_iso = [], {}
    for f in json.load(open(countries_path, encoding="utf-8"))["features"]:
        p = f["properties"]
        if p["CONTINENT"] in ("Antarctica", "Seven seas (open ocean)"):
            continue
        name = p["NAME"]
        region = p["CONTINENT"]
        countries.append({"kind": "country", "name": name, "region": region, "boxes": country_boxes(f["geometry"])})
        by_iso[p["ADM0_A3"]] = (region, name)

    cities, seen = [], set()
    for f in json.load(open(places_path, encoding="utf-8"))["features"]:
        p = f["properties"]
        if (p.get("pop_max") or 0) < 500000 and not p.get("adm0cap"):
            continue
        lng, lat = p["longitude"], p["latitude"]
        region, country = by_iso.get(p["adm0_a3"], (None, p["adm0name"]))
        if region is None:
            continue
        name = f"{p['nameascii']}, {country}"
        if name in seen:
            continue
        seen.add(name)
        box = [round(lng - CITY_HALF, 3), round(max(-LAT_LIMIT, lat - CITY_HALF), 3),
               round(lng + CITY_HALF, 3), round(min(LAT_LIMIT, lat + CITY_HALF), 3)]
        cities.append({"kind": "city", "name": name, "region": region, "boxes": [box]})

    key = lambda x: (x["region"], x["name"].lower())
    data = {"source": "Natural Earth (public domain)", "countries": sorted(countries, key=key), "cities": sorted(cities, key=key)}
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(data, fh, separators=(",", ":"), ensure_ascii=True)
    print(f"{len(countries)} countries, {len(cities)} cities -> {out}")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
