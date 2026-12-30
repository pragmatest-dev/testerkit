"""The project settings as the editor reads and changes them. No UI code here.

What is shown holds no password: the user and password of an address are dots in every value,
key, comment, diff and message.
"""

from __future__ import annotations

from typing import Any, get_args

from pydantic import ValidationError

from testerkit import store
from testerkit.config_errors import ConfigError
from testerkit.editing import Edit, RenameKey, Workspace
from testerkit.execution.redaction import HIDDEN
from testerkit.models.config_problem import config_error_from_validation
from testerkit.models.data_options import ChannelOptions, SessionOptions
from testerkit.models.project import (
    DEFAULT_ON,
    DEVELOPMENT,
    MultiSiteConfig,
    PhasePolicy,
    PolicyName,
    ProjectConfig,
)
from testerkit.ui.editor.changes import FileEditor, in_view
from testerkit.ui.editor.hidden import ADDRESSES, NOT_SHOWN, hidden_for
from testerkit.ui.editor.project import folder_contents
from testerkit.ui.editor.values import Refused, as_map, plain, some, typed_words, words_text
from testerkit.ui.pages.sequences import question

ID = "testerkit"
_TYPE_IT_ALL = "Type the whole address, password included: the dots stand for what is hidden."

WORDS: dict[PolicyName, str] = {
    "require_limits": "Each verify has a limit",
    "require_uut_serial_number": "The unit has a serial number",
    "require_inputs": "Each required input has a value",
    "require_committed_files": "The files the run uses are committed to git",
    "require_all_steps": "All steps of the sequence run",
    "require_real_hardware": "No mock instruments",
    "require_operator_answers": "A person answers the prompts",
    "require_fixture_serial_number": "A serialized fixture has a serial number",
    "require_calibration": "Real instruments are in calibration",
    "require_characteristics": "Each measurement names a characteristic of the part",
    "require_band_coverage": "Instrument accuracy is stated for all conditions of the part",
}
"""A requirement in a few words; one without them shows its field's description."""


def requirements() -> list[tuple[PolicyName, str]]:
    """Every requirement of the model with its words, those on by default first."""
    rest = [name for name in get_args(PolicyName) if name not in DEFAULT_ON]
    return [
        (name, WORDS.get(name) or PhasePolicy.model_fields[name].description or name)
        for name in (*DEFAULT_ON, *rest)
    ]


def usual(path: tuple[str, ...]) -> str:
    """The value that holds where the file states none, as a number field shows it."""
    section, key = path
    model = {
        "session": SessionOptions,
        "channels": ChannelOptions,
        "multi_site": MultiSiteConfig,
    }[section]
    return plain(model.model_fields[key].default)


class Project:
    """testerkit.yaml with its unsaved changes."""

    def __init__(self, workspace: Workspace) -> None:
        self.ws = workspace
        self.root = workspace.root
        try:
            self.content: dict[str, Any] = workspace.content("project", ID)
            self.text = workspace.text("project", ID)
            self.exists = True
        except ConfigError:
            self.content, self.text, self.exists = {}, "", False
        self.hidden = hidden_for(workspace)
        self.shown: dict[str, Any] = self.hidden.value(self.content)

    def hide(self, text: str) -> str:
        """*text*, a message, as it may go to the browser."""
        return self.hidden.text(text)

    def shown_text(self) -> str:
        """The file for the YAML panel."""
        shown = self.hidden.file(self.text, self.root / "testerkit.yaml")
        return NOT_SHOWN if shown is None else shown

    def value(self, path: tuple[str, ...]) -> Any:
        """A setting as it may be shown."""
        found: Any = self.content
        for step in path:
            found = as_map(found).get(step)
        return self.hidden.value(found, address=path in ADDRESSES)

    def hidden_in(self, path: tuple[str, ...]) -> bool:
        found: Any = self.content
        for step in path:
            found = as_map(found).get(step)
        return isinstance(found, str) and self.value(path) != found

    # -- phases ----------------------------------------------------------------

    @property
    def phases(self) -> list[str]:
        declared = [str(name) for name in as_map(self.content.get("phases"))]
        return [DEVELOPMENT, *(name for name in declared if name != DEVELOPMENT)]

    def written(self, phase: str, name: PolicyName) -> bool | None:
        return as_map(as_map(self.content.get("phases")).get(phase)).get(name)

    @staticmethod
    def holds_usually(phase: str, name: PolicyName) -> bool:
        return PhasePolicy().setting(name, phase)

    def holds(self, phase: str, name: PolicyName) -> bool:
        written = self.written(phase, name)
        # A value that is not true or false does not load; the model says so.
        return written if isinstance(written, bool) else self.holds_usually(phase, name)

    def users(self, phase: str) -> list[str]:
        """The profiles that name the phase."""
        return [
            f"profiles/{name}.yaml"
            for name, content in folder_contents(self.ws, "profiles").items()
            if content.get("test_phase") == phase
        ]

    # -- prompts and names -----------------------------------------------------

    def entries(self, mapping: str) -> dict[str, Any]:
        return as_map(self.content.get(mapping))

    def prompts(self) -> dict[str, question.Question]:
        found = {}
        for name, entry in self.entries("required_inputs").items():
            held = question.written({"prompt": entry})
            choices = [plain(choice) for choice in held.get("choices") or []]
            found[str(name)] = question.Question(
                message=self.hidden.value(str(held.get("message") or "")),
                kind=str(held.get("prompt_type") or "confirm"),
                choices=self.hidden.value(choices),
                choices_text=self.hidden.value(words_text(choices)),
                unit=str(held.get("unit") or ""),
            )
        return found

    # -- what a default can name -----------------------------------------------

    def options(self, key: str) -> list[str]:
        """What the project has for one of the ``default_*`` settings."""
        if key == "default_station":
            try:
                return sorted(s.id for s, _ in store.selectable_stations(self.root))
            except ConfigError:
                return sorted(folder_contents(self.ws, "stations"))
        folder = f"{key.removeprefix('default_')}s"
        return sorted(folder_contents(self.ws, folder))


