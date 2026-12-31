"""The config editors' parts: what they report, and what an update leaves alone.

The example page shows every part with obviously named values. Only tests serve it.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from datetime import date
from typing import Any

import pytest
from nicegui import ui
from nicegui.testing import User
from nicegui.testing.user_simulation import user_simulation

from testerkit.ui import editor
from testerkit.ui.editor.dialogs import diff_html
from testerkit.ui.editor.marks import (
    Mark,
    calibration_timeline,
    limit_strip_svg,
    range_ruler,
)


class _State:
    """What the example page built and was told."""

    def __init__(self) -> None:
        self.parts: dict[str, Any] = {}
        self.calls: list[tuple[str, Any]] = []

    def reset(self) -> None:
        self.parts.clear()
        self.calls.clear()

    def said(self, name: str, value: Any = None) -> None:
        self.calls.append((name, value))


state = _State()

TODAY = date(2030, 6, 15)  # fixed, so the pictures do not change from day to day
READINGS = [3.3 + 0.0012 * ((n * 37) % 41 - 20) for n in range(140)]
ROWS = (
    ("example_spec_both", 3.234, 3.3, 3.366, READINGS),
    ("example_spec_high_only", None, None, 3.33, READINGS),
    ("example_spec_no_readings", 3.1, 3.3, 3.5, []),
    ("example_spec_no_limit", None, None, None, READINGS),
)
DIFF = """--- a/parts/example_part.yaml
+++ b/parts/example_part.yaml
@@ -3,3 +3,3 @@
 name: Example part
-value: 3.3  # example <comment>
+value: 3.4  # example <comment>
 unit: V
