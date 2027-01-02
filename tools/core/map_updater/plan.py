"""
Written by Aqib-Al-Mohiuddin
Written as part of a Research Assistant project at Swinburne University of Technology, Sarawak.

From the choice file to the list of files to download. No network, no disk writes: easy to test.

The map is a set of small files, never one merged file:
  riverguard.pmtiles          the whole world, zoom 0-5                (default, always)
  areas/kuching.pmtiles       Kuching, zoom 6-15                       (default, always)
  areas/<place>.pmtiles       one file per switched-on rectangle, zoom 6 to its chosen top zoom
Because each area is its own file, "0 = removed at the next update" is just deleting that file, and the default
files are never touched by a change of the list.
"""
import re
from dataclasses import dataclass

from .places import MIN_AREA_ZOOM

WORLD_BOX = [-180.0, -85.051129, 180.0, 85.051129]
WORLD_MAXZOOM = 5
DEFAULT_BOX = [110.08, 1.28, 110.58, 1.78]   # Kuching, always built (the same rectangle as the 'Kuching, Malaysia' list entry)
DEFAULT_MAXZOOM = 15
BASE_FILE = "riverguard.pmtiles"
SMALL_BOX = [110.20, 1.25, 110.70, 1.75]     # --small: Kuching only, one file, zoom 0-15


@dataclass
class Job:
    name: str
    file: str            # path inside the maps folder, e.g. areas/thailand.pmtiles
    box: list
    minzoom: int
    maxzoom: int
    default: bool = False

    def spec(self):
        return {"box": self.box, "minzoom": self.minzoom, "maxzoom": self.maxzoom}


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "area"


def _inside(inner, outer):
    return inner[0] >= outer[0] and inner[1] >= outer[1] and inner[2] <= outer[2] and inner[3] <= outer[3]


def small_plan():
    return [Job("Kuching", BASE_FILE, SMALL_BOX, 0, 15, default=True)], []


def build_plan(entries):
    """Return (jobs, skipped). `skipped` lists (name, reason) for switched-on places that need no download."""
    jobs = [Job("World overview", BASE_FILE, WORLD_BOX, 0, WORLD_MAXZOOM, True),
            Job("Kuching", "areas/kuching.pmtiles", DEFAULT_BOX, MIN_AREA_ZOOM, DEFAULT_MAXZOOM, True)]
    skipped, wanted = [], []
    for e in entries:
        if e.value == 0 or e.is_default:
            continue
        for i, box in enumerate(e.boxes):
            suffix = f"-{i + 1}" if len(e.boxes) > 1 else ""
            name = e.name if len(e.boxes) == 1 else f"{e.name} (part {i + 1} of {len(e.boxes)})"
            wanted.append(Job(name, f"areas/{slug(e.kind + '-' + e.name)}{suffix}.pmtiles", list(box), MIN_AREA_ZOOM, e.zoom))
    # a rectangle already inside a kept one that goes at least as deep adds nothing
    kept = list(jobs)
    for job in sorted(wanted, key=lambda j: (-j.maxzoom, -(j.box[2] - j.box[0]) * (j.box[3] - j.box[1]))):
        cover = next((k for k in kept if _inside(job.box, k.box) and k.maxzoom >= job.maxzoom and k.minzoom <= job.minzoom), None)
        if cover:
            skipped.append((job.name, f"already inside {cover.name}"))
        else:
            kept.append(job)
    order = {id(j): n for n, j in enumerate(jobs)}
    extras = sorted((j for j in kept if id(j) not in order), key=lambda j: j.file)
    return jobs + extras, sorted(skipped)
