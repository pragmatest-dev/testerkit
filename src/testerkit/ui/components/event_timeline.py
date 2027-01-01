"""The kinds of events, and the switches that show or hide each of them."""

from __future__ import annotations

from collections.abc import Callable

from nicegui import ui

# Category → (color-dot class, badge bg, label)
_CATEGORIES: dict[str, tuple[str, str, str]] = {
    "session": ("bg-chart-1", "bg-chart-1/20 text-text", "Session"),
    "run": ("bg-chart-1", "bg-chart-1/20 text-text", "Run"),
    "test": ("bg-chart-2", "bg-chart-2/20 text-text", "Test"),
    "site": ("bg-chart-8", "bg-chart-8/20 text-text", "Site"),
    "sync": ("bg-chart-8", "bg-chart-8/20 text-text", "Sync"),
    "route": ("bg-chart-7", "bg-chart-7/20 text-text", "Route"),
    "instrument": ("bg-chart-3", "bg-chart-3/20 text-text", "Instrument"),
    "channel": ("bg-chart-3", "bg-chart-3/20 text-text", "Channel"),
    "warning": ("bg-warn", "bg-warn-soft text-warn", "Warning"),
    "file": ("bg-chart-6", "bg-chart-6/20 text-text", "File"),
    "prompt": ("bg-chart-5", "bg-chart-5/20 text-text", "Prompt"),
}


# The events of a test's steps and what they record share one chip.
_TEST_THINGS = frozenset({"step", "steps", "vector", "measurement", "output"})


def _category_for(event_type: str) -> str:
    """The chip of an event type (e.g. 'measurement.recorded' → 'test')."""
    thing = event_type.split(".")[0]
    return "test" if thing in _TEST_THINGS else thing


def render_kind_switches(active: set[str], on_change: Callable[[], None]) -> None:
    """One switch per kind of event; a click adds the kind to *active* or takes it out."""
    with ui.row().classes("flex-wrap gap-1").props('data-testid="event-kinds"'):
        switches: dict[str, ui.button] = {}
        for cat, (_, badge_cls, label) in _CATEGORIES.items():

            def make_toggle(c: str, b_cls: str):
                def toggle():
                    if c in active:
                        active.discard(c)
                        switches[c].classes(remove=b_cls, add="bg-sunken text-muted opacity-60")
                    else:
                        active.add(c)
                        switches[c].classes(remove="bg-sunken text-muted opacity-60", add=b_cls)
                    on_change()

                return toggle

            off = "bg-sunken text-muted opacity-60"
            switches[cat] = (
                ui.button(label, on_click=make_toggle(cat, badge_cls), color=None)
                .classes("testerkit-button")
                .classes(f"text-xs px-2 py-0.5 rounded-full {badge_cls if cat in active else off}")
                .props("flat dense")
            )


def all_kinds() -> set[str]:
    """Every kind that has a switch."""
    return set(_CATEGORIES)


def kind_shown(event_type: str, active: set[str]) -> bool:
    """Whether the switches show *event_type*: a kind without a switch always shows."""
    kind = _category_for(event_type)
    return kind in active or kind not in _CATEGORIES