class Editor(FileEditor):
    """testerkit.yaml, to change."""

    words = {
        "name": "Name",
        "data_dir": "Results folder",
        "server.url": "Server address",
        "files.backend": "Attachment address",
        "default_station": "Station",
        "default_fixture": "Fixture",
        "default_sequence": "Sequence",
        "default_profile": "Profile",
        "mock_instruments": "Instruments",
        "session.idle_lease_seconds": "Session timeout",
        "channels.display_max_points": "Chart points",
        "multi_site.child_grace_seconds": "Site stop time",
    }

    def __init__(self, workspace: Workspace) -> None:
        super().__init__(workspace, "project", ID)

    def _put(self, path: tuple[str, ...], value: Any) -> Edit:
        """The edit that gives ``path`` this value, with what is above it."""
        holder: Any = self.own
        for depth, step in enumerate(path[:-1]):
            if not isinstance(holder.get(step), dict):
                for key in reversed(path[depth + 1 :]):
                    value = {key: value}
                return self._set(path[: depth + 1], value)
            holder = holder[step]
        return self._set(path, value)

    def _drop(self, path: tuple[str, ...]) -> list[Edit]:
        """Remove ``path``, and each map that holds nothing else."""
        holder: Any = self.own
        held = [holder]
        for step in path:
            if not isinstance(holder, dict) or step not in holder:
                return []
            holder = holder[step]
            held.append(holder)
        depth = len(path)
        while depth > 1 and len(held[depth - 1]) == 1:
            depth -= 1
        return [self._remove(path[:depth])]

    def value(self, path: tuple[str, ...], value: Any) -> None:
        """Set one setting; empty, or the usual real or simulated, removes it."""
        name = self.words[".".join(path)]
        if isinstance(value, str):
            value = value.strip()
            if HIDDEN in value:
                raise Refused(_TYPE_IT_ALL)
        if value is None or value == "" or (path == ("mock_instruments",) and value is False):
            edits = self._drop(path)
        else:
            if isinstance(value, float) and value.is_integer():
                value = int(value)
            edits = [self._put(path, value)]
        self.commit(f"{name} changed", edits)

    # -- phases ----------------------------------------------------------------

    def _phase(self, name: str) -> str:
        if HIDDEN in name:
            raise Refused("Change this one in the file: its name holds a password.")
        return name

    def tick(self, phase: str, name: PolicyName) -> None:
        """Turn a requirement the other way; back at the usual, the file says nothing."""
        project = Project(self.ws)
        now = not project.holds(self._phase(phase), name)
        path = ("phases", phase, name)
        label = f"{phase} {'now' if now else 'no longer'} requires: {WORDS.get(name, name)}"
        if now != project.holds_usually(phase, name):
            self.commit(label, [self._put(path, now)])
            return
        phases = as_map(self.own.get("phases"))
        if phase == DEVELOPMENT:  # it needs no entry
            self.commit(label, self._drop(path))
        elif name in as_map(phases.get(phase)):
            self.commit(label, [self._remove(path)])

    def add_phase(self) -> str:
        name = _free("new_phase", [DEVELOPMENT, *as_map(self.own.get("phases"))])
        self.commit(f"Added the phase {name}", [self._put(("phases", name), {})])
        return name

    def _named(self, phase: str, what: str) -> None:
        if phase == DEVELOPMENT:
            raise Refused("development is always there.")
        if users := Project(self.ws).users(self._phase(phase)):
            them = "them" if len(users) > 1 else "that"
            raise Refused(f"{phase} is named by {some(users)}. {what} it would break {them}.")

    def rename_phase(self, old: str, text: str) -> str:
        new = text.strip()
        if new == old:
            return old
        self._named(old, "Renaming")
        if not new:
            raise Refused("A phase needs a name.")
        if HIDDEN in new or new == DEVELOPMENT or new in as_map(self.own.get("phases")):
            raise Refused(f"{new} is taken.")
        self.commit(f"Renamed to {new}", [self._rename(("phases", old), new)])
        return new

    def delete_phase(self, name: str) -> None:
        self._named(name, "Deleting")
        self.commit(f"Deleted the phase {name}", self._drop(("phases", name)))

    # -- prompts ---------------------------------------------------------------

    def _rename(self, path: tuple[str, ...], name: str) -> RenameKey:
        return RenameKey(kind="project", id=ID, path=path, name=name)

    def add_prompt(self) -> str:
        name = _free("new_input", as_map(self.own.get("required_inputs")))
        self.commit(f"Added {name}", [self._put(("required_inputs", name), {"message": ""})])
        return name

    def delete_prompt(self, name: str) -> None:
        self.commit(f"Deleted {name}", self._drop(("required_inputs", self._phase(name))))

    def rename_prompt(self, old: str, text: str) -> str:
        return self._renamed("required_inputs", old, text, {"message": "text"})

    def _prompt(self, name: str, label: str, change: Any) -> None:
        """Change a prompt's mapping; one that is only its text stays one line."""
        was = as_map(self.own.get("required_inputs")).get(self._phase(name))
        now = dict(question.written({"prompt": was}))
        now = change(now) or now
        if set(now) == {"message"} and not isinstance(was, dict):
            now_written: Any = now["message"]
        else:
            now_written = now
        path = ("required_inputs", name)
        self.commit(f"{name}: {label}", self.merge(path, was, now_written))

    def prompt_text(self, name: str, text: str) -> None:
        if HIDDEN in text:
            raise Refused(_TYPE_IT_ALL)
        self._prompt(name, "prompt changed", lambda q: q.update(message=text))

    def prompt_kind(self, name: str, kind: str) -> None:
        was = question.written({"prompt": as_map(self.own.get("required_inputs")).get(name)})
        if kind == str(was.get("prompt_type") or "confirm"):
            return
        now, dropped = question.kind_change(was, kind)
        label = f"answer: {question.KINDS[kind].lower()}"
        if dropped:
            label += f". Dropped: {', '.join(dropped)}"
        self._prompt(name, label, lambda _: now)

    def prompt_choices(self, name: str, text: str) -> None:
        if HIDDEN in text:
            raise Refused(_TYPE_IT_ALL)
        choices = list(dict.fromkeys(typed_words(text)))

        def change(asked: dict[str, Any]) -> None:
            if choices:
                asked["choices"] = choices
            else:
                asked.pop("choices", None)

        self._prompt(name, "choices changed", change)

    def prompt_unit(self, name: str, unit: str) -> None:
        def change(asked: dict[str, Any]) -> None:
            if unit:
                asked["unit"] = unit
            else:
                asked.pop("unit", None)

        self._prompt(name, "unit changed", change)

    # -- names and units -------------------------------------------------------

    def add_entry(self, mapping: str) -> str:
        name = _free(_NEW[mapping], as_map(self.own.get(mapping)))
        value: Any = {} if mapping == "condition_names" else {"quantity": "dimensionless"}
        self.commit(f"Added {name}", [self._put((mapping, name), value)])
        return name

    def delete_entry(self, mapping: str, name: str) -> None:
        self.commit(f"Deleted {name}", self._drop((mapping, self._phase(name))))

    def rename_entry(self, mapping: str, old: str, text: str) -> str:
        held = as_map(as_map(self.own.get(mapping)).get(old))
        return self._renamed(mapping, old, text, held)

    def _renamed(self, mapping: str, old: str, text: str, entry: dict[str, Any]) -> str:
        new = text.strip()
        if new == old:
            return old
        if not new:
            raise Refused("It needs a name.")
        if HIDDEN in new or new in as_map(self.own.get(mapping)):
            raise Refused(f"{new} is taken.")
        # the model's own word on the name
        try:
            ProjectConfig.model_validate({"name": "name", mapping: {new: entry}})
        except ValidationError as exc:
            raise Refused(in_view(config_error_from_validation(exc, None))) from exc
        self.commit(f"Renamed to {new}", [self._rename((mapping, self._phase(old)), new)])
        return new

    def entry_value(self, mapping: str, name: str, key: str, value: str) -> None:
        if HIDDEN in value:
            raise Refused(_TYPE_IT_ALL)
        was = as_map(self.own.get(mapping)).get(self._phase(name))
        path = (mapping, name, key)
        if not value.strip():
            edits: list[Edit] = [self._remove(path)] if key in as_map(was) else []
        elif isinstance(was, dict):
            edits = [self._set(path, value.strip())]
        else:
            edits = [self._set((mapping, name), {key: value.strip()})]
        self.commit(f"{name}: {key} changed", edits)


_NEW = {"condition_names": "new_condition", "units": "new_unit"}


def _free(stem: str, taken: Any) -> str:
    name, number = stem, 2
    while name in taken:
        name, number = f"{stem}_{number}", number + 1
    return name
