"""Offline tests for the map updater (no network): places list, choice file, plan. Run from tools/core: python -m pytest tests -q"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # tools/core
from map_updater import places, plan                       # noqa: E402
from map_updater.command import human, same_spec, job_spec  # noqa: E402


def test_places_list_is_complete_and_sane():
    data = json.load(open(places.PLACES_FILE, encoding="utf-8"))
    names = {c["name"] for c in data["countries"]}
    assert {"Malaysia", "Singapore", "Thailand", "Japan", "United States of America", "Brazil"} <= names
    assert len(data["countries"]) > 200 and len(data["cities"]) > 900
    for p in data["countries"] + data["cities"]:
        assert p["boxes"], p["name"]
        for w, s, e, n in p["boxes"]:
            assert -180 <= w < e <= 180 and -85.06 <= s < n <= 85.06, p["name"]
    assert any(c["name"] == "Kuching, Malaysia" for c in data["cities"])


def test_sync_creates_sorted_file_and_keeps_values(tmp_path):
    f = str(tmp_path / "areas.txt")
    entries, problems, added = places.sync(f)
    assert not problems and added == len(entries) and all(e.value == 0 for e in entries)
    text = open(f, encoding="utf-8").read()
    text = text.replace("0      country  Asia            Thailand\n", "10     country  Asia            Thailand\n")
    text += "0      custom   -               My site = 110.1,1.4,110.5,1.7\n"
    open(f, "w", encoding="utf-8").write(text)
    entries, problems, added = places.sync(f)
    assert not problems and added == 0
    by = {e.name: e for e in entries}
    assert by["Thailand"].value == 10 and by["Thailand"].zoom == 10
    assert by["My site"].kind == "custom" and by["My site"].boxes == [[110.1, 1.4, 110.5, 1.7]]
    assert sum("My site" in l for l in open(f, encoding="utf-8") if not l.startswith("#")) == 1       # not duplicated by the rewrite


def test_bad_lines_are_reported_and_file_left_alone(tmp_path):
    f = str(tmp_path / "areas.txt")
    places.sync(f)
    bad = open(f, encoding="utf-8").read() + "5  country  Asia  Laos\nx  country  Asia  Nepal\n3 city\n0 custom - Box = 5,5,1,1\n"
    open(f, "w", encoding="utf-8").write(bad)
    entries, problems, _ = places.sync(f)
    assert len(problems) == 4
    assert open(f, encoding="utf-8").read() == bad                      # nothing rewritten, nothing lost


def test_standard_value_means_country_12_city_15(tmp_path):
    f = str(tmp_path / "areas.txt")
    places.sync(f)
    t = open(f, encoding="utf-8").read()
    t = t.replace("0      country  Asia            Vietnam\n", "1      country  Asia            Vietnam\n")
    t = t.replace("0      city     Asia            Bangkok, Thailand\n", "1      city     Asia            Bangkok, Thailand\n")
    open(f, "w", encoding="utf-8").write(t)
    jobs, _ = plan.build_plan(places.sync(f)[0])
    by = {j.name: j for j in jobs}
    assert by["Vietnam"].maxzoom == 12 and by["Bangkok, Thailand"].maxzoom == 15


def test_plan_defaults_always_present_and_cannot_be_turned_off(tmp_path):
    f = str(tmp_path / "areas.txt")
    entries, _, _ = places.sync(f)
    jobs, skipped = plan.build_plan(entries)
    assert [j.name for j in jobs] == ["World overview", "Kuching"] and all(j.default for j in jobs)
    assert (jobs[0].minzoom, jobs[0].maxzoom, jobs[1].minzoom, jobs[1].maxzoom) == (0, 5, 6, 15)
    assert not any(e.is_default for e in entries)        # Malaysia is an ordinary, optional line now
    assert "Malaysia" not in [j.name for j in jobs]


def test_plan_skips_areas_already_covered(tmp_path):
    f = str(tmp_path / "areas.txt")
    entries, _, _ = places.sync(f)
    for e in entries:
        if e.name in ("Malaysia", "Singapore", "Brunei", "Kuching, Malaysia", "Thailand"):
            e.value = 15
    jobs, skipped = plan.build_plan(entries)
    names = [j.name for j in jobs]
    assert "Thailand" in names and any(n.startswith("Malaysia") for n in names) and not {"Brunei", "Kuching, Malaysia"} & set(names)
    assert {n for n, _ in skipped} >= {"Brunei", "Kuching, Malaysia"}


def test_plan_deeper_area_wins_over_shallow_inside_it(tmp_path):
    f = str(tmp_path / "areas.txt")
    entries, _, _ = places.sync(f)
    for e in entries:
        if e.name in ("Thailand", "Bangkok, Thailand"):
            e.value = 10 if e.kind == "country" else 15
    jobs, skipped = plan.build_plan(entries)
    assert {"Thailand", "Bangkok, Thailand"} <= {j.name for j in jobs}      # city is deeper: both kept
    for e in entries:
        if e.name == "Bangkok, Thailand":
            e.value = 6
    jobs, skipped = plan.build_plan(entries)
    assert "Bangkok, Thailand" not in {j.name for j in jobs}                # shallower and inside Thailand: not needed


def test_files_are_unique_and_inside_areas_folder(tmp_path):
    f = str(tmp_path / "areas.txt")
    entries, _, _ = places.sync(f)
    for e in entries:
        if e.kind == "country" and e.name in ("France", "Fiji", "United States of America"):
            e.value = 6
    jobs, _ = plan.build_plan(entries)
    files = [j.file for j in jobs]
    assert len(files) == len(set(files)) and all(x == plan.BASE_FILE or x.startswith("areas/") for x in files)


def test_human_and_spec():
    assert human(567_000_000) == "567 MB" and human(1_098_000_000) == "1.1 GB" and human(612_000) == "612 KB"
    j = plan.Job("x", "areas/x.pmtiles", [1, 2, 3, 4], 6, 12)
    assert same_spec({"box": [1.0, 2.0, 3.0, 4.0], "minzoom": 6, "maxzoom": 12}, job_spec(j))
    assert not same_spec({"box": [1.0, 2.0, 3.0, 4.0], "minzoom": 6, "maxzoom": 13}, job_spec(j))


def test_names_lists_every_country_by_region(capsys):
    from map_updater.command import print_names
    assert print_names() == 0
    out = capsys.readouterr().out
    assert "ASIA" in out and "EUROPE" in out and "Malaysia" in out and "Thailand" in out and "Brazil" in out



def test_first_run_creates_the_full_list_all_off(tmp_path, capsys):
    from map_updater.command import list_places
    f = str(tmp_path / "data" / "map_areas.txt")
    assert list_places(f, "") == 0
    out = capsys.readouterr().out
    assert "just created" in out and os.path.isfile(f)
    entries, problems, added = places.sync(f)
    assert added == 0 and not problems and all(e.value == 0 for e in entries if not e.is_default)


def test_switching_on_kuching_adds_nothing_to_the_default(tmp_path):
    entries, _, _ = places.sync(str(tmp_path / "areas.txt"))
    for e in entries:
        if e.name == "Kuching, Malaysia":
            e.value = 15
    jobs, skipped = plan.build_plan(entries)
    assert [j.name for j in jobs] == ["World overview", "Kuching"]
    assert [n for n, _ in skipped] == ["Kuching, Malaysia"]


def test_sizes_are_remembered_between_runs(tmp_path, monkeypatch):
    from map_updater import command, pmtiles_tool as pt
    calls = []
    monkeypatch.setattr(pt, "estimate", lambda cli, key, box, lo, hi: calls.append((key, tuple(box), lo, hi)) or 1000)
    f = str(tmp_path / "areas.txt")
    jobs = plan.build_plan(places.sync(f)[0])[0]
    assert command.estimate_sizes("cli", "b1", jobs, f) == {j.file: 1000 for j in jobs} and len(calls) == len(jobs)
    command.estimate_sizes("cli", "b1", jobs, f)                       # same list: nothing asked
    assert len(calls) == len(jobs)
    jobs[1].maxzoom = 12
    command.estimate_sizes("cli", "b1", jobs, f)                       # one area changed: only that one asked
    assert len(calls) == len(jobs) + 1
    command.estimate_sizes("cli", "b2", jobs, f)                       # a newer build: everything asked again
    assert len(calls) == 2 * len(jobs) + 1
    n = len(calls)
    command.estimate_sizes("cli", "b2", jobs[:1], f)                   # a shorter list: nothing asked, nothing forgotten
    command.estimate_sizes("cli", "b2", jobs, f)
    assert len(calls) == n
