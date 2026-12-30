"""The run page's **Configuration** tab: each file the run used beside what git has.

One line per file, the changed ones first, then the test code and the command line; the
picked line shows in the editors' side panel (:class:`SidePanel`). Names, values, paths
and commit messages are drawn as text elements, never as HTML.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from functools import partial
from itertools import groupby
from pathlib import Path

from nicegui import run, ui

from testerkit.analysis.runs_query import RunsQuery
from testerkit.api.runner import served_project_root
from testerkit.config_versions import (
    Problem,
    RunConfiguration,
    SectionVersion,
    Setting,
    SettingChange,
    load_run_configuration,
)
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.models import RunSummary
from testerkit.ui.editor.elements import el, hit
from testerkit.ui.editor.frame import PanelTab, SidePanel
from testerkit.ui.shared.components import format_datetime, render_no_data_card, render_skeleton

_log = logging.getLogger(__name__)

_STYLESHEET = Path(__file__).parents[2] / "static" / "run_configuration.css"
# Shared, not added by the tab: the tab is filled after the page has been sent. Every rule
# is under .tk-config.
ui.add_css(_STYLESHEET.read_text(encoding="utf-8"), shared=True)

# A sheet over a narrow page hides what is under it: scroll the picked line above it.
_PICKED_ABOVE_SHEET = """
requestAnimationFrame(() => {
  if (window.innerWidth > 820) return;
  const row = document.querySelector(".tk-config .tk-list .tk-on");
  const sheet = document.querySelector(".tk-config.tk-open .tk-panel");
  if (!row || !sheet) return;
  const hidden = row.getBoundingClientRect().bottom - sheet.getBoundingClientRect().top;
  if (hidden > 0) row.closest(".q-page")?.scrollBy(0, hidden + 8) ?? window.scrollBy(0, hidden + 8);
});
"""

_STATES = {
    "committed": "As committed",
    "modified": "Not committed",
    "same_settings": "Not committed, same settings",
    "unknown": "Saved settings",
    "inline": "Given at launch",
}
_HIDDEN_VALUE = "A hidden value (password or token) can't be compared"
_NO_OPTIONS = "No options that choose the configuration"
# An old value longer than this keeps its end when it is cut to fit its line.
_TAIL = 9


def _problem_text(problem: Problem, commit: str) -> str:
    return {
        "no_git": "Git cannot be read in this project folder",
        "commit_not_found": "Commit not found here",
        "submodule_commit_unknown": "The submodule's commit for this run is not known",
        "outside_project": "The file is outside the project folder",
        "other_project": "This run is from another project",
        "fixture_outside_project": (
            "The fixture file is outside the project folder, so this cannot be compared"
        ),
        "fixture_inline": "The fixture was given at launch, so this cannot be compared",
        "link_not_followed": "The file is a link this page cannot follow",
        "file_not_in_commit": f"Commit {commit} does not have this file",
        "unreadable": "This version cannot be read by this release",
        "content_missing": "The run's configuration is no longer saved",
        "content_unreadable": "The run's saved settings cannot be read",
    }[problem]


def configuration_container() -> ui.element:
    """The empty holder of the tab."""
    return ui.column().classes("testerkit-holder w-full")


def _load(run_ids: list[str]) -> dict[str, RunConfiguration]:
    """Each run's configuration by run id, compared in the project this server was started
    in. A run the store does not list is left out."""
    data_dir = resolve_data_dir()
    project_dir = served_project_root()
    with RunsQuery(_data_dir=data_dir) as runs:
        rows = [(run_id, runs.get(run_id)) for run_id in run_ids]
    return {
        run_id: load_run_configuration(row, project_dir=project_dir, data_dir=data_dir)
        for run_id, row in rows
        if row is not None
    }


async def load_configuration(
    container: ui.element, runs: list[RunSummary], sites: dict[str, str], *, live: bool
) -> bool:
    """Fill the tab for the runs on the page; *sites* names each when several are shown.

    ``False`` when a run that is still going (*live*) has not saved its configuration yet,
    so the tab is to be loaded again.
    """
    try:
        found = await run.io_bound(_load, [r.test_run_id for r in runs])
    except Exception:  # the page says so and offers to try again
        _log.exception("The run's configuration could not be loaded")
        container.clear()

        async def again() -> None:
            container.clear()
            with container:
                render_skeleton(container, "h-64")
            await load_configuration(container, runs, sites, live=live)

        with container:
            render_no_data_card(
                ui.column().classes("w-full"),
                title="The configuration could not be loaded.",
                reason="The server's log has the error.",
            )
            ui.button("Try again", on_click=again).classes("testerkit-button").props("flat")
        return not live
    shown = [
        (sites.get(r.test_run_id, ""), found[r.test_run_id]) for r in runs if r.test_run_id in found
    ]
    container.clear()
    with container:
        render_configuration(shown, live=live)
    return not live or (len(shown) == len(runs) and all(c.saved == "saved" for _, c in shown))


def render_configuration(
    configurations: list[tuple[str, RunConfiguration]], *, live: bool = False
) -> None:
    """Draw the lines of each run's configuration and the panel of the picked one."""
    if not any(found.saved == "saved" for _, found in configurations):
        _empty_card(configurations[0][1] if configurations else None, live)
        return
    frame = el("div", "tk-config")
    with frame:
        lines = el("div", "tk-list")
        backdrop = ui.element("button").classes("tk-backdrop")
        backdrop.props["type"] = "button"
        backdrop.props["aria-label"] = "Close settings"
        panel = SidePanel(frame)
    backdrop.on("click", lambda _: panel.close())
    lines.on("keydown.escape", panel.close)
    # Each line with what draws its panel, in the order shown.
    picks: list[tuple[ui.element, Callable[[], None]]] = []

    def pick(row: ui.element, show: Callable[[], None], *, opened: bool = True) -> None:
        for other, _ in picks:
            other.classes(remove="tk-on")
        row.classes(add="tk-on")
        show()
        if opened:
            panel.open()
            ui.run_javascript(_PICKED_ABOVE_SHEET)

    def line(row: ui.element, show: Callable[[], None]) -> None:
        picks.append((row, show))
        row.on("click", lambda _: pick(row, show))

    with lines:
        for site, found in configurations:
            if site:
                ui.label(site).classes("tk-cfg-site")
            if found.saved != "saved":
                _empty_card(found, live)
                continue
            _summary(found)
            with el("div", "tk-cfg-file"):
                for section in found.sections:
                    line(
                        _section_row(section, found),
                        partial(_section_panel, panel, section, found),
                    )
                line(_code_row(found), partial(_code_panel, panel, found))
                line(_command_row(found), partial(_command_panel, panel, found))
    pick(*picks[0], opened=False)


