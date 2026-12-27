"""What the sequence editor changes in a profile's file. No UI code here."""

from __future__ import annotations

import copy
import re
from collections.abc import Callable, Sequence
from typing import Any

from testerkit import store
from testerkit.config_errors import ConfigError
from testerkit.editing import Edit, RemoveValue, SetValue, Workspace
from testerkit.models.project import DEVELOPMENT
from testerkit.ui.editor.changes import FileEditor
from testerkit.ui.editor.sweeps import Layers, SweepPlace
from testerkit.ui.editor.values import Refused, as_map
from testerkit.ui.pages.sequences import editor_data as data
from testerkit.ui.pages.sequences import params, profile_layer, question, sweeps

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

    def _entry_of(self, step: str) -> dict[str, Any]:
        """What the profile states of the step."""
        return as_map(as_map(self.own.get("steps")).get(step))

    def commit(self, label: str, edits: list[Edit], *, copied_from: str = "") -> None:
        super().commit(label, self._in_place(edits), copied_from=copied_from)

    def _in_place(self, edits: list[Edit]) -> list[Edit]:
        """The edits as they fit a profile, which has few of their parents: a missing one
        comes with the value, and an entry left empty goes with its last one."""
        held = copy.deepcopy(self.own)
        made: list[Edit] = []
        for edit in edits:
            if isinstance(edit, SetValue):
                node: Any = held
                path: tuple[str | int, ...] = edit.path
                value = edit.value
                for at, key in enumerate(edit.path[:-1]):
                    if isinstance(node, list):
                        child = node[int(key)] if int(key) < len(node) else None
                    else:
                        child = node.get(key)
                    if not isinstance(child, dict | list):
                        for inner in reversed(edit.path[at + 1 :]):
                            value = {inner: value}
                        path = edit.path[: at + 1]
                        break
                    node = child
                if isinstance(node, list) and path[-1] == len(node):
                    node.append(None)
                node[path[-1]] = copy.deepcopy(value)  # type: ignore[index]
                edit = self._set(path, value)
            elif isinstance(edit, RemoveValue):
                above: list[Any] = [held]
                for key in edit.path[:-1]:
                    above.append(above[-1][key])
                keys: tuple[str | int, ...] = edit.path
                if keys[0] == "steps" and all(isinstance(key, str) for key in keys):
                    while len(keys) > 1 and len(above[len(keys) - 1]) == 1:
                        keys = keys[:-1]
                del above[len(keys) - 1][keys[len(keys) - 1]]
                edit = self._remove(keys)
            made.append(edit)
        return made

    def _limits_at(self, step: str) -> tuple[tuple[str | int, ...], dict[str, Any]]:
        return ("steps", step), self._entry_of(step)

    def _as_below(self, step: str, name: str, entry: Any) -> bool:
        return self._follows(step, "limits", name, entry)

    def sweep_place(self, item: str | None) -> SweepPlace:
        """Where the profile's loops of a step are. While it states none, the sequence's hold,
        without the names the profile gives a value."""
        if item is None:
            raise Refused("A profile cannot change the sweeps of the whole run.")
        base = self.sequence.base
        assert base is not None
        entry = self._entry_of(item)
        given = as_map(entry.get("params"))
        below = _without(sweeps.place(base, item).layers, given)
        return SweepPlace(("steps", item), entry, below)

    def sweep_comments(self, item: str | None) -> list[str]:
        lines = self.ws.text(self.kind, self.id).splitlines()
        own = entry_lines(lines, item or "")
        found = (re.search(r"(?:^|\s)#\s*(.+?)\s*$", lines[i]) for i in own)
        return [match[1] for match in found if match]

    def sweep_beside(
        self, item: str | None, name: str, values: list[Any] | None
    ) -> tuple[list[Edit], str]:
        held = as_map(self._entry_of(item or "").get("params"))
        if values is not None or name not in held:
            return [], ""
        removed = self._remove(("steps", item or "", "params", name))
        return [removed], f". Its value {params.shown_value(held[name])} is removed"

    def _sweep_write(
        self,
        place: SweepPlace,
        layers: Layers,
        fine: Sequence[Edit],
        label: str,
        more: Sequence[Edit],
    ) -> None:
        if layers != place.fallback:
            if not layers and place.stated:  # or the sequence's loops would come back
                fine = [self._set((*place.path, "sweeps"), [])]
            super()._sweep_write(place, layers, fine, label, more)
            return
        # the run has these loops without the entry
        gone: list[Edit] = [self._remove((*place.path, "sweeps"))] if place.stated else []
        self.commit(label, [*gone, *more])

    def take_back_sweeps(self, step: str) -> None:
        """The loops of a step as in the sequence: the profile's loops go, and the values it
        gives names the sequence sweeps."""
        base = self.sequence.base
        assert base is not None
        entry = self._entry_of(step)
        names = {name for layer in sweeps.place(base, step).layers for name in layer}
        edits: list[Edit] = [
            self._remove(("steps", step, "params", name))
            for name in as_map(entry.get("params"))
            if name in names
        ]
        if "sweeps" in entry:
            edits.append(self._remove(("steps", step, "sweeps")))
        if edits:
            self.commit(f"{step}: sweeps as in the sequence", edits)

    def _over_sweep(self, step: str, name: str, value: Any) -> None:
        """A value for a name the profile sweeps takes the name out of its loops."""
        base = self.sequence.base
        assert base is not None
        entry = self._entry_of(step)
        layers = _without(entry["sweeps"], {name: None})
        below = _without(sweeps.place(base, step).layers, {**as_map(entry.get("params")), name: 0})
        # judged beside the loops the entry is left with
        left = {k: v for k, v in entry.items() if k != "sweeps"}
        if layers != below:
            left["sweeps"] = layers
        written = {**self.own, "steps": {**as_map(self.own.get("steps")), step: left}}
        edits: list[Edit] = []
        if not self._follows(step, "params", name, value, written):
            edits.append(self._set(("steps", step, "params", name), value))
        elif name in as_map(entry.get("params")):
            edits.append(self._remove(("steps", step, "params", name)))
        path = ("steps", step, "sweeps")
        edits.append(self._remove(path) if layers == below else self._set(path, layers))
        self.commit(f"{step}: {name} changed, and is no longer swept", edits)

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
        held = self._entry_of(step) if step else self.own
        if name:
            held, key_of = as_map(held.get(key)), name
        else:
            key_of = key
        if key_of in held and profile_layer.alike(held[key_of], value):
            return  # the file states it already
        if value == "" or (value is None and not name) or self._follows(step, key, name, value):
            self.take_back(step, key, name)
            return
        path = ("steps", step, key) if step else (key,)
        edit = self._set((*path, name) if name else path, value)
        self.commit(f"{step or 'Whole run'}: {name or said(key)} changed", [edit])

    def _follows(
        self,
        step: str,
        field: str,
        name: str,
        value: Any,
        written: dict[str, Any] | None = None,
    ) -> bool:
        """Whether a run does the same without the entry, beside what else ``written`` states."""
        base = self.sequence.base
        assert base is not None
        written = self.own if written is None else written
        return profile_layer.is_same(base.below, written, step, field, name, value)

    def retry(self, step: str | None, value: str) -> None:
        """Set how often a step is tried again. ``delay`` and ``when`` of the step stay, as the
        profile's ``retry:`` replaces the whole of it."""
        if not value:
            self.take_back(step or "", "retry")
            return
        base = self.sequence.base
        assert base is not None
        held = base.retry_of(base.steps[step])[0] if step else as_map(base.all.get("retry"))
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
        layers = self._entry_of(step).get("sweeps") or [] if step else []
        if step and any(name in as_map(layer) for layer in layers):
            self._over_sweep(step, name, value)
        else:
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
            self.commit(label, [self._set(("steps", step, "prompt"), whole)])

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


def _without(layers: Layers, names: dict[str, Any]) -> Layers:
    """The loops without the names, a loop left empty with them."""
    kept = ({n: v for n, v in as_map(layer).items() if n not in names} for layer in layers)
    return [layer for layer in kept if layer]


def entry_lines(lines: list[str], step: str) -> range:
    """The lines (from 0) a profile's text spends on its entry for a step."""
    start = next((i for i, x in enumerate(lines) if x.strip().startswith(f"{step}:")), None)
    if start is None:
        return range(0)
    depth = len(lines[start]) - len(lines[start].lstrip())
    end = start + 1
    while end < len(lines) and len(lines[end]) - len(lines[end].lstrip()) > depth:
        end += 1
    return range(start, end)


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
