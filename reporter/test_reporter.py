"""Tests for the reporter: mongomock + a fake mail transport. Run: python -m pytest test_reporter.py -q"""
import datetime
import io
import os
import random
import zipfile
from zoneinfo import ZoneInfo

import mongomock
import pytest

import config as config_mod
import mailer
import service
import state_store
import windows

TZ = ZoneInfo("Asia/Kuching")          # UTC+8
D = datetime.datetime


class FakeTransport:
    def __init__(self, fail_after=None):
        self.sent, self.fail_after = [], fail_after

    def send(self, msg):
        if self.fail_after is not None and len(self.sent) >= self.fail_after:
            raise mailer.SendError("SMTPServerDisconnected: test")
        self.sent.append(msg)


def make_cfg(tmp_path, **over):
    env = {"DB_URI": "x", "SMTP_USER": "u@example.org", "SMTP_PASS": "secret-pass", "RECIPIENTS": "a@example.org, b@example.org",
           "STATE_DIR": str(tmp_path / "state"), "REPORT_TIME": "00:10"}
    env.update(over)
    return config_mod.load(env)


@pytest.fixture
def db():
    d = mongomock.MongoClient().db
    return d


def local(y, m, d, h=0, mi=0):
    """A local (UTC+8) wall time as the naive UTC datetime the database stores."""
    return windows.to_utc_naive(D(y, m, d, h, mi, tzinfo=TZ))


def add_day(db, y, m, d, nodes=("NODE-01", "NODE-02"), n=6):
    for nid in nodes:
        for i in range(n):
            t = local(y, m, d, 1 + i)
            db.telemetry.insert_one({"node_id": nid, "timestamp": t, "sequence": i, "sf": 7, "tx_packets": i, "rx_packets": i,
                                     "tx_bytes": i * 10, "rx_bytes": i * 10, "uptime_minute": i})
            db.flood_readings.insert_one({"node_id": nid, "timestamp": t, "sequence": i, "wl_mm": 100.0 + i * 10, "rain_mmph": float(i),
                                          "temp_c": 27.5, "hum_pct": 80.0, "lat": 1.5, "lng": 110.3})
        db.route_reports.insert_one({"node_id": nid, "timestamp": local(y, m, d, 2), "s": 1, "g": 5000,
                                     "r": [{"d": "NODE-09", "n": "NODE-09", "h": 1, "ri": -80, "sn": 7.5, "p": "A>B"},
                                           {"d": "GW", "n": "NODE-09", "h": 2, "ri": -80, "sn": 7.5, "p": "A>B>GW", "zz": 1}]})


def seed_nodes(db, now):
    db.nodes.insert_many([{"node_id": "NODE-01", "last_seen": now, "first_seen": now, "sf": 7,
                           "flood": {"wl_mm": 150.0, "at": now}, "routes_latest": {"s": 3, "g": 9, "at": now, "r": [{"d": "GW", "n": "GW", "h": 1}]}},
                          {"node_id": "NODE-02", "last_seen": now - datetime.timedelta(hours=30)}])


# ---- windows -------------------------------------------------------------------------------------

def test_day_bounds_are_local_midnight_in_utc():
    s, e = windows.day_bounds_utc(datetime.date(2026, 10, 14), TZ)
    assert s == D(2026, 10, 13, 16, 0) and e == D(2026, 10, 14, 16, 0)


def test_newest_reportable_day_waits_for_report_time():
    t = datetime.time(0, 10)
    assert windows.newest_reportable_day(local(2026, 10, 14, 0, 5), TZ, t) == datetime.date(2026, 10, 12)
    assert windows.newest_reportable_day(local(2026, 10, 14, 0, 10), TZ, t) == datetime.date(2026, 10, 13)
    assert windows.newest_reportable_day(local(2026, 10, 14, 15, 0), TZ, t) == datetime.date(2026, 10, 13)


def test_pending_days_catch_up_and_cap():
    d = datetime.date
    assert windows.pending_days(d(2026, 10, 10), d(2026, 10, 13), 7) == ([d(2026, 10, 11), d(2026, 10, 12), d(2026, 10, 13)], None)
    assert windows.pending_days(d(2026, 10, 13), d(2026, 10, 13), 7) == ([], None)
    days, skipped = windows.pending_days(d(2026, 9, 1), d(2026, 10, 13), 7)
    assert len(days) == 7 and days[-1] == d(2026, 10, 13) and skipped[0] == d(2026, 9, 2)


def test_next_run():
    t = datetime.time(0, 10)
    assert windows.next_run_utc(local(2026, 10, 14, 0, 5), TZ, t) == local(2026, 10, 14, 0, 10)
    assert windows.next_run_utc(local(2026, 10, 14, 0, 10), TZ, t) == local(2026, 10, 15, 0, 10)


# ---- config --------------------------------------------------------------------------------------

def test_config_validation(tmp_path):
    with pytest.raises(config_mod.ConfigError):
        make_cfg(tmp_path, REPORT_TIME="25:00")
    with pytest.raises(config_mod.ConfigError):
        make_cfg(tmp_path, REPORT_TIMEZONE="Mars/Base")
    with pytest.raises(config_mod.ConfigError):
        make_cfg(tmp_path, SMTP_SECURITY="tls13")
    c = make_cfg(tmp_path)
    assert c.recipients == ["a@example.org", "b@example.org"] and "secret-pass" not in repr(c)


