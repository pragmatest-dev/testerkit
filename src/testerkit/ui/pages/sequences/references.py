"""Where a step is named, and what of its settings fit another test. No UI code here.

A step is named by the ``requires:`` of other steps, by ``{output: <step>}`` in their
``params:``, by the sequence's ``auto_answers:`` (a question), and by the ``steps:`` of every
profile that runs the sequence, itself or through a call: their keys (``call/step``), their
``requires:`` and their ``params:``.
"""

from __future__ import annotations

from collections.abc import Collection, Iterator
from typing import Any

from pydantic import BaseModel, ConfigDict

from testerkit.editing import Edit, RemoveValue, RenameKey, SetValue, Workspace
from testerkit.execution.sequence import is_output_ref
from testerkit.ui.editor.project import folder_contents
from testerkit.ui.editor.values import as_list, as_map

_LISTS = ("setup", "steps", "main", "cleanup")
# what a dropped key is called on the page, where it is not the key itself
_DROPPED = {"timeout_seconds": "timeout", "auto_answers": "stand-in answers"}


def answers_of(step: dict[str, Any]) -> list[str]:
    """The questions whose answer the step's params take."""
    values = as_map(step.get("params")).values()
    return list(dict.fromkeys(str(v["output"]) for v in values if is_output_ref(v)))


def needs_of(step: dict[str, Any]) -> Iterator[tuple[str, str]]:
    """The steps one must come after, each with why."""
    for name in as_list(step.get("requires")):
        yield str(name), "needs"
    for name in answers_of(step):
        yield name, "takes the answer of"


class Fits(BaseModel):
    """What another test or sequence can take of a step's settings; ``None`` is anything,
    where the code does not say."""

    model_config = ConfigDict(frozen=True)

    fields: frozenset[str] | None = None
    """The keys a step of the kind may hold; ``None`` for a test or an action."""
    arguments: set[str] | None = None
    sweeps: set[str] | None = None
    roles: set[str] | None = None
    limits: set[str] | None = None
    """The measurement names; empty for a kind that takes no limits."""
    prompts: set[str] | None = None


def keys_in_step(step: dict[str, Any], fits: Fits, dropped: list[str]) -> Iterator[tuple[str, Any]]:
    """The keys of a step (or of a profile's entry) that have to change for it to fit, each
    with its new value, ``None`` to take it out. What goes is added to ``dropped``."""
    for key, value in step.items():
        if key in ("name", "test", "action", "sequence"):
            continue
        if fits.fields is not None and key not in fits.fields:
            dropped.append(_DROPPED.get(key, key))
            yield key, None
            continue
        allowed, said = {
            "params": (fits.arguments, "params"),
            "limits": (fits.limits, "limits"),
            "roles": (fits.roles, "roles"),
            "auto_answers": (fits.prompts, "stand-in answers"),
        }.get(key, (None, ""))
        if key == "sweeps" and fits.sweeps is not None:
            layers = [
                {n: v for n, v in as_map(x).items() if n in fits.sweeps} for x in as_list(value)
            ]
            gone = [n for x in as_list(value) for n in as_map(x) if n not in fits.sweeps]
            if gone:
                dropped.append(f"sweep {', '.join(gone)}")
                yield key, [x for x in layers if x] or None
        elif allowed is not None and isinstance(value, dict):
            prompts = as_map(step.get("prompts")) if key == "auto_answers" else {}
            gone = [n for n in value if n not in allowed and n not in prompts]
            if gone:
                dropped.append(f"{said} {', '.join(gone)}")
                yield key, {n: v for n, v in value.items() if n not in gone} or None


class _Entry(BaseModel):
    """One ``steps:`` entry of a profile that runs the sequence, or runs one that calls
    it."""

    model_config = ConfigDict(frozen=True)

    profile: str
    key: str
    parts: list[str]
    owners: list[str]
    """For each part of the key, the sequence file that step is written in."""
    held: dict[str, Any]


