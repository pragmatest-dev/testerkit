"""NiceGUI simulation entry point for the live channel-values panel test."""

from nicegui import ui

from testerkit.ui.components.channel_values import create_channel_values_panel
from testerkit.ui.components.site_scope import SiteScope

EVENTS: list[dict] = [
    {
        "event_type": "channel.started",
        "channel_id": "dmm.vout",
        "instrument_role": "dmm",
        "instrument_channel": "1",
        "uut_pin": "TP1",
        "site_index": index,
        "run_id": site,
        "unit": "V",
    }
    for index, site in enumerate(("left", "right"))
]
# Each site has a run of its own, whose name for the site the panel shows.
SCOPE = SiteScope(lambda run_id: run_id or "")


class _ReplayStore:
    """An event store that replays the prepared events to a subscriber at once."""

    def on_event(self, callback, *, event_type=None, **_kwargs):
        for event in EVENTS:
            if event["event_type"] == event_type:
                callback(event)
        return lambda: None


@ui.page("/panel")
def panel_page() -> None:
    create_channel_values_panel(_ReplayStore(), scope=SCOPE)  # type: ignore[arg-type]


ui.run(storage_secret="simulated secret")
