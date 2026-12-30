"""Unit test for the shared runs projection SQL (run_projection.py).

This SQL is the single source of truth for the run-list projection, used by both the
local runs daemon (INSERT INTO runs_materialized) and the cloud query service. The test
pins the columns and runs the projection over a tiny in-memory measurement-grain
relation, so a drift or transcription error is caught without spawning a daemon.
"""

from __future__ import annotations

import duckdb

from testerkit.data.run_projection import DURATION_S_EXPR, runs_projection_select


def test_projection_columns_present() -> None:
    sql = runs_projection_select("some_source")
    for col in (
        "run_id",
        "filename AS file_path",
        "run_outcome AS outcome",
        "run_message AS message",
        "run_message AS message",
        "run_started_at AS started_at",
        "run_ended_at AS ended_at",
        "num_measurements",
        "num_steps",
        "uut_part_number",
        "station_hostname",
        "machine_id",
        "station_utc_offset_minutes",
        "station_timezone",
        "test_phase",
    ):
        assert col in sql, f"projection missing {col!r}"
    assert "FROM some_source" in sql
    assert "GROUP BY" in sql


def test_projection_runs_over_measurement_grain_rows() -> None:
    """Two measurement rows for one run collapse to a single run row with rollups."""
    con = duckdb.connect()
    # Minimal measurement-grain source with the columns the projection references.
    con.execute("""
        CREATE TABLE src AS
        SELECT * FROM (VALUES
            ('run1','f.parquet','sess1',0,'s',
             'SN1','PN1','A','LOT1','st1','St 1','host1',345,'Asia/Kathmandu','mach1','fix1',
             'passed', NULL, TIMESTAMP '2026-01-01 00:00:00', TIMESTAMP '2026-01-01 00:01:00',
             'measurement', [], 'prod','part1','Part 1','A','ICT','op1','Op 1','proj1',
             'c','b','r','3.12','0.4','fp',
             'idsrc','ssn','smf','smod','fsn','fmf','fmod','seq','prof', NULL),
            ('run1','f.parquet','sess1',0,'s',
             'SN1','PN1','A','LOT1','st1','St 1','host1',345,'Asia/Kathmandu','mach1','fix1',
             'passed', NULL, TIMESTAMP '2026-01-01 00:00:00', TIMESTAMP '2026-01-01 00:01:00',
             'step', [], 'prod','part1','Part 1','A','ICT','op1','Op 1','proj1',
             'c','b','r','3.12','0.4','fp',
             'idsrc','ssn','smf','smod','fsn','fmf','fmod','seq','prof', NULL)
        ) AS t(run_id, filename, session_id, site_index, site_name,
            uut_serial_number, uut_part_number, uut_revision, uut_lot_number,
            station_definition, station_name, station_hostname,
            station_utc_offset_minutes, station_timezone, machine_id, fixture_definition,
            run_outcome, run_message, run_started_at, run_ended_at,
            record_type, measurements, test_phase, part_definition, part_name, part_revision,
            station_location, operator_id, operator_name, project_name,
            git_commit, git_branch, git_remote,
            python_version, testerkit_version, env_fingerprint,
            uut_identity_source, station_serial_number, station_manufacturer, station_model,
            fixture_serial_number, fixture_manufacturer, fixture_model, sequence_id, profile_id,
            run_rehearsal)
    """)
    rows = con.execute(
        f"SELECT *, {DURATION_S_EXPR} FROM ({runs_projection_select('src')})"
    ).fetchall()
    cols = [d[0] for d in con.description]
    assert len(rows) == 1  # collapsed to one run
    row = dict(zip(cols, rows[0], strict=True))
    assert row["run_id"] == "run1"
    assert row["outcome"] == "passed"
    assert row["station_hostname"] == "host1"
    assert row["machine_id"] == "mach1"
    assert row["station_utc_offset_minutes"] == 345
    assert row["station_timezone"] == "Asia/Kathmandu"
    assert row["uut_identity_source"] == "idsrc"
    assert row["station_serial_number"] == "ssn"
    assert row["fixture_model"] == "fmod"
    assert row["sequence_id"] == "seq"
    assert row["profile_id"] == "prof"
    assert row["num_steps"] == 1
    assert row["duration_seconds"] == 60.0
    con.close()
