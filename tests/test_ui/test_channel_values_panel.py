"""The live Channels tab keeps one row per stream: two sites that write the same name and
wiring show two rows, each with its own value (Y218 (104))."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from nicegui import ui
from nicegui.testing.user_simulation import user_simulation

from testerkit.data.channels.models import ChannelSample, wiring_tag
from testerkit.ui.shared.event_binding import _emit_to_signals, reset_channel_signals

_MAIN = Path(__file__).parent / "channel_values_panel_main.py"


def _sample(site_index: int, value: float) -> ChannelSample:
    return ChannelSample(
        channel_id="dmm.vout",
        received_at=datetime.now(UTC),
        value=value,
        wiring=wiring_tag("dmm", "1", "TP1", str(site_index)) or "",
    )


async def test_two_sites_of_one_name_and_wiring_show_two_rows_with_their_own_values() -> None:
    reset_channel_signals()
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/panel")
        await user.should_see("left", retries=50)
        await user.should_see("right")
        _emit_to_signals(_sample(0, 1.5))
        _emit_to_signals(_sample(1, 7.25))
        await user.should_see("1.5", retries=50)
        await user.should_see("7.25", retries=50)
        labels = [label.text for label in user.find(ui.label).elements]
        assert labels.count("dmm.vout") == 2
