"""The save dialog with its diffs, and the list of what is still needed."""

from __future__ import annotations

import html
import re
from collections.abc import Callable, Sequence
from typing import Any

from nicegui import context, ui
from pydantic import BaseModel, ConfigDict

from testerkit.ui.editor.controls import button
from testerkit.ui.editor.elements import said
from testerkit.ui.editor.icons import icon_svg

_HUNK = re.compile(r"^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@")
_KEY = re.compile(r'^(\s*(?:- )?)([\w./"-]+):(.*)$')
_COMMENT = re.compile(r"(^|\s)#")


class FileDiff(BaseModel):
    """One changed file and its unified diff."""

    model_config = ConfigDict(frozen=True)

    path: str
    diff: str


class Problem(BaseModel):
    """One thing still needed: what, in which file, and which kind of file."""

    model_config = ConfigDict(frozen=True)

    text: str
    file: str
    kind: str | None = None  # an icon: part, fixture, station, instrument or asset


def _comment(text: str) -> str:
    found = _COMMENT.search(text)
    if found is None:
        return html.escape(text)
    at = found.start()
    return f'{html.escape(text[:at])}<span class="tk-c">{html.escape(text[at:])}</span>'


def _yaml_line(text: str) -> str:
    """One YAML line with its key and comment coloured."""
    found = _KEY.match(text)
    if found is None:
        return _comment(text)
    indent, key, rest = found.groups()
    return f'{html.escape(indent)}<span class="tk-k">{html.escape(key)}</span>:{_comment(rest)}'


def yaml_html(text: str, lines: range = range(0)) -> str:
    """A file's text with line numbers; the lines of ``lines`` (from 0) stand out."""
    rows = [
        f'<span class="tk-l{" tk-hi" if number in lines else ""}">'
        f"<i>{number + 1}</i> {_yaml_line(line)}</span>"
        for number, line in enumerate(text.splitlines())
    ]
    return f"<pre>{''.join(rows)}</pre>"


def diff_html(diff: str) -> str:
    """A unified diff as numbered lines: removed ones keep the old number."""
    rows: list[str] = []
    old = new = 0
    in_hunk = False
    for line in diff.splitlines():
        hunk = _HUNK.match(line)
        if hunk:
            if in_hunk:
                rows.append('<span class="tk-l tk-gap"><i></i>  ...</span>')
            old, new, in_hunk = int(hunk[1]), int(hunk[2]), True
            continue
        if not in_hunk or line.startswith("\\"):
            continue
        sign, text = line[:1] or " ", line[1:]
        kind, number = "", new
        if sign == "-":
            kind, number = " tk-del", old
            old += 1
        elif sign == "+":
            kind = " tk-add"
            new += 1
        else:
            old += 1
            new += 1
        rows.append(f'<span class="tk-l{kind}"><i>{number}</i>{sign} {_yaml_line(text)}</span>')
    return f"<pre>{''.join(rows)}</pre>"


def _dialog() -> tuple[ui.dialog, ui.card]:
    """An empty dialog on the page itself, gone once closed."""
    with context.client.content:
        dialog = ui.dialog().classes("tk-dialog")
        with dialog:
            card = ui.card().classes("tk-card")
    dialog.on("hide", dialog.delete)
    return dialog, card


def _heading(text: str) -> None:
    with ui.element("h2"):
        ui.label(text)


def save_dialog(
    files: Sequence[FileDiff],
    on_save: Callable[[], Any],
    *,
    changed: bool = False,
    moved: tuple[str, str] | None = None,
) -> ui.dialog:
    """Show what a save would change, and save only when told to. With ``changed``, say that
    it is not what was shown before; with ``moved``, that the changes were started on the first
    branch and go to the second."""
    dialog, card = _dialog()

    def save() -> Any:
        dialog.close()
        return on_save()

    with card:
        _heading(f"{len(files)} file{'' if len(files) == 1 else 's'} changed")
        if changed:
            ui.label("The changes are different now. Look again before saving.").classes("tk-nd")
        if moved:
            started, now = moved
            with ui.element("div").classes("tk-branch-moved"):
                ui.label(f"You started this on {started}. You are now on {now}. Save it there?")
        for file in files:
            ui.label(file.path).classes("tk-path")
            ui.html(diff_html(file.diff), sanitize=False).classes("tk-diff")
        with ui.element("div").classes("tk-actions"):
            button("Keep editing", dialog.close)
            button(f"Save on {moved[1]}" if moved else "Save", save, primary=True)
    dialog.open()
    return dialog


def problem_list(
    problems: Sequence[Problem],
    on_pick: Callable[[Problem], Any],
    *,
    before: Sequence[Problem] = (),
) -> ui.dialog:
    """List what is still needed; picking one closes the list and calls ``on_pick``.

    ``before`` are the problems that were there before the changes; they follow, muted.
    """
    dialog, card = _dialog()

    def pick(problem: Problem) -> Any:
        dialog.close()
        return on_pick(problem)

    def rows(found: Sequence[Problem], tone: str = "") -> None:
        for problem in found:
            row = ui.element("button").classes(f"tk-problem {tone}".strip())
            row.props["type"] = "button"
            row.on("click", lambda _, problem=problem: pick(problem))
            with row:
                if problem.kind is not None:
                    ui.html(icon_svg(problem.kind), sanitize=False, tag="span")
                said(problem.text, "tk-problem-text")
                ui.label(problem.file).classes("tk-mute")

    with card:
        if problems:
            _heading("Still needed")
            rows(problems)
        if before:
            _heading("Already there before your changes")
            rows(before, "tk-before")
    dialog.open()
    return dialog
