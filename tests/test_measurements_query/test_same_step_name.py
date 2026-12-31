"""A step is identified by its path: two calls of a sequence have steps of one name (#397)."""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

from click.testing import CliRunner

from testerkit.analysis.measurements_query import MeasurementsQuery
from testerkit.analysis.metrics import timing_stats
from testerkit.cli import main
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.run_store import RunStore
from tests.test_read_models import _Meas, _synthetic_run


def test_failures_by_measurement_have_a_row_for_each_call() -> None:
    part = f"PN-CALLS-{uuid4().hex[:8]}"
    path, _ = _synthetic_run(
        Path("."),
        [
            _Meas(name="v_rail", value=9.0, outcome="failed", step_path=step, step_index=index)
            for index, step in enumerate(["cold/rail_5v", "warm/rail_5v"])
        ],
        part=part,
        outcome="failed",
        output_dir=resolve_data_dir() / "runs" / "test-same-step-name",
    )
    notifier = RunStore()
    try:
        notifier.notify_new_run(path)
    finally:
        notifier.close()

    with MeasurementsQuery() as q:
        rows = q.pareto(uut_part_number=part)
    assert sorted((r.step_path, r.step_name, r.total_count, r.fail_count) for r in rows) == [
        ("cold/rail_5v", "rail_5v", 1, 1),
        ("warm/rail_5v", "rail_5v", 1, 1),
    ]
    assert sorted(str(r.to_bucket_dict()["bucket"]) for r in rows) == [
        "cold/rail_5v: v_rail",
        "warm/rail_5v: v_rail",
    ]
    printed = CliRunner().invoke(
        main, ["metrics", "pareto", "--group-by", "measurement", "--uut-part-number", part]
    )
    assert printed.exit_code == 0, printed.output
    assert "cold/rail_5v: v_rail" in printed.output
    assert "warm/rail_5v: v_rail" in printed.output


def test_step_times_count_both_calls() -> None:
    def row(path: str, start: str, end: str) -> dict:
        return {
            "run_id": "r1",
            "step_path": path,
            "step_name": "rail_5v",
            "step_started_at": f"2026-01-01T00:00:{start}+00:00",
            "step_ended_at": f"2026-01-01T00:00:{end}+00:00",
        }

    stats = timing_stats(
        [row("cold/rail_5v", "00", "01"), row("warm/rail_5v", "02", "12")], by="step"
    )
    assert (stats["count"], stats["max_seconds"]) == (2, 10.0)
    assert sorted(stats["per_step"]) == ["cold/rail_5v", "warm/rail_5v"]
