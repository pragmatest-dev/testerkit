"""`testerkit data promote` carries all four stores, minus data only starter runs reference.

Promotion carries the project's data in all four stores: every run except the
starter (learning) runs, and every channel slice, file and event log except the
ones only a skipped run references. Data no run references is carried.
"""

from __future__ import annotations

from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from testerkit.cli.data_cmd import _plan_data_copy, _run_refs
from testerkit.data.backends.parquet import extract_refs
from tests.test_data.real_run import write_run

_SID = "abcdef1234567890"  # session_id; short = abcdef12
_DATE = "2026-01-01"


def _build_src(tmp_path: Path) -> tuple[Path, Path]:
    """A src data_dir: a real-writer run referencing one channel + one file, both present."""
    src = tmp_path / "src"
    file_key = f"{_DATE}/{_SID}/capture.bin"
    parquet = write_run(
        src / "runs",  # the daemon's layout: <data>/runs/runs/<date>
        {
            "scope.ch1": f"channel://scope.ch1?session={_SID}",
            "capture": f"file://{file_key}",
        },
    )

    chdir = src / "channels" / _DATE
    chdir.mkdir(parents=True)
    (chdir / f"scope.ch1_{_SID[:8]}.arrow").write_bytes(b"seg")  # referenced
    (chdir / "scope.ch9_99999999.arrow").write_bytes(b"other")  # NOT referenced

    fdir = src / "files" / _DATE / _SID
    fdir.mkdir(parents=True)
    (fdir / "capture.bin").write_bytes(b"blob")
    (fdir / "capture.bin.meta.json").write_text("{}")
    return src, parquet


def test_extract_parquet_refs_finds_both_schemes(tmp_path: Path) -> None:
    _, parquet = _build_src(tmp_path)
    channels, files = extract_refs(parquet)
    assert channels == {("scope.ch1", _SID)}
    assert files == {f"{_DATE}/{_SID}/capture.bin"}


def _add_orphans(src: Path) -> None:
    """Data no run references: a channel segment, a file, and an events log."""
    (src / "channels" / _DATE / "scope.ch9_99999999.arrow").write_bytes(b"other")
    orphan = src / "files" / _DATE / "99999999-aaaa" / "orphan.bin"
    orphan.parent.mkdir(parents=True)
    orphan.write_bytes(b"x")
    ev = src / "events" / _DATE
    ev.mkdir(parents=True)
    (ev / "99999999-aaaa-bbbb-cccc-dddddddddddd-123.arrow").write_bytes(b"ev")


def _copied(plan: list) -> set[str]:
    return {c.src.name for c in plan}


def test_promote_carries_data_no_run_references(tmp_path: Path) -> None:
    src, parquet = _build_src(tmp_path)
    _add_orphans(src)
    plan = _plan_data_copy(src, tmp_path / "dst", skipped=[], kept=[_run_refs(parquet)])
    assert _copied(plan) == {
        f"scope.ch1_{_SID[:8]}.arrow",
        "scope.ch9_99999999.arrow",
        "capture.bin",
        "capture.bin.meta.json",
        "orphan.bin",
        "99999999-aaaa-bbbb-cccc-dddddddddddd-123.arrow",
    }


def test_promote_skips_data_only_starter_runs_reference(tmp_path: Path) -> None:
    src, starter = _build_src(tmp_path)
    _add_orphans(src)
    plan = _plan_data_copy(src, tmp_path / "dst", skipped=[_run_refs(starter)], kept=[])
    assert _copied(plan) == {
        "scope.ch9_99999999.arrow",
        "orphan.bin",
        "99999999-aaaa-bbbb-cccc-dddddddddddd-123.arrow",
    }


def test_promote_keeps_data_a_kept_run_also_references(tmp_path: Path) -> None:
    src, starter = _build_src(tmp_path)
    plan = _plan_data_copy(
        src, tmp_path / "dst", skipped=[_run_refs(starter)], kept=[_run_refs(starter)]
    )
    assert {"capture.bin", f"scope.ch1_{_SID[:8]}.arrow"} <= _copied(plan)


def test_promote_carries_a_runs_events_and_is_idempotent(tmp_path: Path) -> None:
    src, parquet = _build_src(tmp_path)
    ev = src / "events" / _DATE
    ev.mkdir(parents=True)
    (ev / f"{_SID}-12345.arrow").write_bytes(b"events")
    dst = tmp_path / "dst"
    plan = _plan_data_copy(src, dst, skipped=[], kept=[_run_refs(parquet)])
    assert f"{_SID}-12345.arrow" in _copied(plan)
    for item in plan:
        item.dst.parent.mkdir(parents=True, exist_ok=True)
        item.dst.write_bytes(item.src.read_bytes())
    assert _plan_data_copy(src, dst, skipped=[], kept=[_run_refs(parquet)]) == []


def test_promote_has_no_with_events_flag() -> None:
    from click.testing import CliRunner

    from testerkit.cli import main

    result = CliRunner().invoke(main, ["data", "promote", "--with-events"])
    assert result.exit_code != 0
    assert "No such option" in result.output


def test_starter_sentinels_match_the_scaffold_not_ordinary_runs(tmp_path: Path) -> None:
    """A run on what ``init`` scaffolds is starter; a run on other names is not."""
    from testerkit.cli.data_cmd import _is_starter_parquet

    def run_file(name: str, **row: str) -> Path:
        cols = {
            "part_definition": "p",
            "station_definition": "s",
            "uut_serial_number": "U1",
            "fixture_definition": "f",
        }
        cols.update(row)
        path = tmp_path / f"{name}.parquet"
        pq.write_table(pa.table({k: [v] for k, v in cols.items()}), path)
        return path

    assert _is_starter_parquet(run_file("station", station_definition="starter"))
    assert _is_starter_parquet(run_file("part", part_definition="example_part"))
    assert not _is_starter_parquet(run_file("plain"))
    assert not _is_starter_parquet(run_file("uut", uut_serial_number="UUT001"))


@pytest.mark.parametrize("field", ["run_config_uri"])
def test_promote_counts_a_file_a_run_field_links_as_the_runs(tmp_path: Path, field: str) -> None:
    src = tmp_path / "src"
    parquet = write_run(src / "runs", {}, run_fields={field: f"file://{_DATE}/{_SID}/saved"})
    fdir = src / "files" / _DATE / _SID
    fdir.mkdir(parents=True)
    (fdir / "saved").write_bytes(b"blob")

    kept = _plan_data_copy(src, tmp_path / "dst", skipped=[], kept=[_run_refs(parquet)])
    skipped = _plan_data_copy(src, tmp_path / "dst", skipped=[_run_refs(parquet)], kept=[])

    assert "saved" in _copied(kept)
    assert "saved" not in _copied(skipped)
