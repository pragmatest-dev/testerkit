"""NiceGUI simulation entry point for the artifact viewer's link notice."""

from nicegui import ui

from testerkit.data.ref import LinkNotice
from testerkit.ui.components import artifact_viewer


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


ui.run(storage_secret="simulated secret")