class Profiles:
    """The entries of the project's profiles that reach steps of the sequence ``id``."""

    def __init__(self, workspace: Workspace, id: str) -> None:
        self.id = id
        sequences = folder_contents(workspace, "sequences")
        calls = {
            name: {
                str(as_map(s).get("name")): str(as_map(s).get("sequence"))
                for word in _LISTS
                for s in as_list(content.get(word))
                if "sequence" in as_map(s)
            }
            for name, content in sequences.items()
        }
        self.entries: list[_Entry] = []
        self.sizes: dict[str, int] = {}
        for profile, content in folder_contents(workspace, "profiles").items():
            steps = as_map(content.get("steps"))
            self.sizes[profile] = len(steps)
            for key, held in steps.items():
                parts = str(key).split("/")
                owners, at = [], str(content.get("sequence") or "")
                for part in parts:
                    owners.append(at)
                    at = calls.get(at, {}).get(part, "")
                if id in owners:
                    entry = _Entry(
                        profile=profile, key=str(key), parts=parts, owners=owners, held=as_map(held)
                    )
                    self.entries.append(entry)

    def _through(self, entry: _Entry, names: Collection[str]) -> bool:
        """Whether the entry's key goes through one of these steps of the sequence."""
        return any(
            owner == self.id and part in names
            for part, owner in zip(entry.parts, entry.owners, strict=True)
        )

    def _set(self, entry: _Entry, path: tuple[str, ...], value: Any) -> SetValue:
        return SetValue(
            kind="profile", id=entry.profile, path=("steps", entry.key, *path), value=value
        )

    def _remove(self, entry: _Entry, *path: str) -> RemoveValue:
        return RemoveValue(kind="profile", id=entry.profile, path=("steps", entry.key, *path))

    def renamed(self, old: str, new: str) -> list[Edit]:
        edits: list[Edit] = []
        keys: list[Edit] = []
        for entry in self.entries:
            if entry.owners[-1] == self.id:
                requires = as_list(entry.held.get("requires"))
                if old in requires:
                    edits.append(
                        self._set(entry, ("requires",), [new if n == old else n for n in requires])
                    )
                for name, value in as_map(entry.held.get("params")).items():
                    if is_output_ref(value) and value["output"] == old:
                        edits.append(self._set(entry, ("params", name, "output"), new))
            if self._through(entry, [old]):
                parts = [
                    new if owner == self.id and part == old else part
                    for part, owner in zip(entry.parts, entry.owners, strict=True)
                ]
                keys.append(
                    RenameKey(
                        kind="profile",
                        id=entry.profile,
                        path=("steps", entry.key),
                        name="/".join(parts),
                    )
                )
        return edits + keys  # the values first, while the keys are still the old ones

    def takes_answer(self, names: Collection[str]) -> tuple[str, str, str] | None:
        """The profile, the entry and the question of an entry that stays and takes the
        answer of one of these."""
        for entry in self.entries:
            if entry.owners[-1] == self.id and not self._through(entry, names):
                for used in answers_of(entry.held):
                    if used in names:
                        return entry.profile, entry.key, used
        return None

    def deleted(self, names: Collection[str]) -> list[Edit]:
        edits: list[Edit] = []
        gone: dict[str, list[_Entry]] = {}
        for entry in self.entries:
            if self._through(entry, names):
                gone.setdefault(entry.profile, []).append(entry)
                continue
            requires = as_list(entry.held.get("requires"))
            if entry.owners[-1] == self.id and set(requires).intersection(names):
                left = [n for n in requires if n not in names]
                edits.append(
                    self._set(entry, ("requires",), left)
                    if left
                    else self._remove(entry, "requires")
                )
        for profile, entries in gone.items():
            if len(entries) == self.sizes[profile]:
                edits.append(RemoveValue(kind="profile", id=profile, path=("steps",)))
            else:
                edits += [self._remove(e) for e in entries]
        return edits

    def swapped(self, name: str, fits: Fits) -> list[Edit]:
        """The edits to the entries of a step that runs something else now; those of the
        steps inside the call it was go."""
        edits: list[Edit] = []
        for entry in self.entries:
            below = zip(entry.parts[:-1], entry.owners[:-1], strict=True)
            if (name, self.id) in below:
                edits.append(self._remove(entry))
            elif entry.parts[-1] == name and entry.owners[-1] == self.id:
                for key, value in keys_in_step(entry.held, fits, []):
                    edits.append(
                        self._remove(entry, key)
                        if value is None
                        else self._set(entry, (key,), value)
                    )
        return edits
