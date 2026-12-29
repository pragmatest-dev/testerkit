"""**ACTIVE TESTS** in the sidebar lists every running run of the store, not only the runs that
this server started (#363)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from testerkit.ui.shared import layout


def test_a_run_started_elsewhere_is_active_and_a_launch_is_listed_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    launches = {"launch": SimpleNamespace(status="running")}
    monkeypatch.setattr(layout, "get_runner", lambda: SimpleNamespace(runs=launches))
    monkeypatch.setattr(layout, "get_prompt_counts_by_run", lambda: {"asking": 1})

    active = layout._get_active_runs(
        [("site-of-launch", "launch"), ("terminal", "s1"), ("asking", "s2")]
    )

    assert [(r["run_id"], r["status"]) for r in active] == [
        ("launch", "running"),
        ("asking", "prompt"),
        ("terminal", "running"),
    ]
