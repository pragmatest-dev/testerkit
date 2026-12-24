"""NiceGUI simulation entry point for the artifact viewer's link notice."""

from nicegui import ui

from testerkit.analysis.steps_query import StepRow
from testerkit.data.ref import LinkNotice
from testerkit.ui.components import artifact_grid, artifact_viewer
from testerkit.ui.pages.results import detail


@ui.page("/notice")
def notice_page() -> None:
    artifact_viewer._render_link_notice(
        "run-1",
        LinkNotice(
            message="this link predates wiring and matches 2 streams",
            link="channel://dmm.vout?session=S",
        ),
    )


@ui.page("/channel")
def channel_page() -> None:
    artifact_viewer._render_channel("run-1", "channel://dmm.vout?session=S", "/api/ref")


@ui.page("/waveform")
def waveform_page() -> None:
    artifact_viewer._render_waveform("run-1", "file://2026-01-01/s/capture.npz")


@ui.page("/capture")
def capture_page() -> None:
    artifact_viewer._render_channel(
        "run-1", "channel://scope.ch1?session=S&sample_offset=0", "/api/ref"
    )


@ui.page("/grid")
def grid_page() -> None:
    files = {"trace": "file://2026-01-01/s/trace.npz", "raw": "file://2026-01-01/s/raw.tdms"}
    rows = [StepRow(step_path="test_ripple", outputs=files)] * 2
    artifact_grid.render_artifact_grid("run-1", artifact_grid.files_by_step(rows))


@ui.page("/filtered")
def filtered_page() -> None:
    groups = {"a": [("one", "file://d/s/1.tdms")], "b": [("two", "file://d/s/2.tdms")]}
    detail._render_saved(ui.column(), "run-1", groups, "b", lambda _step: None, detail._FILES)


@ui.page("/no-files")
def no_files_page() -> None:
    detail._render_saved(ui.column(), "run-1", {}, "", lambda _step: None, detail._FILES)


ui.run(storage_secret="simulated secret")