def _empty_card(found: RunConfiguration | None, live: bool) -> None:
    if live:
        title = "This run's configuration is not saved yet."
        reason = "It appears here when the run has written it."
    elif found is not None and found.saved == "no_longer_saved":
        title = "The run's configuration is no longer saved."
        reason = (
            "Pruning old files removes it, also when the run is kept. "
            "Run the test again to see the configuration of a new run."
        )
    elif found is not None and found.saved == "unreadable":
        title = "This release cannot read the run's configuration."
        reason = "Open it with the release of TesterKit that ran the test."
    else:
        title = "This run saved no configuration."
        reason = (
            "Only pytest runs save one, and older releases of TesterKit saved none. "
            "Run the test again with pytest to see its configuration."
        )
    render_no_data_card(ui.column().classes("w-full"), title=title, reason=reason)


def _text(text: str, classes: str = "") -> ui.label:
    return ui.label(text).classes(f"inline {classes}".strip())


def _summary(found: RunConfiguration) -> None:
    with el("p", "tk-cfg-sum"):
        if found.commit is None:
            _text("This run names no git commit. It saved the settings it used.")
            return
        _text("Commit ")
        _text(found.commit[:7], "tk-mono")
        if found.branch:
            _text(f" on {found.branch}")
        changed = sum(section.changed for section in found.sections)
        files = f"{changed} {'file' if changed == 1 else 'files'} changed and not committed."
        # One other file can change several sections, so these are not counted as files.
        if any(section.elsewhere for section in found.sections):
            files = "settings that were not committed."
        if found.git != "found":
            _text(
                " is not found here."
                if found.git == "commit_not_found"
                else ". Git cannot be read in this project folder."
            )
            if changed:
                _text(" ")
                _text(files, "tk-cfg-b")
        elif changed:
            _text(", with ")
            _text(files, "tk-cfg-b")
        elif found.dirty:
            _text(", with changes that were not committed.")
        elif all(s.state == "committed" and s.problem is None for s in found.sections):
            _text(". Every settings file is as committed.")
        else:
            _text(".")


