"""A profile's tab of the sequence editor: its rows, its panel and the list of what the
profile changes. Its values are shown, not edited."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from nicegui import ui

from testerkit import store
from testerkit.cli.validate_profiles import NOT_COUNTED
from testerkit.config_errors import ConfigError
from testerkit.editing import CheckResult
from testerkit.execution.sequence import StepVectors, cascade
from testerkit.ui.editor.dialogs import yaml_html
from testerkit.ui.editor.elements import el, hit, why
from testerkit.ui.editor.frame import Tab
from testerkit.ui.editor.values import count_text
from testerkit.ui.pages.sequences import editor_data as data
from testerkit.ui.pages.sequences import params, profile_layer, question
from testerkit.ui.pages.sequences.history_ui import HistoryPage, _limit_words
from testerkit.ui.shared.components import config_error_card_for, push_url_state

_PREFIX = "p:"
_HINT = "Only what differs from the sequence is saved in {}."
# the panel tab where a change of a field is seen
_PANEL_TAB = {"limits": "lim", "params": "in", "prompts": "in", "sweeps": "swp"}
_RUN_FIELDS = (
    ("Name", "name"),
    ("Phase", "test_phase"),
    ("Description", "description"),
    ("Step timeout", "timeout_seconds"),
    ("Stations", "stations"),
    ("Fixture", "fixture"),
    ("Mock instruments", "mock_instruments"),
    ("Auto answers", "auto_confirm"),
    ("On fail", "on_fail"),
    ("On error", "on_error"),
)
_DEFAULTS = {"on_fail": "continue", "on_error": "stop"}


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

    @property
    def layer(self) -> str:
        """The profile whose tab is open; empty on the Sequence tab."""
        return self.tab.removeprefix(_PREFIX) if self.tab.startswith(_PREFIX) else ""

    @property
    def editable(self) -> bool:  # type: ignore[override]
        return not self.layer

    def _keep_saved(self) -> None:
        super()._keep_saved()
        if not self.ws.changed():
            self._saved_by[self.layer] = self.saved
        else:
            self.saved = self._saved_by.get(self.layer, {})

    # -- the tabs ----------------------------------------------------------------

    def read_tabs(self, files: dict[str, dict[str, Any]], content: dict[str, Any]) -> None:
        """The profiles to offer. One that was offered before stays while its file does, so
        that a file that no longer loads keeps its tab and says why."""
        found = {t.name: t for t in profile_layer.profile_tabs(self.ws, self.id, files, content)}
        for name in self._seen - set(found):
            path, _ = store.definition_path("profile", name, self.root)
            if path.exists():
                found[name] = profile_layer.ProfileTab(name=name)
        self._seen |= set(found)
        self.found_tabs = [found[name] for name in sorted(found)]
        if self.layer and self.layer not in found:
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
        return [Tab(key="steps", label="Sequence"), *found] if found else []

    def _tab(self, key: str) -> None:
        """Another tab, at the same step and the same tab of the panel."""
        if not self.opened:
            return
        with self.frame.element:
            self.tab = key
            push_url_state(self.url(self.id), {"profile": self.layer})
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
        return said | set(self.sequence.laid.knock_on)

    def layer_error(self) -> None:
        """In place of the rows of a profile that does not load."""
        config_error_card_for(
            ConfigError(problem=self.sequence.error), f"profiles/{self.layer}.yaml"
        )

    def _value_cell(self, classes: str, mark: str, now: str, was: str) -> None:
        changed = now != was
        cell = el("span", f"tk-hp tk-col tk-one tk-ro {classes}{' tk-new' if changed else ''}")
        with cell.mark(mark):
            if changed and was:
                el("s", "tk-mute", was)
            el("b" if changed else "span", "", now)

    def layer_cells(self, step: str, index: int) -> None:
        """One measurement's name, low, high and unit, as values."""
        m = self.sequence.rows[step].measures[index]
        before = self.base_row(step)
        was = next((x for x in before.measures if x.name == m.name), None) if before else None
        el("span", "tk-hp tk-col tk-one tk-ro", m.name)
        if m.text:
            old = "" if was is None else was.text or _limit_words(was)
            self._value_cell("tk-span", f"{step} {m.name} text", m.text, old)
            return
        for column, classes in (("low", "tk-r"), ("high", "tk-r"), ("unit", "tk-un")):
            shown = [
                "" if x is None else x.unit if column == "unit" else x.side(getattr(x, column))
                for x in (m, was)
            ]
            self._value_cell(classes, f"{step} {m.name} {column}", shown[0], shown[1])

    def whole_said(self) -> str:
        """What the row of the whole run says beside its name."""
        profile = self.sequence.laid.profile
        fixture = self._run_values().get("fixture", ("", ""))[0] if profile else ""
        return ", ".join(x for x in (self.layer, "" if fixture == "none" else fixture) if x)

    def calls_said(self, step: str) -> None:
        """What the profile changes inside the sequence a step calls."""
        for change in self.sequence.changes:
            if change.step == step and "/" not in step and ":" in change.label:
                why(f"{change.label} {change.now}").classes("tk-one")

    def count_of(self, name: str, row: data.Row) -> data.Chip | None:
        """The vector count of a step on a profile's tab, and what it was."""
        said = data.count_chip(
            self.counts.get(name), loops=row.loops, pending=self.pending, broken=self.broken_now
        )
        if self.base_broken and row.loops:
            return data.Chip(key="count", text=NOT_COUNTED)
        if said is None:
            return None
        before = self.base_row(name)
        was = before and data.count_chip(
            self.base_counts.get(name), loops=before.loops, pending=self.pending, broken=False
        )
        changed = was is not None and was[0] != said[0]
        return data.Chip(
            key="count",
            text=said[0],
            tone="act" if changed else said[1],
            was=was[0] if changed and was else "",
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
                    with hit("tk-chg", lambda c=change: self._go(c, then)) as line:
                        el("span", "tk-one", change.label)
                        with el("span", "tk-one"):
                            if change.was and not change.note:
                                el("s", "tk-mute", change.was)
                            el("b", "", change.now)
                        if change.note:
                            el("span", "tk-mute tk-chg-note", change.note)
                    line.props["aria-label"] = f"{step or 'Whole run'}: {change.label}"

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
                    el("h2", "", f"What {self.layer} changes")
                    ui.button("Close", on_click=dialog.close).props("flat no-caps")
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

    def draw_layer_panel(self, key: str) -> None:
        name = key.partition("|")[2]
        if self.sequence.error:
            bodies = self.show(self.layer, [], "sequence", None)
            with bodies["yaml"]:
                self._entry_yaml("")
        elif name:
            self._draw_step(name)
        else:
            self._draw_run()

    def _draw_step(self, name: str) -> None:
        row = self.sequence.rows[name]
        tabs = [("in", "Prompt" if row.kind == "prompt" else "Params")]
        if row.kind != "prompt" and (row.loops or (self.base_row(name) or row).loops):
            tabs.append(("swp", "Sweep"))
        if row.kind == "test":
            tabs += [("lim", "Limits"), ("hist", "History")]
        bodies = self.show(name, [*tabs, ("prop", "Properties")], row.kind, None)
        with bodies["in"]:
            self._params_shown(name)
        if "swp" in bodies:
            with bodies["swp"]:
                self._sweeps_shown(name)
        if "lim" in bodies:
            with bodies["lim"]:
                self._limits_shown(row)
        if "hist" in bodies:
            with bodies["hist"]:
                self._history_panel(row)
        with bodies["prop"]:
            self._properties_shown(name)
        with bodies["yaml"]:
            self._entry_yaml(name)

    def _params_shown(self, name: str) -> None:
        assert self.sequence.base is not None
        if self.sequence.rows[name].kind == "prompt":
            was, now = (
                question.written(s.steps[name]) for s in (self.sequence.base, self.sequence)
            )
            for field in dict.fromkeys([*was, *now]):
                self._line(field, data.flow(now.get(field, "")), data.flow(was.get(field, "")))
            return
        before = {
            p.name: p.said or p.text or p.default
            for p in params.step_params(self.sequence.base, name).lines
        }
        found = params.step_params(self.sequence, name)
        if found.note:
            why(found.note)
        for p in found.lines:
            now = "swept" if p.swept else p.said or p.text or p.default
            self._line(p.name, now, before.get(p.name))
        for change in self.sequence.changes:
            if change.step == name and change.field == "params" and change.note:
                why(f"{change.label} {change.now}: {change.note}")
        self.calls_said(name)

    def _sweeps_shown(self, step: str | None) -> None:
        assert self.sequence.base is not None
        was, now = (s.loops_said(step) or "no sweep" for s in (self.sequence.base, self.sequence))
        if step is not None and (chip := self.count_of(step, self.sequence.rows[step])):
            self._line("Vectors", chip.text, chip.was or None)
        self._line("Loops", now, was)

    def _limits_shown(self, row: data.Row) -> None:
        self._notes(row.name)
        before = self.base_row(row.name)
        profile = self.sequence.laid.profile
        entry = profile.steps.get(row.name) if profile else None
        if not row.measures:
            why("The test names no measurement.")
        for m in row.measures:
            was = next((x for x in before.measures if x.name == m.name), None) if before else None
            old = _limit_words(was) if was is not None else ""
            with el("div", "tk-limit"):
                with el("div", "tk-ln1"):
                    el("b", "", m.name)
                self._line("Limit", _limit_words(m), old if old != _limit_words(m) else None)
                if entry is not None and m.name in entry.limits:
                    with el("div", "tk-layers"):
                        el("span", "tk-mute", f"profile {self.layer}")
                        el("b", "tk-one tk-under", _limit_words(m))
                        if was is not None and was.line:
                            el("span", "tk-mute", "this step" if was.own else "below")
                            el("s", "tk-mute tk-one tk-under", was.line.partition(": ")[2])
                else:
                    why(m.line)
                self._past_block(row.name, m)
                for note in m.notes:
                    why(note)

    def _properties_shown(self, name: str) -> None:
        base = self.sequence.base
        assert base is not None
        changes = {c.field: c for c in self.sequence.changes if c.step == name and not c.note}
        for label, key in (
            ("On fail", "on_fail"),
            ("On error", "on_error"),
            ("Retry", "retry"),
            ("Skip reason", "skip"),
            ("Timeout, s", "timeout_seconds"),
            ("Needs", "requires"),
            ("Description", "description"),
        ):
            now, was = (s.value(name, key, "") for s in (self.sequence, base))
            self._line(label, now, was if key in changes or now != was else None)
        for line in self.sequence.also(name):
            why(line).classes("tk-mono")
        if knock := self.sequence.laid.knock_on.get(name):
            why(f"Skipped: {knock}.")
        for change in self.sequence.changes:
            if change.step == name and change.note:
                why(f"{change.label} {change.now}: {change.note}")

    def _run_values(self) -> dict[str, tuple[str, str | None]]:
        """The settings of a whole run: what the profile's run has, and, where the sequence
        states one, what it has."""
        laid = self.sequence.laid
        profile, sequence = laid.profile, laid.sequence
        if profile is None or sequence is None:
            return {}
        with self.ws.reading():
            try:
                project = store.load_project_config(self.root)
            except ConfigError:
                project = None

        def said(value: Any) -> str:
            if isinstance(value, bool):
                return "yes" if value else "no"
            if isinstance(value, list):
                return ", ".join(value)
            return "" if value is None else str(value)

        mocks = profile.mock_instruments
        if mocks is None and project is not None:
            mocks = project.mock_instruments
        found: dict[str, tuple[str, str | None]] = {
            "name": (sequence.id or "", None),
            "test_phase": (said(profile.test_phase), None),
            "description": (said(profile.description), None),
            "stations": (said(profile.stations) or "any", None),
            "fixture": (
                said(profile.fixture or (project.default_fixture if project else None)) or "none",
                None,
            ),
            "mock_instruments": (said(bool(mocks)), None),
            "auto_confirm": (said(bool(profile.auto_confirm)), None),
        }
        for key in ("on_fail", "on_error", "timeout_seconds"):
            default = _DEFAULTS.get(key)
            now = said(cascade(key, None, profile, sequence, default))
            was = said(cascade(key, None, None, sequence, default))
            found[key] = (now or "none", was or "none")
        return found

    def _draw_run(self) -> None:
        assert self.sequence.base is not None
        bodies = self.show(
            "Whole run", [("in", "Params"), ("swp", "Sweep"), ("prop", "Properties")],
            "sequence", None,
        )  # fmt: skip
        with bodies["in"]:
            before = {p.name: p.text for p in params.sequence_params(self.sequence.base)}
            lines = params.sequence_params(self.sequence)
            if not lines:
                why("The sequence declares no param.")
            for p in lines:
                self._line(p.name, "swept" if p.swept else p.text, before.get(p.name))
        with bodies["swp"]:
            self._sweeps_shown(None)
        with bodies["prop"]:
            values = self._run_values()
            for label, key in _RUN_FIELDS:
                now, was = values.get(key, ("", None))
                self._line(label, now, was)
            profile = self.sequence.laid.profile
            for role, station_role in (profile.roles if profile else {}).items():
                self._line(f"Role {role}", station_role)
        with bodies["yaml"]:
            self._entry_yaml("")

    def _entry_yaml(self, step: str) -> None:
        """The profile's file, of a step only its entry."""
        text = self.ws.text("profile", self.layer)
        if step:
            lines = text.splitlines()
            start = next((i for i, x in enumerate(lines) if x.strip().startswith(f"{step}:")), None)
            if start is None:
                why(f"{self.layer} states nothing for {step}.")
                return
            depth = len(lines[start]) - len(lines[start].lstrip())
            end = start + 1
            while end < len(lines) and len(lines[end]) - len(lines[end].lstrip()) > depth:
                end += 1
            text = "\n".join(["steps:", *lines[start:end]])
        ui.html(yaml_html(text), sanitize=False).classes("tk-diff tk-yaml")


def _whole_tab(field: str) -> str:
    return "in" if field == "params" else "prop"