# ---- state ---------------------------------------------------------------------------------------

def test_state_roundtrip_and_old_format(tmp_path):
    sd = str(tmp_path / "s")
    assert state_store.read_last_day(sd) is None
    state_store.write_last_day(sd, datetime.date(2026, 10, 13))
    assert state_store.read_last_day(sd) == datetime.date(2026, 10, 13)
    open(os.path.join(sd, "last_report.txt"), "w").write("2026-10-13T00:00:00")   # old reporter's format
    assert state_store.read_last_day(sd) is None


# ---- a normal day --------------------------------------------------------------------------------

def attachments(msg):
    return {p.get_filename(): p.get_payload(decode=True) for p in msg.iter_attachments()}


def zip_files(msg):
    """The single attached zip -> {csv name: bytes}."""
    atts = attachments(msg)
    assert len(atts) == 1
    (name, data), = atts.items()
    assert name.endswith(".zip")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return name, {n: z.read(n) for n in z.namelist()}


def test_one_day_report(tmp_path, db):
    cfg = make_cfg(tmp_path)
    now = local(2026, 10, 14, 0, 10)
    add_day(db, 2026, 10, 13)
    add_day(db, 2026, 10, 12, nodes=("NODE-01",))            # other day: must not leak in
    seed_nodes(db, now)
    tr = FakeTransport()
    assert service.report_day(db, cfg, tr, datetime.date(2026, 10, 13), now) == 1
    msg = tr.sent[0]
    assert msg["Subject"] == "RiverGuard daily report 2026-10-13"
    assert msg["To"] == "a@example.org, b@example.org"
    body = msg.get_body().get_content()
    assert "telemetry.csv" in body and "12" in body and "NODE-02" not in body      # a receipt, no per-node text
    assert "2026-10-13 00:00:00 to 2026-10-14 00:00:00 (Asia/Kuching)" in body
    name, files = zip_files(msg)
    assert name == "riverguard_2026-10-13.zip"
    assert set(files) == {f"{n}.csv" for n in service.FILES}
    tel = files["telemetry.csv"].decode().splitlines()
    assert len(tel) == 13 and tel[0].startswith("timestamp_utc,timestamp_local,node_id,sequence")
    assert "2026-10-13 01:00:00" in tel[1]                                # local time column
    routes = files["route_reports.csv"].decode()
    assert len(routes.splitlines()) == 1 + 4 and "zz" in routes           # flattened; extra field kept
    assert len(files["nodes_latest.csv"].decode().splitlines()) == 3
    assert len(files["routes_latest.csv"].decode().splitlines()) == 2


def test_no_data_day_still_sends(tmp_path, db):
    cfg = make_cfg(tmp_path)
    tr = FakeTransport()
    service.report_day(db, cfg, tr, datetime.date(2026, 10, 13), local(2026, 10, 14, 1))
    assert tr.sent[0]["Subject"].endswith("NO DATA")
    assert "NO DATA was received" in tr.sent[0].get_body().get_content()
    _, files = zip_files(tr.sent[0])
    assert len(files["telemetry.csv"].decode().splitlines()) == 1          # header only


# ---- catch-up and state --------------------------------------------------------------------------

def test_catch_up_sends_one_email_per_missed_day(tmp_path, db):
    cfg = make_cfg(tmp_path)
    for d in (10, 11, 12, 13):
        add_day(db, 2026, 10, d, nodes=("NODE-01",))
    state_store.write_last_day(cfg.state_dir, datetime.date(2026, 10, 10))
    tr = FakeTransport()
    sent, problem = service.run_pending(db, cfg, tr, local(2026, 10, 14, 0, 30))
    assert problem is None and sent == [datetime.date(2026, 10, d) for d in (11, 12, 13)]
    assert [m["Subject"][-10:] for m in tr.sent] == ["2026-10-11", "2026-10-12", "2026-10-13"]
    assert state_store.read_last_day(cfg.state_dir) == datetime.date(2026, 10, 13)
    sent, _ = service.run_pending(db, cfg, tr, local(2026, 10, 14, 5))
    assert sent == [] and len(tr.sent) == 3                              # nothing twice


def test_not_due_before_report_time(tmp_path, db):
    cfg = make_cfg(tmp_path)
    state_store.write_last_day(cfg.state_dir, datetime.date(2026, 10, 12))
    tr = FakeTransport()
    sent, _ = service.run_pending(db, cfg, tr, local(2026, 10, 14, 0, 5))     # 13th not yet reportable
    assert sent == [] and not tr.sent


