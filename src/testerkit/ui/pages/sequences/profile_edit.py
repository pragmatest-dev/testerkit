"""What the sequence editor changes in a profile's file. No UI code here."""

from __future__ import annotations

import copy
from collections.abc import Callable
from typing import Any

from testerkit import store
from testerkit.config_errors import ConfigError
from testerkit.editing import Edit, SetValue, Workspace
from testerkit.models.project import DEVELOPMENT
from testerkit.ui.editor.changes import FileEditor
from testerkit.ui.editor.values import Refused, as_map
from testerkit.ui.pages.sequences import editor_data as data
from testerkit.ui.pages.sequences import params, profile_layer, question

_SAID = {
    "requires": "needs",
    "timeout_seconds": "timeout",
    "skip": "skip reason",
    "test_phase": "phase",
    "auto_confirm": "auto answers",
}
# what ``All`` takes back: the steps, and the settings a sequence has too
OF_THE_SEQUENCE = ("params", "roles", "on_fail", "on_error", "timeout_seconds", "steps")


def said(field: str) -> str:
    """What a field is called in the line under the list."""
    return _SAID.get(field, field.replace("_", " "))


class ProfileEditor(data.Editor):
    """The changes to the profile of a tab, each one undo step. The sequence's editor, writing
    into the profile: ``sequence`` is the one of the tab, with the profile laid over it."""

    def __init__(self, sequence: data.Sequence) -> None:
        FileEditor.__init__(self, sequence.ws, "profile", sequence.layer)
        self.sequence = sequence

    def refuse_impossible(self, label: str, edits: list[Edit]) -> Workspace | None:
        """Also refuse a change after which the profile no longer loads, with the message a
        run would give."""
        trial = super().refuse_impossible(label, edits)
        if trial is None or self.sequence.error:
            return trial
        with trial.reading():
            try:
                store.load_profile(store.definition_path("profile", self.id, self.ws.root)[0])
            except ConfigError as exc:
                where = f"{exc.field}: " if exc.field else ""
                said = f"{where}{exc.problem.rstrip('.')}. {exc.fix or ''}".strip()
                raise Refused(said) from exc
        return trial

    def _at(self, step: str | None) -> tuple[tuple[str | int, ...], dict[str, Any]]:
        """Where the step's entry is in the profile, and the step as a run has it."""
        if not step:
            return (), self.sequence.all
        return ("steps", step), self.sequence.steps[step]

    def set(self, step: str | None, key: str, value: Any, name: str = "") -> None:
        """Set a field of the entry of ``step``, or of the whole run without one, or one
        ``name`` of a field that changes name by name. A value the run would have anyway takes
        the entry out, and so does an empty one. A ``None`` for a name is written: it removes
        that name, or records a measurement without judging it."""
        step = step or ""
        if key == "skip" and isinstance(value, str):
            value = True if value.strip() == "true" else value if value.strip() else None
        if value == "" or (value is None and not name) or self._follows(step, key, name, value):
            self.take_back(step, key, name)
            return
        path = ("steps", step, key) if step else (key,)
        edit = self._made((*path, name) if name else path, value)
        self.commit(f"{step or 'Whole run'}: {name or said(key)} changed", [edit])

    def _follows(self, step: str, field: str, name: str, value: Any) -> bool:
        """Whether the run has ``value`` without the entry."""
        base = self.sequence.base
        assert base is not None
        return profile_layer.is_same(base.all, self.own, base.by_name, step, field, name, value)

    def _made(self, path: tuple[str | int, ...], value: Any) -> SetValue:
        """The edit that sets ``path``, the parents that are missing with it."""
        held: Any = self.own
        for at, key in enumerate(path[:-1]):
            if not isinstance(held.get(key), dict):
                for inner in reversed(path[at + 1 :]):
                    value = {inner: value}
                return self._set(path[: at + 1], value)
            held = held[key]
        return self._set(path, value)

    def retry(self, step: str | None, value: str) -> None:
        """Set how often a step is tried again. ``delay`` and ``when`` of the step stay, as the
        profile's ``retry:`` replaces the whole of it."""
        if not value:
            self.take_back(step or "", "retry")
            return
        base = self.sequence.base
        assert base is not None
        held = as_map(base.steps.get(step or "", {}).get("retry") or base.all.get("retry"))
        kept = {k: v for k, v in held.items() if k in ("delay", "when")}
        self.set(step, "retry", {"max_retries": int(value), **kept})

    def param(self, step: str | None, name: str, text: str) -> None:
        """Set what was typed for an argument of a step, or for a param of the whole run."""
        base = self.sequence.base
        assert base is not None
        text = text.strip()
        if text and step and name not in as_map(base.steps.get(step, {}).get("params")):
            # the step states nothing for it, so the run has the test's default
            line = next((p for p in params.step_params(base, step).lines if p.name == name), None)
            if line is not None and not line.said and text == (line.text or line.default):
                text = ""
        if text:
            self._put_param(step, name, data.param_value(base, step, text))
        else:
            self.take_back(step or "", "params", name)

    def _put_param(self, step: str | None, name: str, value: Any) -> None:
        self.set(step, "params", value, name)

    def _ask(self, step: str, label: str, change: Callable[[dict[str, Any]], None]) -> None:
        """Change a step's prompt. A profile states the whole of it."""
        base = self.sequence.base
        assert base is not None
        now = copy.deepcopy(question.written(self.sequence.steps[step]))
        change(now)
        if now == question.written(base.steps[step]):
            self.take_back(step, "prompt")
        elif now != question.written(self.sequence.steps[step]):
            whole = now["message"] if set(now) == {"message"} else now
            self.commit(label, [self._made(("steps", step, "prompt"), whole)])

    def take_back(self, step: str, field: str = "", name: str = "") -> None:
        """Take out what the profile states for one value, or for everything of a step. The
        last one of an entry takes the entry with it."""
        path = tuple(x for x in ("steps" if step else "", step, field, name) if x)
        above = [self.own]
        for key in path[:-1]:
            above.append(as_map(above[-1].get(key)))
        if path[-1] not in above[-1]:
            return
        while len(path) > 1 and len(above[len(path) - 1]) == 1:
            path = path[:-1]
        taken = name or (said(field) if field else "everything")
        label = f"{step or 'Whole run'}: {taken} as in the sequence"
        self.commit(label, [self._remove(path)])

    def take_back_all(self) -> None:
        """Take out what the profile states of the sequence's steps and settings. Its name,
        phase, description and what only a profile states stay."""
        edits: list[Edit] = [self._remove((key,)) for key in OF_THE_SEQUENCE if key in self.own]
        if edits:
            self.commit(f"{self.id}: steps and settings as in the sequence", edits)


