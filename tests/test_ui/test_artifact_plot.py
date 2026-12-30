"""Stored waveforms, x/y captures and single channel captures become one plot."""

from __future__ import annotations

import io
from datetime import UTC, datetime
from pathlib import Path

import pyarrow as pa
import pytest
from nicegui import ui
from nicegui.testing.user_simulation import user_simulation

from testerkit.data.backends.parquet import _deserialize_ref
from testerkit.data.channels.models import ChannelDescriptor
from testerkit.data.files.serializers import _write_waveform, _write_xydata
from testerkit.data.models import Waveform, XYData
from testerkit.ui.components import artifact_viewer
from testerkit.ui.components.artifact_viewer import _capture_plot, _file_plot, _over_time

_MAIN = Path(__file__).parent / "artifact_viewer_main.py"
_WAVEFORM = Waveform(
    Y=[0.0, 1.0, 0.5], dt=1e-6, t0=datetime(2026, 1, 1, tzinfo=UTC), attributes={"unit": "V"}
)


def _stored(value: Waveform | XYData, tmp_path: Path) -> object:
    """*value* as the page reads it back from its file."""
    path = tmp_path / "capture.npz"
    if isinstance(value, Waveform):
        _write_waveform(value, path)
    else:
        _write_xydata(value, path)
    return _deserialize_ref(".npz", lambda: io.BytesIO(path.read_bytes()), "ref", fallback=None)


def test_a_stored_waveform_is_drawn_over_time_from_its_first_sample(tmp_path: Path) -> None:
    plot = _file_plot(_stored(_WAVEFORM, tmp_path))
    assert plot is not None
    assert plot.x == pytest.approx([0.0, 1.0, 2.0])
    assert (plot.y, plot.x_name, plot.y_name) == ([0.0, 1.0, 0.5], "time (µs)", "value (V)")


def test_a_stored_xy_capture_is_drawn_with_its_own_axes(tmp_path: Path) -> None:
    curve = XYData(x=[0.0, 0.7], y=[0.0, 0.02], x_name="Bias", x_unit="V", y_unit="A")
    plot = _file_plot(_stored(curve, tmp_path))
    assert plot is not None
    assert (plot.x, plot.y) == ([0.0, 0.7], [0.0, 0.02])
    assert (plot.x_name, plot.y_name) == ("Bias (V)", "y (A)")


def test_only_a_single_numeric_capture_of_a_channel_is_drawn() -> None:
    plot = _capture_plot(pa.table({"value": [[1.0, 2.0]], "sample_interval_seconds": [0.5]}))
    assert plot is not None
    assert (plot.x, plot.x_name) == ([0.0, 500.0], "time (ms)")
    assert _over_time([1.0, 2.0], 0.0).x_name == "sample"
    assert _capture_plot(pa.table({"value": [1.5]})) is None
    assert _capture_plot(pa.table({"value": [["a", "b"]]})) is None
    assert _capture_plot(pa.table({"value": [[1.0], [2.0]]})) is None


async def test_the_viewer_plots_a_waveform_file_and_a_channel_capture(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    capture = pa.table({"value": [[1.0, 2.0]], "sample_interval_seconds": [0.5]})
    scope = ChannelDescriptor(channel_id="scope.ch1", unit="V", session_id="S")
    monkeypatch.setattr(artifact_viewer, "resolve_link_notice", lambda _uri: None)
    monkeypatch.setattr(artifact_viewer, "list_channels", lambda: [scope])
    monkeypatch.setattr(
        artifact_viewer,
        "load_artifact_ref",
        lambda _run, uri: capture if uri.startswith("channel://") else _WAVEFORM,
    )
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/waveform")
        await user.should_see(kind=ui.echart, retries=50)
        (chart,) = user.find(kind=ui.echart).elements
        assert [y for _x, y in chart.options["series"][0]["data"]] == [0.0, 1.0, 0.5]

        await user.open("/capture")
        await user.should_see("Download the channel's data", retries=50)
        (chart,) = user.find(kind=ui.echart).elements
        assert chart.options["series"][0]["data"] == [[0.0, 1.0], [500.0, 2.0]]
        assert chart.options["yAxis"]["name"] == "value (V)"