def test_failure_keeps_state_and_resumes(tmp_path, db):
    cfg = make_cfg(tmp_path)
    for d in (11, 12, 13):
        add_day(db, 2026, 10, d, nodes=("NODE-01",))
    state_store.write_last_day(cfg.state_dir, datetime.date(2026, 10, 10))
    tr = FakeTransport(fail_after=1)                                       # day 11 goes, day 12 fails
    sent, problem = service.run_pending(db, cfg, tr, local(2026, 10, 14, 1))
    assert sent == [datetime.date(2026, 10, 11)] and "2026-10-12" in problem
    assert state_store.read_last_day(cfg.state_dir) == datetime.date(2026, 10, 11)
    tr2 = FakeTransport()
    sent, problem = service.run_pending(db, cfg, tr2, local(2026, 10, 14, 2))
    assert problem is None and len(sent) == 2 and state_store.read_last_day(cfg.state_dir) == datetime.date(2026, 10, 13)


def test_long_outage_sends_only_recent_days(tmp_path, db):
    cfg = make_cfg(tmp_path, MAX_BACKLOG_DAYS="3")
    state_store.write_last_day(cfg.state_dir, datetime.date(2026, 9, 1))
    tr = FakeTransport()
    sent, _ = service.run_pending(db, cfg, tr, local(2026, 10, 14, 1))
    assert sent == [datetime.date(2026, 10, d) for d in (11, 12, 13)]


def test_first_run_starts_at_first_data_day(tmp_path, db):
    cfg = make_cfg(tmp_path)
    tr = FakeTransport()
    assert service.run_pending(db, cfg, tr, local(2026, 10, 14, 1)) == ([], None)      # empty db: nothing
    add_day(db, 2026, 10, 12, nodes=("NODE-01",))
    add_day(db, 2026, 10, 13, nodes=("NODE-01",))
    sent, _ = service.run_pending(db, cfg, tr, local(2026, 10, 14, 1))
    assert sent == [datetime.date(2026, 10, 12), datetime.date(2026, 10, 13)]


# ---- packing -------------------------------------------------------------------------------------

def big_csv(path, rows, header="a,b,c"):
    rnd = random.Random(1)
    with open(path, "w", newline="") as f:
        f.write(header + "\n")
        for i in range(rows):
            f.write(f"{i},{rnd.random()},{os.urandom(8).hex()}\n")        # random hex: compresses badly


def test_pack_everything_in_one_zip(tmp_path):
    a, b = tmp_path / "a.csv", tmp_path / "b.csv"
    big_csv(a, 100); big_csv(b, 100)
    out = mailer.pack([str(a), str(b)], str(tmp_path), 18, "lbl")
    assert len(out) == 1 and len(out[0]) == 1 and out[0][0].endswith("lbl.zip")
    with zipfile.ZipFile(out[0][0]) as z:
        assert sorted(z.namelist()) == ["a.csv", "b.csv"]


def test_pack_groups_files_over_several_zips(tmp_path):
    for n in "abc":
        big_csv(tmp_path / f"{n}.csv", 40000)                              # ~1.5 MB each, incompressible-ish
    out = mailer.pack([str(tmp_path / f"{n}.csv") for n in "abc"], str(tmp_path), 1.2, "lbl")
    assert len(out) > 1
    names = []
    for email in out:
        assert sum(os.path.getsize(f) for f in email) <= 1.2 * mailer.MB
        with zipfile.ZipFile(email[0]) as z:
            names += z.namelist()
    assert sorted(names) == ["a.csv", "b.csv", "c.csv"]


def test_pack_splits_one_file_too_big(tmp_path):
    p = tmp_path / "x.csv"; big_csv(p, 120000)                            # ~4.5 MB
    out = mailer.pack([str(p)], str(tmp_path), 1.0, "lbl")
    total_rows = 0
    for email in out:
        assert sum(os.path.getsize(f) for f in email) <= 1.0 * mailer.MB
        with zipfile.ZipFile(email[0]) as z:
            for n in z.namelist():
                lines = z.read(n).decode().splitlines()
                assert lines[0] == "a,b,c"                                 # every block keeps the header
                total_rows += len(lines) - 1
    assert total_rows == 120000 and len(out) > 1                          # nothing lost


def test_multi_email_subject_and_body(tmp_path):
    cfg = make_cfg(tmp_path, MAX_EMAIL_MB="1")
    big_csv(tmp_path / "a.csv", 60000); big_csv(tmp_path / "b.csv", 60000)
    tr = FakeTransport()
    n = mailer.send_report(cfg, tr, "S", "body", [str(tmp_path / "a.csv"), str(tmp_path / "b.csv")], str(tmp_path))
    assert n == len(tr.sent) > 1
    assert tr.sent[0]["Subject"] == f"S (part 1 of {n})" and "email 1 of" in tr.sent[0].get_body().get_content()


# ---- the problem notice --------------------------------------------------------------------------

def test_problem_notice_once_per_day(tmp_path):
    import reporter
    cfg = make_cfg(tmp_path)
    tr = FakeTransport()
    a = reporter.alert_once_a_day(cfg, tr, "database down", None)
    b = reporter.alert_once_a_day(cfg, tr, "database down", a)
    assert len(tr.sent) == 1 and a == b
    assert "secret-pass" not in tr.sent[0].as_string()


def test_cli_settings_error_exits_1(monkeypatch):
    import reporter
    monkeypatch.setenv("REPORT_TIME", "99:99")
    assert reporter.main(["--check"]) == 1
