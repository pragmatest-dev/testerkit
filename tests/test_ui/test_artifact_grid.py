"""The run page's grid of files: once per step, previews read when seen, type and size shown."""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from nicegui import ui
from nicegui.testing.user_simulation import user_simulation

from testerkit.analysis.steps_query import StepRow
from testerkit.ui.components import artifact_grid
from testerkit.ui.components.artifact_grid import _read_preview, files_by_step, sparkline
from testerkit.ui.components.artifact_viewer import artifact_url
from testerkit.ui.pages.results import detail

_MAIN = Path(__file__).parent / "artifact_viewer_main.py"


def _npz(**arrays: object) -> bytes:
    buffer = io.BytesIO()
    np.savez(buffer, **arrays)  # type: ignore[arg-type]
    return buffer.getvalue()


class _Store:
    """The files the page would find, by name."""

    def __init__(self, **files: bytes) -> None:
        self._files = files

    def _of(self, uri: str) -> bytes | None:
        return self._files.get(uri.rsplit("/", 1)[-1].replace(".", "_"))

    def size(self, uri: str) -> int | None:
        found = self._of(uri)
        return None if found is None else len(found)

    def read(self, uri: str) -> bytes | None:
        return self._of(uri)

    def read_range(self, uri: str, *, offset: int = 0, length: int | None = None) -> bytes | None:
        return (self._of(uri) or b"")[offset:][:length]


def test_a_sparkline_keeps_a_one_sample_spike_and_needs_two_points() -> None:
    y = np.zeros(200_000)
    y[123_456] = 5.0
    drawn = sparkline(y)
    assert ",2.0" in drawn  # the spike reaches the top of the box
    assert len(drawn) < 20_000
    assert sparkline(np.array([1.0])) == ""
    assert sparkline(np.array([np.nan, np.nan])) == ""


def test_a_preview_shows_what_the_file_holds(monkeypatch: pytest.MonkeyPatch) -> None:
    store = _Store(
        trace_npz=_npz(Y=[0.0, 1.0], t0="", dt=1.0),
        iv_npz=_npz(x=[0.0, 1.0], y=[0.0, 2.0]),
        broken_npz=b"not an archive",
        shot_bin=b"\x89PNG\r\n\x1a\n" + b"0" * 80,
        run_log=b"one\ntwo\nthree",
        raw_tdms=b"TDSm",
    )
    monkeypatch.setattr(artifact_grid, "get_filestore", lambda: store)

    def seen(name: str) -> tuple[str, bool, str]:
        p = _read_preview("run-1", f"file://2026-01-01/s/{name}")
        return p.kind, bool(p.svg), p.text

    assert seen("trace.npz") == ("waveform", True, "")
    assert seen("iv.npz") == ("waveform", True, "")
    assert seen("broken.npz") == ("waveform", False, "")
    assert seen("shot.bin") == ("image", False, "")
    assert seen("run.log") == ("text", False, "one\ntwo\nthree")
    assert seen("raw.tdms") == ("download", False, "")
    assert seen("gone.log") == ("text", False, "")


def test_every_saved_file_is_listed_once_under_the_step_and_vector_that_saved_it() -> None:
    def row(path: str, vector: int | None, saved: dict[str, Any], **fields: Any) -> StepRow:
        return StepRow(step_path=path, vector_index=vector, outputs=saved, **fields)

    v3, v5 = {"vin": 3.3}, {"vin": 5.0}
    groups = files_by_step(
        [
            row("sweep", None, {"trace": "file://d/s/b.npz"}),  # a step's row: its last vector's
            row("sweep", 0, {"trace": "file://d/s/a.npz", "v": 1.0}, inputs=v3),
            row("sweep", 1, {"trace": "file://d/s/b.npz"}, inputs=v5),
            row("sweep", 1, {"trace": "file://d/s/c.npz"}, inputs=v5, step_retry=1, vector_retry=1),
            row("sweep", 1, {"trace": "file://d/s/d.npz"}, inputs=v5, step_retry=1, vector_retry=2),
            row("rerun", None, {"trace": "file://d/s/e.npz"}, step_retry=1),
            row("no_measurement", 0, {"log": "file://d/s/run.log"}, measurement_count=0),
            row("nothing_saved", 0, {"v": 1.0}),
        ]
    )
    assert {step: [(f.name, f.uri) for f in found] for step, found in groups.items()} == {
        "sweep (vin=3.3)": [("trace", "file://d/s/a.npz")],
        "sweep (vin=5)": [("trace", "file://d/s/b.npz")],
        "sweep (vin=5), vector retry 1": [("trace", "file://d/s/c.npz")],
        "sweep (vin=5), vector retry 2": [("trace", "file://d/s/d.npz")],
        "rerun, step retry 1": [("trace", "file://d/s/e.npz")],
        "no_measurement": [("log", "file://d/s/run.log")],
    }