def _row(glyph: str, kind: str, name: str) -> tuple[ui.element, ui.element]:
    """A line of the list; returns it and its middle cell, for the change."""
    row = hit("tk-cfg-row", lambda: None)
    with row:
        el("span", "tk-cfg-sg", glyph or None)
        with el("span", "tk-cfg-nm"):
            _text(kind, "tk-mute")
            if name:
                _text(" ")
                _text(name, "tk-cfg-b")
        middle = el("span", "tk-cfg-d")
    return row, middle


def _status(row: ui.element, text: str, warn: bool) -> None:
    with row:
        el("span", "tk-cfg-s tk-warn" if warn else "tk-cfg-s tk-mute", text)


def _words(text: str) -> None:
    """*text* that may wrap between words, and after ``.`` ``:`` ``/`` when it must."""
    for piece in filter(None, re.split(r"(?<=[./])|(?<=:)(?!:)", text)):
        el("span", "", piece)
        ui.element("wbr")


def _change(change: SettingChange) -> None:
    """The first change on the row's one line. The old value is what gives way."""
    el("span", "tk-cfg-key", change.label)
    if change.kind != "changed":
        el("span", "tk-cfg-new tk-cfg-b", change.kind)
        return
    old = change.committed or ""
    cut = len(old) - _TAIL if len(old) > 2 * _TAIL else len(old)
    with el("span", "tk-cfg-old tk-cfg-cut" if old[cut:] else "tk-cfg-old"):
        el("span", "tk-cfg-head", old[:cut])
        if old[cut:]:
            el("span", "tk-cfg-tail", old[cut:])
    el("span", "tk-cfg-arrow", "→")
    el("span", "tk-cfg-new tk-cfg-b", change.run or "")


def _status_word(section: SectionVersion, found: RunConfiguration) -> str:
    # "Same settings" is not known of a hidden value.
    if section.state == "same_settings" and section.hidden:
        return _STATES["modified"]
    if section.state == "committed" and section.problem:
        return "Not compared"
    return _STATES[section.state]


def _section_row(section: SectionVersion, found: RunConfiguration) -> ui.element:
    row, middle = _row("~" if section.changed else "", section.kind.title(), section.name)
    with middle:
        if section.changes:
            _change(section.changes[0])
            if more := len(section.changes) - 1:
                el("span", "tk-cfg-more tk-mute", f"and {more} more")
        elif section.changed and section.problem:
            _text(_problem_text(section.problem, (found.commit or "")[:7]), "tk-mute")
        elif section.changed and section.hidden:
            _text(_HIDDEN_VALUE, "tk-mute")
    _status(row, _status_word(section, found), section.changed)
    return row.mark(f"config-{section.kind}")


def _code_row(found: RunConfiguration) -> ui.element:
    row, _ = _row("", "Test code", "")
    row.mark("config-code")
    if found.commit is None:
        _status(row, "Not known", False)
    else:
        _status(row, "May have changed" if found.dirty else "As committed", found.dirty)
    return row


def _counted(number: int, word: str) -> str:
    return f"{number} {word}{'' if number == 1 else 's'}" if number else ""


def _command_row(found: RunConfiguration) -> ui.element:
    row, middle = _row("", "Command line", "")
    counts = (
        _counted(len(found.options), "option"),
        _counted(len(found.env), "environment variable"),
    )
    if not any(counts):
        with middle:
            _text(_NO_OPTIONS, "tk-mute")
    _status(row, ", ".join(filter(None, counts)), False)
    return row.mark("config-command")


def _panel(panel: SidePanel, title: str) -> ui.element:
    return panel.show(title, [PanelTab(key="settings", label="Settings")])["settings"]


def _facts(facts: list[tuple[str, Callable[[], None]]]) -> None:
    with el("dl", "tk-cfg-src"):
        for name, draw in facts:
            el("dt", "", name)
            with el("dd"):
                draw()


def _changes(changes: list[SettingChange]) -> None:
    """Each entry's changes: the setting on its own line, the two values under it."""
    with el("div", "tk-cfg-set"):
        if any(change.kind == "changed" for change in changes):
            with el("div", "tk-cfg-pair tk-cfg-th"):
                el("span", "", "Commit")
                el("span", "", "This run")
        for entry, of_entry in groupby(changes, key=lambda change: change.entry):
            if entry:
                el("div", "tk-cfg-group", entry)
            for change in of_entry:
                with el("div", "tk-cfg-one"):
                    if change.kind != "changed":
                        _words(change.key or change.entry)
                        _text(" ")
                        _text(change.kind, "tk-cfg-b")
                        continue
                    with el("div", "tk-cfg-name"):
                        _words(change.key)
                    with el("div", "tk-cfg-pair"):
                        with el("div"):
                            _words(change.committed or "")
                        with el("div"), el("mark"):
                            _words(change.run or "")


