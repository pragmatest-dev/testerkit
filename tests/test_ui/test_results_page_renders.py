"""Regression: the Results page renders with runs present, and orphan step paths sort."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from nicegui.testing.user_simulation import user_simulation

from testerkit.ui.shared import services
from testerkit.ui.shared.services import observed_only_step_paths
from tests.test_measurements_query.test_development_rule import _ingest_failing


async def test_results_page_renders_with_runs_present() -> None:
    _ingest_failing(f"TEST-RESULTS-PAGE-{uuid4().hex[:8]}", ["production"])
    main = Path(__file__).parent / "results_page_main.py"
    async with user_simulation(main_file=main) as user:
        await user.open("/results")
        await user.should_see("Errored", retries=50)
        await user.should_not_see("No test results found.")


def test_observed_only_step_paths_sorts_none_and_aware_last_run() -> None:
    stats = {
        "a": services.TestRunStats(step_path="a", last_run=None),
        "b": services.TestRunStats(step_path="b", last_run=datetime(2026, 1, 2, tzinfo=UTC)),
        "c": services.TestRunStats(step_path="c", last_run=datetime(2026, 1, 3, tzinfo=UTC)),
    }
    with patch.object(services, "step_path_stats", return_value=stats):
        result = observed_only_step_paths([])
    assert [s.step_path for s in result] == ["c", "b", "a"]