def test_a_stored_file_is_fetched_from_the_store_so_it_opens_during_the_run() -> None:
    assert artifact_url("run-1", "file://2026-01-01/s/a b.png") == (
        "/files-static/2026-01-01/s/a%20b.png"
    )
    for held_by_the_run in ("channel://v?session=s", "file://_ref/old.png"):
        assert artifact_url("run-1", held_by_the_run).startswith("/api/runs/run-1/ref?uri=")


def test_a_whole_channel_is_never_read_for_a_preview(monkeypatch: pytest.MonkeyPatch) -> None:
    def loads(*_a: object) -> None:
        raise AssertionError("the channel was loaded")

    monkeypatch.setattr(artifact_grid, "load_artifact_ref", loads)
    assert _read_preview("run-1", "channel://v_sense?session=S").svg == ""


async def test_a_file_is_one_card_per_step_and_is_read_when_it_is_seen(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = _Store(trace_npz=_npz(Y=[0.0, 1.0], t0="", dt=1.0), raw_tdms=b"TDSm")
    monkeypatch.setattr(artifact_grid, "get_filestore", lambda: store)
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/grid")
        await user.should_see("test_ripple", retries=50)
        cards = list(user.find(kind=ui.card).elements)
        assert len(cards) == 2  # the step's two rows list the same two files
        await user.should_not_see("Waveform ·")  # nothing is read yet
        for element in list(user.client.elements.values()):  # type: ignore[union-attr]
            if element.tag == "q-intersection":
                for listener in element._event_listeners.values():
                    element._handle_event({"listener_id": listener.id, "args": None})
        await user.should_see("Waveform ·", retries=50)
        await user.should_see("File · 4 B", retries=50)

        await user.open("/no-files")
        await user.should_see("This run saved no files.", retries=50)

        await user.open("/filtered?step=b")
        await user.should_see("left: two", retries=50)
        await user.should_see("right: two")
        await user.should_not_see("one")

        await user.open("/filtered?step=b @ right")  # what a measurement of one site opens
        await user.should_see("right: two", retries=50)
        await user.should_not_see("left: two")


def test_a_measurement_counts_what_its_own_vector_saved_and_captures_are_not_files() -> None:
    def row(vector: int | None, **saved: Any) -> StepRow:
        inputs = {"vin": 3.3 if vector == 0 else 5.0}
        return StepRow(step_path="sweep", vector_index=vector, inputs=inputs, outputs=saved)

    ripple = "channel://ripple?session=S&sample_offset=0"
    saved = detail._saved(
        [row(None)], [row(0, log="file://d/s/a.log"), row(1, ripple=ripple, all="channel://v")]
    )
    measured = [{"step_path": "sweep", "vector_index": v, "measurement_name": "v"} for v in (0, 1)]
    rows = detail._build_meas_rows(measured, saved)
    assert [(r["saved_by"], r["files"], r["captures"]) for r in rows] == [
        ("sweep (vin=3.3)", 1, 0),
        ("sweep (vin=5)", 0, 1),
    ]
    assert len({r["row_key"] for r in rows}) == 2