"""


def _say(name: str) -> Callable[..., None]:
    return lambda value=None: state.said(name, value)


def editor_parts(tick: bool = False) -> None:
    def undo() -> None:
        state.said("undo")
        frame.note.changed("Undone", undo=False)

    def changed(name: str, value: object = None) -> None:
        state.said(name, value)
        frame.note.changed(f"Changed {name}")
        frame.set_state(can_undo=True, can_redo=False, can_save=True)

    def pick_row(name: str) -> None:
        for other, row in rows.items():
            row.classes(add="tk-on bg-[var(--tk-accent-soft)]") if other == name else row.classes(
                remove="tk-on bg-[var(--tk-accent-soft)]"
            )
        fill_panel(name)
        frame.panel.open()

    def fill_panel(name: str) -> None:
        bodies = frame.panel.show(
            name,
            [
                editor.PanelTab(key="spec", label="Spec"),
                editor.PanelTab(key="cond", label="Conditions"),
                editor.PanelTab(key="used", label="Used by"),
                editor.PanelTab(key="yaml", label="YAML", scrolls=True),
            ],
            icon="part",
            on_rename=lambda v: changed("name", v),
        )
        assert frame.panel.actions is not None
        with frame.panel.actions:
            editor.button(icon="del", label="Delete", ghost=True, small=True)
        with bodies["spec"]:
            with ui.element("div").classes("tk-row2"):
                state.parts["low"] = editor.number_field(
                    "Low", 3.234, lambda v: changed("low", v), frame.note.refused
                )
                editor.number_field(
                    "Middle", None, lambda v: changed("middle", v), frame.note.refused, needed=True
                )
                editor.number_field("High", 3.366, lambda v: changed("high", v), frame.note.refused)
            with ui.element("div").classes("tk-row2"):
                state.parts["choice"] = editor.choice(
                    "What it is",
                    "example_kind_a",
                    ["example_kind_a", "example_kind_b"],
                    lambda v: changed("kind", v),
                )
                editor.choice(
                    "Pin",
                    "",
                    {"": "none", "EXAMPLE_PIN": "EXAMPLE_PIN"},
                    lambda v: changed("pin", v),
                    needed=True,
                )
            state.parts["seg"] = editor.segmented(
                "At the part this is an",
                "output",
                {"output": "Output", "input": "Input", "both": "Both"},
                lambda v: changed("direction", v),
            )
            state.parts["text"] = editor.text_field(
                "In the datasheet",
                "Example table",
                lambda v: changed("ref", v),
                placeholder="Table 4",
            )
        with bodies["cond"]:
            ui.label("Range on a log ruler").classes("tk-lb")
            editor.range_ruler(
                1e-4,
                1000,
                scale=(1e-6, 1e4),
                marks=[
                    editor.Mark(value=3.3, label="example mark inside"),
                    editor.Mark(value=5000, label="example mark outside"),
                ],
            )
            ui.label("Calibration").classes("tk-lb")
            editor.timeline_axis(TODAY)
            editor.calibration_timeline(date(2030, 1, 10), date(2031, 1, 10), today=TODAY)
            editor.calibration_timeline(
                date(2029, 7, 1), date(2030, 7, 1), today=TODAY, tone="warn"
            )
            editor.calibration_timeline(
                date(2029, 5, 1), date(2030, 5, 1), today=TODAY, tone="fail"
            )
            editor.calibration_timeline(None, date(2030, 12, 1), today=TODAY)
            editor.calibration_timeline(None, None, today=TODAY)
        with bodies["used"]:
            with ui.row().classes("gap-1"):
                for tone in ("", "act", "pass", "warn", "fail"):
                    editor.chip(f"example {tone or 'plain'}", tone)
            editor.button("Plain button")
            editor.button("Primary button", primary=True)
            editor.button("Small button", small=True)
        with bodies["yaml"]:
            ui.label("\n".join(f"example_line_{n}: {n}" for n in range(60))).classes(
                "tk-mono whitespace-pre"
            )

    frame = editor.EditorFrame(
        files=["example_part", "example_part_2"],
        file="example_part",
        description="Example description",
        hint="Example hint: type in any cell.",
        phone_hint="Tap a row to change it.",
        on_file=_say("file"),
        on_settings=_say("settings"),
        on_new=_say("new"),
        on_undo=undo,
        on_redo=_say("redo"),
        on_save=lambda typed: editor.save_dialog(
            [editor.FileDiff(path="parts/example_part.yaml", diff=DIFF)], _say("saved")
        ),
        on_problems=lambda: editor.problem_list(
            [
                editor.Problem(
                    text="example_spec_both needs a pin", file="example_part", kind="part"
                )
            ],
            lambda p: state.said("problem", p.text),
            before=[editor.Problem(text="example_old is incomplete", file="example_other")],
        ),
        tabs=[
            editor.Tab(key="specs", label="Specs", count=len(ROWS)),
            editor.Tab(key="pins", label="Pins"),
        ],
        on_tab=_say("tab"),
        tabs_note="builds on example_base",
    )
    state.parts["frame"] = frame
    rows: dict[str, ui.element] = {}
    with frame.list:
        for name, low, middle, high, readings in ROWS:
            row = ui.element("div").classes(
                "grid grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)_72px] items-center gap-x-2 px-3 "
                "max-[820px]:grid-cols-[minmax(0,1fr)_72px] max-[820px]:py-1 "
                "min-h-[54px] border-b border-[var(--tk-line)] cursor-pointer"
            )
            rows[name] = row
            row.on("click", lambda _, name=name: pick_row(name))
            with row:
                open_button = ui.element("button")
                open_button.classes("tk-one text-left bg-transparent border-0 p-0")
                open_button.props["type"] = "button"
                with open_button:
                    ui.label(name).classes("tk-one")
                strip = editor.limit_strip(low, high, readings)
                strip.classes("max-[820px]:col-span-2 max-[820px]:row-start-2", remove="w-full")
                field = editor.number_field(
                    f"{name} middle",
                    middle,
                    lambda v, name=name: changed(name, v),
                    frame.note.refused,
                    cell=True,
                )
                state.parts[name] = field
        editor.button(
            "Example problems",
            lambda: frame.set_state(
                can_undo=True,
                can_redo=True,
                can_save=False,
                save_hint="Finish what is left",
                left=1,
            ),
        ).classes("m-3")
        # an update from elsewhere while someone types: the tests start it
        ticks = ui.label("0").classes("tk-mute px-3")
    state.parts["ticks"] = ticks
    if tick:  # for a look in a real browser: the page keeps changing while someone types

        def update() -> None:
            ticks.text = str(int(ticks.text) + 1)
            frame.note.changed(f"Update {ticks.text}")
            frame.set_state(can_undo=True, can_redo=False, can_save=True)
            state.parts["low"].set_value(3.234)

        ui.timer(0.2, update)
    state.parts["rows"] = rows
    fill_panel(ROWS[0][0])
    rows[ROWS[0][0]].classes("tk-on bg-[var(--tk-accent-soft)]")


@pytest.fixture
async def user() -> AsyncIterator[User]:
    state.reset()
    async with user_simulation(root=editor_parts) as simulated:
        await simulated.open("/")
        yield simulated


def _labelled(user: User, label: str) -> ui.element:
    with user:
        return next(
            e for e in user.find(kind=ui.element).elements if e.props.get("aria-label") == label
        )


def _fire(user: User, element: ui.element, event: str) -> None:
    """Send one browser event to ``element``."""
    with user:
        for listener in list(element._event_listeners.values()):
            if listener.type == event:
                element._handle_event({"listener_id": listener.id, "args": {}})


def _type(user: User, element: ui.element, text: str) -> None:
    element.value = text  # type: ignore[attr-defined]  # what the browser sends while typing
    _fire(user, element, "keydown.enter")


def _click(user: User, element: ui.element) -> None:
    _fire(user, element, "click")


def _button(user: User, text: str) -> ui.element:
    """The plain button that holds the label ``text``."""
    with user:
        for element in user.find(kind=ui.element).elements:
            if element.tag == "button" and any(
                isinstance(child, ui.label) and child.text == text
                for child in element.descendants()
            ):
                return element
    raise AssertionError(f"no button says {text}")


async def test_fields_report_what_was_typed_once(user: User) -> None:
    low = state.parts["low"]
    _type(user, low.element, "3.2")
    _type(user, low.element, "3.2")
    _type(user, low.element, "")
    assert state.calls == [("low", 3.2), ("low", None)]
    await user.should_see("Changed low")

    _type(user, low.element, "3,x")
    assert state.calls == [("low", 3.2), ("low", None)]
    assert low.element.value == ""
    await user.should_see("“3,x” is not a number.")
    await user.should_see("Not done.")

    text = state.parts["text"]
    _type(user, text.element, "Example page 2")
    assert state.calls[-1] == ("ref", "Example page 2")


async def test_setting_the_held_value_keeps_what_is_being_typed(user: User) -> None:
    low = state.parts["low"]
    low.element.value = "3.2345 half typed"
    low.set_value(3.234)
    assert low.element.value == "3.2345 half typed"
    low.set_value(5.0)
    assert low.element.value == "5"


async def test_choices_call_back_only_when_changed(user: User) -> None:
    seg = state.parts["seg"]
    _click(user, seg.buttons["output"])
    _click(user, seg.buttons["input"])
    seg.set_value("both")
    assert state.calls == [("direction", "input")]
    assert seg.buttons["both"].props["aria-pressed"] == "true"
    assert seg.buttons["input"].props["aria-pressed"] == "false"
    state.parts["choice"].value = "example_kind_b"
    assert state.calls[-1] == ("kind", "example_kind_b")


async def test_panel_tabs_hide_and_show_without_rebuilding(user: User) -> None:
    panel = state.parts["frame"].panel
    before = [e.id for e in panel.element.descendants()]
    panel.select("cond")
    assert [e.id for e in panel.element.descendants()] == before
    assert panel.active == "cond"
    shown = [b.props["aria-label"] for b in panel.element.descendants() if "tk-on" in b.classes]
    assert shown == ["Conditions"]


async def test_panel_opens_for_the_picked_row_and_closes(user: User) -> None:
    frame = state.parts["frame"]
    frame.panel.select("used")
    _click(user, state.parts["rows"]["example_spec_no_limit"])
    assert frame.panel.is_open and "tk-open" in frame.element.classes
    assert frame.panel.active == "used"  # the open tab stays open
    _click(user, _labelled(user, "Close"))
    assert not frame.panel.is_open and "tk-open" not in frame.element.classes


async def test_top_bar_and_tabs(user: User) -> None:
    frame = state.parts["frame"]
    save = next(e for e in user.find("Save").elements if isinstance(e, ui.button))
    assert "tk-off" in save.classes and save.props["title"] == "Nothing changed"
    assert not _labelled(user, "Undo").enabled  # type: ignore[attr-defined]
    user.find("Example problems").click()
    assert _labelled(user, "1 left").visible
    assert save.props["title"] == "Finish what is left"

    _click(user, _button(user, "Pins"))
    assert state.calls == [("tab", "pins")]
    assert frame.tab == "pins"

    _click(user, _labelled(user, "1 left"))
    await user.should_see("Still needed")
    await user.should_see("Already there before your changes")
    assert "tk-before" in _button(user, "example_old is incomplete").classes
    _click(user, _button(user, "example_spec_both needs a pin"))
    assert state.calls[-1] == ("problem", "example_spec_both needs a pin")


async def test_save_dialog_saves_only_when_told(user: User) -> None:
    frame = state.parts["frame"]
    frame.set_state(can_undo=True, can_redo=False, can_save=True)
    user.find("Save").click()
    await user.should_see("1 file changed")
    await user.should_see("parts/example_part.yaml")
    user.find("Keep editing").click()
    assert ("saved", None) not in state.calls

    user.find(kind=ui.button, content="Save").click()
    await user.should_see("Keep editing")
    buttons = [e for e in user.find("Save").elements if isinstance(e, ui.button)]
    _click(user, max(buttons, key=lambda b: b.id))  # the dialog's own Save, the newest
    assert state.calls[-1] == ("saved", None)


async def test_change_note_offers_undo(user: User) -> None:
    note = state.parts["frame"].note
    with user:
        note.changed("Changed example")
    _click(user, _button(user, "Undo"))
    assert state.calls == [("undo", None)]
    with user:
        note.changed("Saved example", undo=False)
    await user.should_not_see(kind=ui.button, content="Undo")


async def test_the_navigation_folds_on_an_editor_page(user: User) -> None:
    drawer = next(iter(user.find(kind=ui.left_drawer).elements))
    assert drawer.props["breakpoint"] == "1180"
    assert "behavior" not in drawer.props


def test_diff_lines_are_numbered_and_escaped() -> None:
    drawn = diff_html(
        "--- a\n+++ b\n@@ -4,2 +4,2 @@\n-v: 1  # <x>\n+v: 2\n u: V\n@@ -20 +20 @@\n w: 1\n"
    )
    assert '<span class="tk-l tk-del"><i>4</i>- <span class="tk-k">v</span>' in drawn
    assert '<span class="tk-l tk-add"><i>4</i>+ ' in drawn
    assert '<span class="tk-l"><i>5</i>  <span class="tk-k">u</span>' in drawn
    assert "<i>20</i>" in drawn and "tk-gap" in drawn
    assert "&lt;x&gt;" in drawn and "<x>" not in drawn
    assert "---" not in drawn


def test_limit_strip_says_how_many_readings_miss() -> None:
    assert "3 readings, 1 outside" in limit_strip_svg(1.0, 2.0, [1.0, 1.5, 2.5])
    assert "2 readings, 1 outside" in limit_strip_svg(None, 2.0, [1.5, 2.5])
    assert "0 readings, 0 outside" in limit_strip_svg(None, None)
    assert "<rect" not in limit_strip_svg(None, None)  # no limits, no band
    # limits land at the same place whatever they are, so rows line up
    for low, high in ((1.0, 2.0), (100.0, 300.0)):
        assert '<rect x="16.67" y="2" width="66.67"' in limit_strip_svg(low, high, [])


async def test_marks_name_what_they_draw() -> None:
    async def root() -> None:
        state.parts["ruler"] = range_ruler(
            1, 100, scale=(0.1, 1000), marks=[Mark(value=500, label="<m>")]
        )
        state.parts["lone"] = calibration_timeline(None, date(2030, 1, 1), today=date(2030, 1, 1))

    async with user_simulation(root=root) as user:
        await user.open("/")
        ruler = state.parts["ruler"].content
        assert 'aria-label="Range: 1 to 100; &lt;m&gt;, outside the range"' in ruler
        assert 'class="tk-bad"' in ruler
        assert "Calibration due 2030-01-01" in state.parts["lone"].content