def _settings(settings: list[Setting]) -> None:
    """The run's saved settings by entry, one line each."""
    with el("div", "tk-cfg-set"):
        for entry, of_entry in groupby(settings, key=lambda setting: setting.entry):
            if entry:
                el("div", "tk-cfg-group", entry)
            for setting in of_entry:
                with el("div", "tk-cfg-kv"):
                    with el("span", "tk-mute"):
                        _words(setting.key)
                    with el("span"):
                        _words(setting.value)


def _section_panel(panel: SidePanel, section: SectionVersion, found: RunConfiguration) -> None:
    commit = (found.commit or "")[:7]

    def in_git() -> None:
        if section.state == "inline":
            _text("Not a file: given at launch")
        elif section.state == "unknown":
            _text("The project is not in git")
        elif section.problem and section.state == "committed":
            _text("The definition file was as committed")
        elif section.problem:
            _text(_problem_text(section.problem, commit))
        elif section.elsewhere:
            _text(f"The definition file is as in commit {commit}")
        elif section.state == "modified":
            _text(f"Commit {commit} has another value")
        elif section.hidden:
            _text(_HIDDEN_VALUE)
        elif section.state == "same_settings":
            _text(f"Commit {commit} has the same settings")
        else:
            _text(f"As in commit {commit}")
        if last := section.last_change:
            with el("div"):
                _text("Last change ")
                ui.html(format_datetime(last.date), sanitize=False, tag="span")
                _text(f", {last.author}: {last.message}")
        elif section.history_cut:
            el("div", "", "The history here is incomplete, so the last change is not shown")

    def in_run() -> None:
        if section.problem and section.state == "committed":
            _text(f"Not compared: {_problem_text(section.problem, commit)}")
        elif section.state in ("unknown", "inline") or section.problem:
            _text("The saved settings")
        elif section.elsewhere:
            _text("The difference comes from another file")
            if section.elsewhere_file:
                _text(": ")
                _words(section.elsewhere_file)
        elif section.state == "modified":
            _text("Saved with the change")
        elif section.hidden:
            _text(_HIDDEN_VALUE)
        else:
            _text("The same settings")

    with _panel(panel, f"{section.kind.title()} {section.name}"):
        _facts([("In git", in_git), ("In the run", in_run)])
        if section.changes:
            if found.other_release and not section.elsewhere:
                ran, now = found.other_release
                ui.label(
                    f"Saved by TesterKit {ran}. This is {now}, so some differences may come "
                    "from the release."
                ).classes("tk-cfg-note tk-mute")
            _changes(section.changes)
            if section.hidden:
                ui.label(_HIDDEN_VALUE).classes("tk-cfg-note tk-mute")
        elif section.settings:
            _settings(section.settings)
        elif section.summary:
            ui.label(section.summary)


def _code_panel(panel: SidePanel, found: RunConfiguration) -> None:
    with _panel(panel, "Test code"):
        if found.commit is None:
            ui.label("The run names no git commit, so which test code ran is not known.")
            return
        with el("div"):
            _text("Commit " if found.dirty else "As in commit ")
            _text(found.commit[:7], "tk-mono")
            _text(", perhaps with changes." if found.dirty else ".")
        ui.label(
            "The project had uncommitted changes when the run started. The run saves which "
            "settings files changed, but not the changes in test code."
            if found.dirty
            else "No file that git tracks had uncommitted changes when the run started."
        ).classes("tk-cfg-note tk-mute")


def _command_panel(panel: SidePanel, found: RunConfiguration) -> None:
    with _panel(panel, "Command line"):
        if not found.options:
            ui.label(f"{_NO_OPTIONS}.")
        if found.options:
            with el("pre", "tk-cfg-pre tk-mono"):
                for option in found.options:
                    flag = option.value == "true"
                    el("span", "", option.name if flag else f"{option.name}={option.value}")
            ui.label("These options go before the files.").classes("tk-cfg-note tk-mute")
        if found.env:
            ui.label("Environment variables").classes("tk-mute")
            with el("pre", "tk-cfg-pre tk-mono"):
                for variable in found.env:
                    el("span", "", f"{variable.name}={variable.value}")
