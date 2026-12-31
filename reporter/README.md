# RiverGuard reporter

A container that runs all the time and emails **one report per local day** (default 00:10, Asia/Kuching, for the
day that just ended). If it was down, it sends the missed days (up to 7), one email per day.

## What one email holds
- A short receipt as the body: the time range reported (local and UTC) and the number of rows in each file. A day
  with no data still sends, marked "NO DATA". The reporter exports data; it does not analyse it.
- ONE zip, `riverguard_<date>.zip`, with these CSV files (every time column is given in UTC and local time):

| File | Content |
|---|---|
| `telemetry.csv` | every telemetry report of the day |
| `flood_readings.csv` | every flood reading (water level, rain, temperature, humidity, GPS) |
| `route_reports.csv` | every route report, flattened to one row per route entry |
| `route_changes.csv` | the route change log (baseline and changes, with added/removed/rerouted) |
| `blacklists.csv` | blacklist policy versions, per network |
| `nodes_latest.csv` | each node's newest values **when the report was made** |
| `routes_latest.csv` | each node's newest route report **when the report was made** |

Fields the firmware adds later are not lost: they land in the `extra` column.
Size rule: if the zip is over `MAX_EMAIL_MB` (18) the files are grouped over several emails ("part 1 of 3"), and a
single CSV too big on its own is cut into row blocks that each keep the header. Nothing is dropped.

## Files
| File | Job |
|---|---|
| `reporter.py` | entry point, daemon loop, command line |
| `service.py` | report one day, find pending days, run them (the logic) |
| `windows.py` | local day -> UTC range, next run time, catch-up days (pure functions) |
| `collect.py` | all MongoDB reads |
| `csv_export.py` | rows -> CSV files |
| `summary.py` | the short email text (time range and row counts) |
| `mailer.py` | zip packing/splitting and SMTP |
| `state_store.py` | `state/last_report.txt` (last reported day) |
| `config.py` | settings from the environment, validated at start |
| `test_reporter.py` | tests (mongomock + fake mail) |

## Commands (inside the container)
- `python reporter.py` run forever (the container default)
- `python reporter.py --once` send what is due now
- `python reporter.py --day 2026-10-13` re-send one day, state untouched
- `python reporter.py --check` verify settings and database, send nothing

Helper scripts: `0700_run_reporter`, `0701_logs_reporter`, `0702_stop_reporter`, `0703_reporter_send_now`.

## Behaviour worth knowing
- The state file holds the last reported day; it moves only after the mail server accepted that day. A failure
  repeats the day (a duplicate is possible, a lost day is not).
- Database or mail trouble never stops the container: it retries every `RETRY_MINUTES` and sends at most one
  "reporter problem" email per day.
- First start with no state file: begins at the first day that has data (no run of empty emails).
- The old format of `last_report.txt` (a time stamp) is ignored on purpose; delete it or leave it.
- Secrets live only in `.env.docker` (never in git, never printed in logs).

## Tests
`pip install pytest mongomock` then `python -m pytest test_reporter.py -q`
