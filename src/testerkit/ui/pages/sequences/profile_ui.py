"""A profile's tab of the sequence editor: its rows, its panel and the list of what the
profile changes."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from nicegui import background_tasks, run, ui

from testerkit import store
from testerkit.cli.validate_profiles import stand_in_notes
from testerkit.config_errors import ConfigError
from testerkit.editing import CheckResult
from testerkit.execution.sequence import StepVectors
from testerkit.models.project import ProjectConfig
from testerkit.ui.editor.controls import (
    button,
    choice,
    number_field,
    picker,
    segmented,
    text_field,
)
from testerkit.ui.editor.dialogs import yaml_html
from testerkit.ui.editor.elements import el, hit, why
from testerkit.ui.editor.frame import Tab
from testerkit.ui.editor.keeping import redrawn
from testerkit.ui.editor.values import Refused, count_text
from testerkit.ui.pages.sequences import editor_data as data
from testerkit.ui.pages.sequences import params, profile_edit, profile_layer, readings
from testerkit.ui.pages.sequences.history_ui import HistoryPage
from testerkit.ui.pages.versions_urls import versions_url
from testerkit.ui.shared.components import config_error_card_for, push_url_state
from testerkit.ui.shared.services import phase_options

_PREFIX = "p:"
COMPARE = "compare"
_HINT = "Only what differs from the sequence is saved in {}."
# the panel tab where a change of a field is seen
_PANEL_TAB = {"limits": "lim", "params": "in", "prompts": "in", "sweeps": "swp"}
_NEW = "new"
_VERSIONS = "versions"


class ProfileView(HistoryPage):
    """What the sequence editor's page does on the tab of a profile."""

    def __init__(self, id: str, root: Any, tab: str, select: str, profile: str = "") -> None:
        super().__init__(id, root, tab, select)
        if profile:
            self.tab = f"{_PREFIX}{profile}"
        self.found_tabs: list[profile_layer.ProfileTab] = []
        self._seen: set[str] = {profile} if profile else set()
        self.answer: CheckResult | None = None
        self.base_counts: dict[str, StepVectors] = {}
        self._saved_by: dict[str, dict[tuple[str, str], Any]] = {}
        self._column_box: ui.element | None = None
        self._column_of: str | None = None
        self._saved_phases: list[str] | None = None
        """The phases of the saved runs; None until they are read."""

    @property
    def layer(self) -> str:
        """The profile whose tab is open; empty on the Sequence tab."""
        return self.tab.removeprefix(_PREFIX) if self.tab.startswith(_PREFIX) else ""

    @property
    def editable(self) -> bool:  # type: ignore[override]
        return not self.layer and not self.comparing

    @property
    def comparing(self) -> bool:
        """Whether the tab Compare is open."""
        return self.tab == COMPARE

    def address(self) -> dict[str, str]:
        """What the address says of the open tab."""
        return {"profile": self.layer, "tab": COMPARE if self.comparing else ""}

    def _keep_saved(self) -> None:
        super()._keep_saved()
        if not self.ws.changed():
            self._saved_by[self.layer] = self.saved
        else:
            self.saved = self._saved_by.get(self.layer, {})

    # -- the tabs ----------------------------------------------------------------

    def read_tabs(self, files: dict[str, dict[str, Any]], below: profile_layer.Below) -> None:
        """The profiles to offer. One that was offered before stays while its file does, so
        that a file that no longer loads keeps its tab and says why."""
        found = {t.name: t for t in profile_layer.profile_tabs(self.ws, self.id, files, below)}
        for name in self._seen - set(found):
            path, _ = store.definition_path("profile", name, self.root)
            if path.exists() and self.ws.current_id("profile", name) == name:
                found[name] = profile_layer.ProfileTab(name=name)
        self._seen |= set(found)
        self.found_tabs = [found[name] for name in sorted(found)]
        if self.layer and self.layer not in found or self.comparing and not found:
            self.tab = "steps"

    def tabs(self) -> list[Tab]:
        found = [
            Tab(
                key=f"{_PREFIX}{t.name}",
                label=t.name,
                count=t.count,
                mark="default" if t.default else "",
                lead="" if at else "Profiles",
            )
            for at, t in enumerate(self.found_tabs)
        ]
        add = Tab(key=_NEW, label="+ Profile", action=True)
        compare = [Tab(key=COMPARE, label="Compare", end=True)] if found else []
        versions = Tab(key=_VERSIONS, label="Versions", action=True, end=not found)
        return [Tab(key="steps", label="Sequence"), *found, add, *compare, versions]

    def _tab(self, key: str) -> None:
        """Another tab, at the same step and the same tab of the panel."""
        if not self.opened:
            return
        if key == _NEW:
            self.new_profile()
            return
        if key == _VERSIONS:
            ui.navigate.to(versions_url("sequence", self.id))
            return
        with self.frame.element:
            self.tab = key
            push_url_state(self.url(self.id), self.address())
            self.read()
            if self.answer is not None:
                self.take(self.answer)
            self.set_hint()
            self.redraw_panel()
            self.render()
            self.sync_column()

    def open_layer(self, name: str) -> None:
        self.frame.set_tabs(self.tabs(), f"{_PREFIX}{name}")
        self._tab(f"{_PREFIX}{name}")

    # -- new, copy, another name, delete ------------------------------------------

    def new_profile(self) -> None:
        self._made_profile(lambda: profile_edit.new_profile(self.ws, self.id), "New profile")

    def duplicate_profile(self) -> None:
        layer = self.layer
        self._made_profile(
            lambda: profile_edit.duplicate_profile(self.ws, layer), f"Copied {layer}"
        )

    def _made_profile(self, make: Callable[[], str], said: str) -> None:
        with self.frame.element:
            name = make()
            self._seen.add(name)
            self.selected = "settings"
            self._show_profile(name)
            self._say_made(f"{said}: {name}")

    def _say_made(self, said: str) -> None:
        self.frame.panel.select("prop")
        self.frame.panel.open()
        self.frame.note.changed(said)

    def start(self, *, created: bool) -> None:
        """With ``created`` on a profile's tab, it is the profile that is new."""
        super().start(created=created and not self.layer)  # type: ignore[misc]
        if created and self.layer:
            self._say_made(f"New profile: {self.layer}")

    def _show_profile(self, name: str) -> None:
        """Open the tab of ``name``, or the sequence's when it is empty, after the files
        changed."""
        self.tab = f"{_PREFIX}{name}" if name else "steps"
        push_url_state(self.url(self.id), self.address())
        self._changed()
        self.set_hint()

    def rename_profile(self, text: str) -> None:
        with self.frame.element:
            old = self.layer
            saved = store.definition_path("profile", old, self.root)[0].exists()
            try:
                new = profile_edit.rename_profile(self.ws, old, text)
            except Refused as refused:
                self.frame.note.refused(str(refused))
                self.redraw_panel()  # put the old name back in the field
                return
            if new == old:
                self.redraw_panel()
                return
            self._seen = self._seen - {old} | {new}
            self._show_profile(new)
            said = f"Renamed {old} to {new}"
            self.frame.note.changed(f"{said}. Past results keep {old}." if saved else said)

    def delete_profile(self) -> None:
        with self.frame.element:
            old = self.layer
            try:
                profile_edit.delete_profile(self.ws, old)
            except Refused as refused:
                self.frame.note.refused(str(refused))
                return
            self._seen.discard(old)
            self.frame.panel.close()
            self._show_profile("")
            self.frame.note.changed(f"Deleted {old}")

    def take_back(self, step: str, field: str = "", name: str = "") -> None:
        """The arrow: back to what the sequence has."""
        self.apply(lambda e: e.take_back(step, field, name))
        self.redraw_panel()

    def take_back_all(self) -> None:
        """The arrow of the list of changes: every step and setting back to the sequence."""
        self.apply(lambda e: e.take_back_all())
        self.redraw_panel()

    def changes_head(self, then: Callable[[], Any] | None = None) -> None:
        """The heading of the list of changes, with the arrow that takes all of them back."""
        el("h2", "", f"What {self.layer} changes")
        written = self.sequence.laid.written
        if any(written.get(key) for key in profile_edit.OF_THE_SEQUENCE):

            def taken() -> None:
                with self.frame.element:
                    if then is not None:
                        then()
                    self.take_back_all()

            back = button("↺ All", taken, ghost=True, small=True)
            back.props["aria-label"] = f"All changes of {self.layer} back to the sequence"
            back.props["title"] = "Every step and setting back to the sequence"

    def set_hint(self) -> None:
        layer = self.layer
        if not layer:
            self.frame.note.set_hint(self.hint, self.phone_hint)
            return
        count = next((t.count for t in self.found_tabs if t.name == layer), 0)
        said = f"{count_text(count, 'change')} in {layer}"
        self.frame.note.set_hint(_HINT.format(layer), said, self._change_sheet, listed=True)

    # -- what the check found ----------------------------------------------------

    def layer_file(self, kind: str, id: str) -> str:
        path, _ = store.definition_path(kind, id, self.root)  # type: ignore[arg-type]
        return str(path.resolve().relative_to(self.root.resolve()))

    @property
    def base_broken(self) -> bool:
        if self.answer is None:
            return False
        file = self.layer_file("sequence", self.id)
        return any(p.file == file for p in self.answer.problems)

    # -- the list -----------------------------------------------------------------

    def base_row(self, name: str) -> data.Row | None:
        base = self.sequence.base
        return None if base is None else base.rows.get(name)

    def changed_steps(self) -> set[str]:
        said = {c.step for c in self.sequence.changes if c.step and not c.note}
        base = self.sequence.base
        was = {} if base is None else base.knock_on
        knocked = self.sequence.laid.knock_on
        return said | {step for step, why in knocked.items() if was.get(step) != why}

    def layer_error(self) -> None:
        """In place of the rows of a profile that does not load."""
        config_error_card_for(
            ConfigError(problem=self.sequence.error), f"profiles/{self.layer}.yaml"
        )

    def settings(self) -> ProjectConfig | None:
        """``testerkit.yaml``; None when it does not load."""
        with self.ws.reading():
            try:
                return store.load_project_config(self.root)
            except ConfigError:
                return None

    def whole_said(self) -> str:
        """What the row of the whole run says beside its name."""
        profile = self.sequence.laid.profile
        if profile is None:
            return self.layer
        settings = self.settings()
        fixture = profile.fixture or (settings.default_fixture if settings else None)
        return ", ".join(x for x in (self.layer, fixture) if x)

    def count_of(self, name: str, row: data.Row) -> data.Chip | None:
        """The vector count of a step on a profile's tab, and what it was."""
        return data.layer_count(
            row,
            self.base_row(name),
            self.counts.get(name),
            self.base_counts.get(name),
            pending=self.pending,
            broken=self.broken_now,
            base_broken=self.base_broken,
        )

    # -- what the profile changes ---------------------------------------------------

    def draw_changes(self, then: Callable[[], Any] | None = None) -> None:
        found = self.sequence.changes
        count = next((t.count for t in self.found_tabs if t.name == self.layer), 0)
        if self.sequence.error:
            why(f"profiles/{self.layer}.yaml does not load.")
            return
        why(f"{count_text(count, 'change')}. Everything else follows the sequence.")
        with el("div", "tk-changelist"):
            for step in dict.fromkeys(c.step for c in found):
                el("h3", "tk-chg-h", step or "Whole run")
                for change in (c for c in found if c.step == step):
                    said = f"{step or 'Whole run'}: {change.label}"
                    with el("div", "tk-chg-line"):
                        with hit("tk-chg", lambda c=change: self._go(c, then)) as line:
                            el("span", "tk-one", change.label)
                            with el("span", "tk-one"):
                                if change.was and not change.note:
                                    el("s", "tk-mute", change.was)
                                el("b", "", change.now)
                            if change.note:
                                el("span", "tk-mute tk-chg-note", change.note)
                        line.props["aria-label"] = said
                        self._arrow(change, f"Back to the sequence: {said}", then)

    def _arrow(self, change: data.Change, said: str, then: Callable[[], Any] | None = None) -> None:
        def taken() -> None:
            with self.frame.element:
                if then is not None:
                    then()
                self.take_back(change.key, change.field, change.name)

        with hit("tk-lk tk-back", taken) as arrow:
            ui.label("↺")
        arrow.props["aria-label"] = said
        arrow.props["title"] = "Back to the sequence"

    def was_line(self, step: str, field: str, name: str = "") -> None:
        """Under a field the profile states: what the sequence has, and the arrow back."""
        box = el("div", "tk-wasline")
        drawn: list[object] = []

        def sync() -> None:
            found = next(
                (
                    c
                    for c in self.sequence.changes
                    if (c.key, c.field, c.name) == (step, field, name)
                ),
                None,
            )
            if drawn == [found]:
                return
            drawn[:] = [found]
            with redrawn(box):
                if found is None:
                    return
                if found.note:
                    el("span", "tk-mute tk-one tk-wasnote", found.note).props["title"] = found.note
                elif found.was and found.was != found.now:
                    el("span", "tk-mute tk-wasword", "sequence")
                    el("s", "tk-mute tk-one", found.was or "none").props["title"] = found.was
                self._arrow(found, f"{name or profile_edit.said(field)} back to the sequence")

        self.on_panel(sync)

    def _go(self, change: data.Change, then: Callable[[], Any] | None) -> None:
        with self.frame.element:
            if then is not None:
                then()
            self.select(f"s|{change.step}" if change.step else "settings")
            self.frame.panel.select(
                _PANEL_TAB.get(change.field, "prop") if change.step else _whole_tab(change.field)
            )
            self.frame.panel.open()

    def _change_sheet(self) -> None:
        """The list of changes on a phone, where there is no column."""
        with self.frame.element:
            with ui.dialog().classes("tk-dialog") as dialog, ui.card().classes("tk-card"):
                with el("div", "tk-sheet-hd"):
                    self.changes_head(dialog.close)
                    ui.button("Close", on_click=dialog.close).classes("testerkit-button").props(
                        "flat no-caps"
                    )
                self.draw_changes(dialog.close)
            dialog.on("hide", dialog.delete)
            dialog.open()

    # -- the panel ----------------------------------------------------------------

    def _line(self, label: str, now: str, was: str | None = None) -> None:
        with el("div", "tk-arg tk-ro"):
            el("span", "tk-one", label)
            with el("span", "tk-ro-value"):
                if was is not None and was != now:
                    el("s", "tk-mute", was or "none")
                    el("b", "tk-new", now or "none")
                else:
                    el("span", "", now or "none")

    def broken_panel(self) -> None:
        bodies = self.show(self.layer, [], "sequence", None)
        with bodies["yaml"]:
            self._entry_yaml("")

    def _sweeps_shown(self) -> None:
        """The loops of the whole sequence, which a profile has no setting to change."""
        assert self.sequence.base is not None
        was, now = (s.loops_said(None) or "no sweep" for s in (self.sequence.base, self.sequence))
        self._line("Loops", now, was)
        why("A profile cannot change the sweeps of the whole sequence.")

    def _param(self, step: str | None, name: str, text: str) -> bool:
        raise NotImplementedError  # the page's, for a sequence and a profile alike

    def draw_run(self) -> None:
        assert self.sequence.base is not None
        lines = params.sequence_params(self.sequence)
        tabs = [("prop", "Profile"), ("in", "Params"), ("swp", "Sweep")]
        bodies = self.show("Whole run", tabs, "sequence", None)
        with bodies["prop"]:
            self._run_fields()
        with bodies["in"]:
            if not lines:
                why("The sequence declares no param.")
            for p in lines:
                with el("div", "tk-arg"):
                    with el("span", "tk-argname"):
                        el("b", "", p.name)
                        self.was_line("", "params", p.name)
                    if p.swept:
                        el("span", "tk-mute", "swept")
                    else:
                        text_field(
                            p.name,
                            p.text,
                            lambda text, n=p.name: self._param(None, n, text),
                            bare=True,
                        )
        with bodies["swp"]:
            self._sweeps_shown()
        with bodies["yaml"]:
            self._entry_yaml("")

    def _set_run(self, field: str, value: Any) -> None:
        self.apply(lambda e: e.set("", field, value))

    async def _load_phases(self, box: ui.element, fill: Callable[[], None]) -> None:
        """Read the saved phases, then offer them in the Phase list."""
        self._saved_phases = await run.io_bound(readings.past_phases) or []
        if self._saved_phases and not box.is_deleted:
            fill()

    def _run_fields(self) -> None:
        written = self.ws.content("profile", self.layer)
        base = self.sequence.base
        assert base is not None
        project = self.sequence.project
        settings = self.settings()
        unread = ProjectConfig(name="testerkit")  # testerkit.yaml does not load
        mocks = settings.mock_instruments if settings else False
        fixture = settings.default_fixture if settings else None

        def said(key: str) -> str:
            value = written.get(key)
            if isinstance(value, bool):
                return "true" if value else "false"
            return "" if value is None else str(value)

        def pick(label: str, key: str, options: dict[str, str]) -> None:
            choice(label, said(key), options, lambda value, k=key: self._set_run(k, value))
            self.was_line("", key)

        with el("div", "tk-row2"):
            with el("div", "tk-wasat"):
                text_field("Name", self.layer, self.rename_profile)
            phase_box = el("div", "tk-wasat")

            def pick_phase() -> None:
                phase_box.clear()
                with phase_box:
                    found, written_phase = self._saved_phases or [], said("test_phase")
                    phases = phase_options(found, [written_phase], settings or unread)
                    pick("Phase", "test_phase", {"": "chosen at the run", **{p: p for p in phases}})

            pick_phase()
            if self._saved_phases is None:
                background_tasks.create(self._load_phases(phase_box, pick_phase), name="phases")
        with el("div", "tk-row2"):
            with el("div", "tk-wasat"):
                text_field(
                    "Description",
                    said("description"),
                    lambda text: self._set_run("description", text.strip()),
                    placeholder="optional",
                )
                self.was_line("", "description")
            with el("div", "tk-wasat"):
                timeout = written.get("timeout_seconds")
                stated = base.all.get("timeout_seconds")
                number_field(
                    "Timeout for the whole sequence, s",
                    timeout if isinstance(timeout, int | float) else None,
                    lambda number: self._set_run("timeout_seconds", _whole(number)),
                    self.frame.note.refused,
                    placeholder=f"{stated} (sequence)" if stated else "none",
                )
                self.was_line("", "timeout_seconds")
        with el("div", "tk-row2"):
            with el("div", "tk-wasat"):
                chosen = [str(s) for s in written.get("stations") or []]
                picker(
                    "Stations",
                    chosen,
                    project.stations,
                    lambda names: self._set_run("stations", names or None),
                    none="any station",
                    unknown=[s for s in chosen if s not in project.stations],
                )
                self.was_line("", "stations")
            with el("div", "tk-wasat"):
                unset = f"the project's default: {fixture}" if fixture else "the one that fits"
                pick("Fixture", "fixture", {"": unset, **{f: f for f in project.fixtures}})
        yes_no = {"true": "yes", "false": "no"}
        for label, key, unset in (
            ("Mock instruments", "mock_instruments", f"as the project ({_yes(mocks)})"),
            ("Auto answers", "use_auto_answers", "not set"),
        ):
            with el("div", "tk-wasat"):
                segmented(
                    label,
                    said(key),
                    {"": unset, **yes_no},
                    lambda value, k=key: self._set_run(k, None if not value else value == "true"),
                )
                self.was_line("", key)
        profile = self.sequence.laid.profile
        if profile is not None and settings is not None:
            for note in stand_in_notes(profile, settings):
                why(note).classes("tk-warn")
        with el("div", "tk-row2"):
            for label, key in (("On fail", "on_fail"), ("On error", "on_error")):
                in_force = base.all.get(key) or profile_layer.DEFAULTS[key]
                offered = {"": f"{in_force} (default)", "continue": "continue", "stop": "stop"}
                if key in written and written[key] is None:
                    offered["null"] = "none"
                value = "null" if key in written and written[key] is None else said(key)
                with el("div", "tk-wasat"):
                    choice(label, value, offered, lambda v, k=key: self._set_run(k, v))
                    self.was_line("", key)
        self.also_of_profile("")
        with el("div", "tk-row2"):
            button("Duplicate", self.duplicate_profile, small=True)
            button("Delete profile", self.delete_profile, ghost=True, small=True)

    def also_of_profile(self, step: str) -> None:
        """What the profile states that the panel has no field for, each with its arrow."""
        found = [
            c
            for c in self.sequence.changes
            if c.step == step and (c.key != step or _no_field(c, self.sequence))
        ]
        if not found:
            return
        ui.label("Also in the file").classes("tk-h3")
        for change in found:
            label = change.label if change.key == step else f"{change.label} "
            with el("div", "tk-alsoline"):
                why(f"{label.strip()} {change.now}").classes("tk-mono")
                self._arrow(change, f"{change.label} back to the sequence")

    def _entry_yaml(self, step: str) -> None:
        """The profile's file, of a step only its entry."""
        text = self.ws.text("profile", self.layer)
        if step:
            lines = text.splitlines()
            found = profile_edit.entry_lines(lines, step)
            if not found:
                why(f"{self.layer} states nothing for {step}.")
                return
            text = "\n".join(["steps:", *lines[found.start : found.stop]])
        ui.html(yaml_html(text), sanitize=False).classes("tk-diff tk-yaml")


def _whole_tab(field: str) -> str:
    return {"params": "in", "sweeps": "swp"}.get(field, "prop")


def _yes(value: object) -> str:
    return "yes" if value else "no"


def _whole(number: float | None) -> float | int | None:
    return int(number) if number is not None and number.is_integer() else number


def _no_field(change: data.Change, sequence: data.Sequence) -> bool:
    """Whether the panel has no field for what a change states."""
    if not change.step:
        return change.field == "roles"
    if change.field in ("mocks", "marks", "prompts", "characteristics", "auto_answers"):
        return True
    if change.field in ("roles", "auto_answer"):
        return True
    if change.field == "connections":
        return isinstance(sequence.steps[change.step].get("connections"), dict)
    return False
