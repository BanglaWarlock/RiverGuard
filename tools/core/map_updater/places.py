"""
Written by Aqib-Al-Mohiuddin
Written as part of a Research Assistant project at Swinburne University of Technology, Sarawak.

The built-in place list (places.json: every country and about a thousand cities, each as one or more rectangles)
and the user's choice file (map_areas.txt: one line per place, first column = how detailed).

The choice file is plain text on purpose: open it in Notepad or any editor, find a place with Ctrl+F, change the
first number, save. It is rewritten by every `update-map` run (new places are added with 0, your numbers are kept,
the order is always region then name), so it never goes out of date with the built-in list.

    value kind     region         name
    0     country  Asia           Thailand
    12    country  Asia           Vietnam
    1     city     Asia           Bangkok, Thailand
    0     custom   -              My site = 110.1,1.4,110.5,1.7

value: 0 not wanted (removed at the next update) | 1 standard detail (country zoom 12, city zoom 15) | 6..15 highest zoom.
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
PLACES_FILE = os.path.join(HERE, "places.json")
STANDARD_ZOOM = {"country": 12, "city": 15, "custom": 15}
MIN_AREA_ZOOM = 6            # the world overview owns zoom 0-5
VALID_VALUES = [0, 1] + list(range(MIN_AREA_ZOOM, 16))
DEFAULT_PLACE = None          # no place line is forced on; the always-built Kuching box lives in plan.py

HEADER = """\
# RiverGuard offline map - extra detailed areas.
# Change only the FIRST column and save. Then run 0800_map_plan (shows the download size) and 0801_map_download.
#
#   0      not wanted. If it was downloaded before, it is removed at the next update.
#   1      standard detail (a country down to zoom 12 = towns and main roads, a city down to zoom 15 = every street)
#   6-15   the highest zoom you want. 15 = every street. Each step up is about 2-3 times bigger.
#
# Always included and not switchable: the whole world to zoom 5, and Kuching (a small box) to zoom 15.
# Want all of Malaysia (about 480 MB at 15)? Set its line to 15.
# Find a place: Ctrl+F in an editor, or `grep -i thailand map_areas.txt` in a terminal.
# Show what is switched on:  grep -v "^0 " map_areas.txt | grep -v "^#"      Sort by name:  sort -k4 map_areas.txt
# Own rectangle: add a line   0  custom  -  My site = min_lon,min_lat,max_lon,max_lat
#
# value  kind     region          name
"""


def load_places():
    with open(PLACES_FILE, encoding="utf-8") as f:
        data = json.load(f)
    return data["countries"] + data["cities"]


def _region(text):
    return text.replace(" ", "_")


class Entry:
    """One line of the choice file."""
    def __init__(self, value, kind, region, name, boxes):
        self.value, self.kind, self.region, self.name, self.boxes = value, kind, region, name, boxes

    @property
    def key(self):
        return (self.kind, self.name.lower())

    @property
    def is_default(self):
        return (self.kind, self.name) == DEFAULT_PLACE

    @property
    def zoom(self):
        return STANDARD_ZOOM[self.kind] if self.value == 1 else self.value

    def line(self):
        shown = f"{self.name} = " + ",".join(str(v) for v in self.boxes[0]) if self.kind == "custom" else self.name
        note = "   # default, always built" if self.is_default else ""
        value = 15 if self.is_default else self.value
        return f"{value:<7}{self.kind:<9}{_region(self.region):<16}{shown}{note}"


def parse_file(path):
    """{key: value} for known places, plus the custom lines as Entry objects. Lines that cannot be read are
    reported in `problems` (with line numbers) instead of being silently ignored."""
    values, customs, problems = {}, [], []
    if not os.path.isfile(path):
        return values, customs, problems
    with open(path, encoding="utf-8") as f:
        for number, raw in enumerate(f, 1):
            text = raw.split("#", 1)[0].strip()
            if not text:
                continue
            parts = text.split(None, 3)
            if len(parts) < 4:
                problems.append(f"line {number}: expected  value kind region name")
                continue
            try:
                value = int(parts[0])
            except ValueError:
                problems.append(f"line {number}: '{parts[0]}' is not a number (use 0, 1 or 6-15)")
                continue
            if value not in VALID_VALUES:
                problems.append(f"line {number}: {value} is not allowed (use 0, 1 or 6-15)")
                continue
            kind, region, name = parts[1], parts[2].replace("_", " "), parts[3].strip()
            if kind == "custom":
                try:
                    label, box = name.rsplit("=", 1)
                    w, s, e, n = [float(x) for x in box.split(",")]
                    assert w < e and s < n and -180 <= w and e <= 180 and -85.06 <= s and n <= 85.06
                except (ValueError, AssertionError):
                    problems.append(f"line {number}: a custom area needs  label = min_lon,min_lat,max_lon,max_lat")
                    continue
                customs.append(Entry(value, "custom", "-", label.strip(), [[w, s, e, n]]))
            else:
                values[(kind, name.lower())] = value
    return values, customs, problems


def sync(path):
    """Read the choice file, add places it does not know yet (value 0), write it back sorted, return
    (entries, problems, added_count). Never loses a number the user set."""
    places = load_places()
    values, customs, problems = parse_file(path)
    entries = [Entry(values.get((p["kind"], p["name"].lower()), 0), p["kind"], p["region"], p["name"], p["boxes"])
               for p in places]
    added = sum(1 for p in places if (p["kind"], p["name"].lower()) not in values)
    entries.sort(key=lambda e: (e.kind != "country", e.region, e.name.lower()))      # countries first, then cities
    entries += customs
    text = HEADER + "\n".join(e.line() for e in entries) + "\n"
    if problems:                     # a line the user wrote wrong: leave the file exactly as it is, so nothing is lost
        return entries, problems, added
    old = None
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as f:
            old = f.read()
    if old != text:
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as f:     # in place (a mounted file cannot be swapped)
            f.write(text)
    return entries, problems, added
