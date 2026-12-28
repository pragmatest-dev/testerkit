# data/time-zones
Checked: 9ca1bf40
Code:
- src/testerkit/cli/_time.py
- src/testerkit/cli/runs.py
- src/testerkit/ui/shared/components.py
- src/testerkit/reports/core.py
- src/testerkit/execution/run_scope.py
- src/testerkit/data/models.py
- src/testerkit/data/schemas.py
- src/testerkit/data/read_models.py
- src/testerkit/data/backends/parquet.py
- src/testerkit/models/station.py
- src/testerkit/ui/pages/metrics_page.py
Decisions: no recorded reason in the decision log; project decision "UTC everywhere on disk and in contracts; humans see local time"
Claims:
- "saves times in UTC": src/testerkit/data/schemas.py (timestamp columns with tz UTC); src/testerkit/data/models.py, _utcnow
- "use UTC too": src/testerkit/data/backends/parquet.py (date folder from started_at)
- "the computer where the browser runs": src/testerkit/ui/shared/components.py, format_datetime, local_time_init_script
- "the names of sessions and the times on a channel's charts": src/testerkit/ui/shared/timestamps.py, local_time_text, browser_zone; src/testerkit/ui/shared/components.py, format_session_label, local_time_init_script
- "the computer that makes it": src/testerkit/reports/core.py, _to_report_ts
- "read in local time, or in UTC with --utc": src/testerkit/cli/_time.py, resolve_since_until
- "Each run saves the station's offset": src/testerkit/execution/run_scope.py, station_time_at; src/testerkit/data/read_models.py, station_day_expr
- "days in the time zone of the computer that runs": src/testerkit/ui/pages/metrics_page.py, _local_midnight, _compute_instrument_utilization
- "doesn't check it": src/testerkit/data/models.py, _utcnow; no clock check in data/ or execution/
Runs:
- one run listed with TZ America/Denver, Europe/Berlin and --utc; --since 2026-12-26 with and without --utc; --utc --json
- Results page in a browser set to Europe/Berlin: 2026-12-26 04:41:19
- metrics trend --period day and the day label with timezone America/Los_Angeles; without timezone the run has the zone of the computer
- timezone Los Angeles: the message on the page
