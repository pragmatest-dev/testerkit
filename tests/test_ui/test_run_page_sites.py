"""The run page of a multi-site launch: which sites it shows, and their rows put together."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from testerkit.analysis.steps_query import StepRow
from testerkit.data.models import RunSummary
from testerkit.ui.pages.results import detail

_T = datetime(2026, 1, 1, tzinfo=UTC)


def _run(run_id: str, index: int, name: str | None = None, **fields: Any) -> RunSummary:
    return RunSummary(test_run_id=run_id, site_index=index, site_name=name, **fields)


_LEFT, _RIGHT, _THIRD = _run("a", 0, "left"), _run("b", 1, "right"), _run("c", 2)
_LAUNCH = [_LEFT, _RIGHT, _THIRD]


def _shown(site: str) -> list[str]:
    runs = detail._chosen_runs(_LAUNCH, detail._run_names(_LAUNCH), "b", site)
    return [r.test_run_id for r in runs]


def test_the_address_chooses_the_sites_and_the_pages_own_run_is_the_default() -> None:
    assert _shown("") == _shown("no such site") == ["b"]
    assert _shown("all") == ["a", "b", "c"]
    assert _shown("2,left") == ["a", "c"]  # a site without a name is its index


def test_parallel_workers_of_one_unit_are_not_sites() -> None:
    workers = [_run("a", 0), _run("b", 0)]
    assert detail._sites_of(workers, workers[1]) == [workers[1]]
    assert detail._sites_of(_LAUNCH, _RIGHT) == _LAUNCH


def _data(run: RunSummary, vout: float) -> detail._RunData:
    log = {"log": f"file://d/s/{run.test_run_id}.log"}
    vectors = [
        StepRow(run_id=run.test_run_id, step_path="load", vector_index=v, inputs={"vin": v + 3})
        for v in (0, 1)
    ]
    vectors[1].outputs = log
    measured = [
        {"step_path": "load", "step_index": 0, "vector_index": v, "measurement_name": "vout"}
        | {"measurement_value": vout}
        for v in (0, 1)
    ]
    return detail._RunData(run, [], measured, detail._saved([], vectors))


def test_only_sites_with_mock_instruments_are_named() -> None:
    left = _data(_LEFT, 3.3)
    right = _data(_RIGHT, 2.9)
    sites = {"a": "left", "b": "right"}
    assert detail._mock_text([left, right], sites) == ""
    right = right._replace(mocked_roles=("dmm", "psu"))
    assert detail._mock_text([right], {}) == "Mock instruments: dmm, psu"
    assert detail._mock_text([left, right], sites) == "Mock instruments: dmm, psu (right)"


def test_the_same_step_of_every_site_is_side_by_side_and_links_to_its_own_files() -> None:
    data = [_data(_LEFT, 3.3), _data(_RIGHT, 2.9)]
    sites = {"a": "left", "b": "right"}
    rows = detail._site_meas_rows(data, sites)
    assert [(r["site"], r["saved_by"], r["value"], r["files"]) for r in rows] == [
        ("left", "load (vin=3)", "3.3", 0),
        ("right", "load (vin=3)", "2.9", 0),
        ("left", "load (vin=4)", "3.3", 1),
        ("right", "load (vin=4)", "2.9", 1),
    ]
    assert len({r["row_key"] for r in rows}) == 4
    assert rows[3]["opens"] == "load (vin=4) @ right"
    together = detail._together(data, sites).files
    assert [(f.site, f.run_id) for f in together["load (vin=4)"]] == [("left", "a"), ("right", "b")]
    assert detail._site_meas_rows(data[:1], {})[1]["opens"] == "load (vin=4)"


def test_the_launch_has_ended_when_its_last_site_has() -> None:
    ended = [_run("a", 0, ended_at=_T), _run("b", 1, ended_at=_T.replace(hour=2))]
    assert detail._ended_text([_data(r, 1.0) for r in ended]) == detail.format_datetime(
        ended[1].ended_at
    )
    assert detail._ended_text([_data(ended[0], 1.0), _data(_RIGHT, 1.0)]) == "—"