def _free(ws: Workspace, stem: str, make: Callable[[str], Any]) -> str:
    """``stem``, else the first of ``stem_2``, ``stem_3`` and so on that ``make`` can make."""
    number = 1
    while True:
        name = stem if number == 1 else f"{stem}_{number}"
        number += 1
        if name in {f.id for f in ws.changed() if f.kind == "profile"}:
            continue
        try:
            make(name)
        except ConfigError:
            continue
        return name


def new_profile(ws: Workspace, sequence_id: str) -> str:
    """A new, unsaved profile of the sequence; its name."""
    content = {"sequence": sequence_id, "test_phase": DEVELOPMENT}
    return _free(ws, "new_profile", lambda name: ws.new("profile", name, dict(content)))


def duplicate_profile(ws: Workspace, id: str) -> str:
    """A new, unsaved profile with the text of ``id``; its name."""
    return _free(ws, f"{id}_copy", lambda name: ws.duplicate("profile", id, name))


def _default_of(ws: Workspace, id: str) -> list[str]:
    """What names the profile, so that a rename or delete would break it."""
    return ["testerkit.yaml as default_profile"] if profile_layer.default_name(ws) == id else []


def rename_profile(ws: Workspace, id: str, text: str) -> str:
    """Give the profile another name; returns it. Refused while it is the default."""
    return FileEditor(ws, "profile", id).rename_file(text, _default_of(ws, id))


def delete_profile(ws: Workspace, id: str) -> None:
    """Delete the profile with the next save; refused while it is the default."""
    if _default_of(ws, id):
        raise Refused(
            f"{id} is named by testerkit.yaml as default_profile. Deleting it would break that."
        )
    ws.delete("profile", id)
