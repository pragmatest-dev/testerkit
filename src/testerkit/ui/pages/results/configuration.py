"""The run page's **Configuration** tab: each file the run used beside what git has.

One line per file, the changed ones first, then the test code and the command line; the
picked line shows in the editors' side panel (:class:`SidePanel`). Names, values, paths
and commit messages are drawn as text elements, never as HTML.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from functools import partial
from pathlib import Path

from nicegui import run, ui

from testerkit.analysis.runs_query import RunsQuery
from testerkit.api.runner import served_project_root
from testerkit.config_versions import (
    Problem,
    RunConfiguration,
    SectionVersion,
    load_run_configuration,
)
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.models import RunSummary
from testerkit.ui.editor.elements import el, hit
from testerkit.ui.editor.frame import PanelTab, SidePanel
from testerkit.ui.pages.versions_urls import versions_url
from testerkit.ui.shared.components import format_datetime, render_no_data_card, render_skeleton
from testerkit.ui.shared.config_parts import (
    HIDDEN_VALUE,
    PICKED_ABOVE_SHEET,
    changes_table,
    facts,
    first_change,
    load_failed,
    settings_list,
    text,
    words,
)

_log = logging.getLogger(__name__)

_STYLESHEET = Path(__file__).parents[2] / "static" / "run_configuration.css"
# Shared, not added by the tab: the tab is filled after the page has been sent. Every rule
# is under .tk-config.
ui.add_css(_STYLESHEET.read_text(encoding="utf-8"), shared=True)

_STATES = {
    "committed": "As committed",
    "modified": "Not committed",
    "same_settings": "Not committed, same settings",
    "unknown": "Saved settings",
    "inline": "Given at launch",
}
_NO_OPTIONS = "No options that choose the configuration"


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

        load_failed(container, "The configuration could not be loaded.", again)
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
            ui.run_javascript(PICKED_ABOVE_SHEET)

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


def _summary(found: RunConfiguration) -> None:
    with el("p", "tk-cfg-sum"):
        if found.commit is None:
            text("This run names no git commit. It saved the settings it used.")
            return
        text("Commit ")
        text(found.commit[:7], "tk-mono")
        if found.branch:
            text(f" on {found.branch}")
        changed = sum(section.changed for section in found.sections)
        files = f"{changed} {'file' if changed == 1 else 'files'} changed and not committed."
        # One other file can change several sections, so these are not counted as files.
        if any(section.elsewhere for section in found.sections):
            files = "settings that were not committed."
        if found.git != "found":
            text(
                " is not found here."
                if found.git == "commit_not_found"
                else ". Git cannot be read in this project folder."
            )
            if changed:
                text(" ")
                text(files, "tk-cfg-b")
        elif changed:
            text(", with ")
            text(files, "tk-cfg-b")
        elif found.dirty:
            text(", with changes that were not committed.")
        elif all(s.state == "committed" and s.problem is None for s in found.sections):
            text(". Every settings file is as committed.")
        else:
            text(".")


def _row(glyph: str, kind: str, name: str) -> tuple[ui.element, ui.element]:
    """A line of the list; returns it and its middle cell, for the change."""
    row = hit("tk-cfg-row", lambda: None)
    with row:
        el("span", "tk-cfg-sg", glyph or None)
        with el("span", "tk-cfg-nm"):
            text(kind, "tk-mute")
            if name:
                text(" ")
                text(name, "tk-cfg-b")
        middle = el("span", "tk-cfg-d")
    return row, middle


def _status(row: ui.element, text: str, warn: bool) -> None:
    with row:
        el("span", "tk-cfg-s tk-warn" if warn else "tk-cfg-s tk-mute", text)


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
            first_change(section.changes[0])
            if more := len(section.changes) - 1:
                el("span", "tk-cfg-more tk-mute", f"and {more} more")
        elif section.changed and section.problem:
            text(_problem_text(section.problem, (found.commit or "")[:7]), "tk-mute")
        elif section.changed and section.hidden:
            text(HIDDEN_VALUE, "tk-mute")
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
            text(_NO_OPTIONS, "tk-mute")
    _status(row, ", ".join(filter(None, counts)), False)
    return row.mark("config-command")


def _panel(panel: SidePanel, title: str) -> ui.element:
    return panel.show(title, [PanelTab(key="settings", label="Settings")])["settings"]


def _section_panel(panel: SidePanel, section: SectionVersion, found: RunConfiguration) -> None:
    commit = (found.commit or "")[:7]

    def in_git() -> None:
        if section.state == "inline":
            text("Not a file: given at launch")
        elif section.state == "unknown":
            text("The project is not in git")
        elif section.problem and section.state == "committed":
            text("The definition file was as committed")
        elif section.problem:
            text(_problem_text(section.problem, commit))
        elif section.elsewhere:
            text(f"The definition file is as in commit {commit}")
        elif section.state == "modified":
            text(f"Commit {commit} has another value")
        elif section.hidden:
            text(HIDDEN_VALUE)
        elif section.state == "same_settings":
            text(f"Commit {commit} has the same settings")
        else:
            text(f"As in commit {commit}")
        if last := section.last_change:
            with el("div"):
                text("Last change ")
                ui.html(format_datetime(last.date), sanitize=False, tag="span")
                text(f", {last.author}: {last.message}")
        elif section.history_cut:
            el("div", "", "The history here is incomplete, so the last change is not shown")

    def in_run() -> None:
        if section.problem and section.state == "committed":
            text(f"Not compared: {_problem_text(section.problem, commit)}")
        elif section.state in ("unknown", "inline") or section.problem:
            text("The saved settings")
        elif section.elsewhere:
            text("The difference comes from another file")
            if section.elsewhere_file:
                text(": ")
                words(section.elsewhere_file)
        elif section.state == "modified":
            text("Saved with the change")
        elif section.hidden:
            text(HIDDEN_VALUE)
        else:
            text("The same settings")

    with _panel(panel, f"{section.kind.title()} {section.name}"):
        facts([("In git", in_git), ("In the run", in_run)])
        if section.changes:
            if found.other_release and not section.elsewhere:
                ran, now = found.other_release
                ui.label(
                    f"Saved by TesterKit {ran}. This is {now}, so some differences may come "
                    "from the release."
                ).classes("tk-cfg-note tk-mute")
            changes_table(section.changes, "Commit", "This run")
            if section.hidden:
                ui.label(HIDDEN_VALUE).classes("tk-cfg-note tk-mute")
        elif section.settings:
            settings_list(section.settings)
        elif section.summary:
            ui.label(section.summary)
        if section.state != "inline" and section.path:
            name = "the project" if section.kind == "project" else section.name
            ui.link(f"All versions of {name}", versions_url(section.kind, section.name)).classes(
                "tk-cfg-all text-accent hover:underline"
            )


def _code_panel(panel: SidePanel, found: RunConfiguration) -> None:
    with _panel(panel, "Test code"):
        if found.commit is None:
            ui.label("The run names no git commit, so which test code ran is not known.")
            return
        with el("div"):
            text("Commit " if found.dirty else "As in commit ")
            text(found.commit[:7], "tk-mono")
            text(", perhaps with changes." if found.dirty else ".")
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
