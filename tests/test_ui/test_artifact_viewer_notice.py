"""A channel link written before wiring that names several streams shows a notice and the
whole channel's link, in the artifact viewer and as marked JSON from the ref endpoint
(Y218 (92))."""

from __future__ import annotations

from pathlib import Path

from nicegui import ui
from nicegui.testing.user_simulation import user_simulation

from testerkit.api.app import _serialize_ref
from testerkit.data.ref import LinkNotice
from testerkit.ui.components.artifact_viewer import _viewer_for_uri

_MAIN = Path(__file__).parent / "artifact_viewer_main.py"
_NOTICE = LinkNotice(
    message="this link predates wiring and matches 2 streams", link="channel://dmm.vout?session=S"
)


def test_a_channel_link_opens_the_channel_viewer() -> None:
    assert _viewer_for_uri("channel://dmm.vout?session=S&sample_offset=1")[1] == "channel"


def test_the_ref_endpoint_marks_a_notice_so_it_is_not_read_as_data() -> None:
    assert _serialize_ref(_NOTICE) == {
        "kind": "link_notice",
        "message": _NOTICE.message,
        "link": _NOTICE.link,
    }


async def test_the_viewer_says_so_and_offers_the_whole_channel() -> None:
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/notice")
        await user.should_see("This link predates wiring and matches 2 streams.", retries=50)
        link = next(iter(user.find(ui.link).elements))
        assert (
            link.props["href"] == "/api/runs/run-1/ref?uri=channel%3A%2F%2Fdmm.vout%3Fsession%3DS"
        )
