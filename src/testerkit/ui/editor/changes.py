"""The changes to one file, each as one undo step, and what to say about each. No UI code here."""

from __future__ import annotations

import copy
import re
from collections import Counter
from collections.abc import Callable
from typing import Any

from testerkit import store
from testerkit.config_errors import ConfigError, EmptyRoute, ImpossibleValue
from testerkit.editing import Edit, KeyPath, RemoveValue, SetValue, Workspace
from testerkit.schema_export import FileType
from testerkit.ui.editor.values import Refused, as_list, as_map, count_text, some
from testerkit.validation import yaml_errors


class FileEditor:
    """One file of a workspace, to change."""

    by_term: tuple[str, ...] = ()
    """Maps that change one key at a time, so their comments stay."""
    by_row: tuple[str, ...] = ()
    """Lists whose rows change one at a time, so their comments stay."""
    words: dict[str, str] = {"hostname": "Computer name"}
    """What a setting is called, where its key with a capital is not it."""

    def __init__(self, workspace: Workspace, kind: FileType, id: str) -> None:
        self.ws = workspace
        self.kind: FileType = kind
        self.id = id
        self.said = ""  # what the last change did; empty when it did nothing

    @property
    def own(self) -> dict[str, Any]:
        """What the file itself states."""
        return self.ws.content(self.kind, self.id)

    def entries(self, mapping: str) -> dict[str, Any]:
        """The entries of one map, those the file takes over from another included."""
        return as_map(self.own.get(mapping))

    typing_channels = False
    """Set while the channels of a route are typed: only then is a route that closes none
    refused, since picking a switch or wiring through one names no channel yet."""

    def commit(self, label: str, edits: list[Edit], *, copied_from: str = "") -> None:
        """Make one change; it is said only when it changed something. With ``copied_from``
        the change copies what that base states into this file, and how much is said. A value
        that can never be right is refused."""
        trial = self.refuse_impossible(label, edits)
        before = self.ws.text(self.kind, self.id)
        if trial is not None and self.ws.take(label, trial):
            after = self.ws.text(self.kind, self.id)
            lost = Counter(store.definition_comments(before))
            lost -= Counter(store.definition_comments(after))
            self.said = label
            added = len(after.splitlines()) - len(before.splitlines())
            if copied_from and added > 0:
                lines = count_text(added, "line")
                self.said += f". {lines} copied into this file from {copied_from}"
            self.said += _lost(list(lost.elements()))

    def refuse_impossible(self, label: str, edits: list[Edit]) -> Workspace | None:
        """Refuse a change that gives the file a value that can never be right. One the file
        already holds refuses nothing, so it can be opened and repaired. Returns a copy of
        the workspace with the change made; None for no edits."""
        if not edits:
            return None
        trial = self.ws.copy()
        trial.change(label, edits)
        found = impossible(trial, self.kind, self.id)
        if not found:
            return trial
        # by what is wrong, not where: removing a row moves the ones below it
        had = Counter(e.problem for e in impossible(self.ws, self.kind, self.id))
        for error in found:
            if had[error.problem]:
                had[error.problem] -= 1
            elif self.typing_channels or not isinstance(error, EmptyRoute):
                raise Refused(in_view(error))
        return trial

    def attempt(self, label: str, edits: list[Edit]) -> None:
        """Make one change the file may refuse; a kind that checks first says why."""
        self.commit(label, edits)

    def setting(self, key: str, value: str) -> None:
        """Set one plain field of the file; empty removes it."""
        name = self.words.get(key) or key.capitalize()
        name = name[:1].upper() + name[1:]
        if value.strip():
            self.attempt(f"{name} changed", [self._set((key,), value.strip())])
        elif key in self.own:
            self.attempt(f"{name} changed", [self._remove((key,))])

    def build_on(self, base: str) -> None:
        if base:
            self.attempt(f"Builds on {base} now", [self._set(("base",), base)])
        elif "base" in self.own:
            self.attempt("Builds on nothing now", [self._remove(("base",))])

    def merge(self, path: tuple[str | int, ...], was: Any, now: Any) -> list[Edit]:
        """One edit for each thing that differs, at any depth, so comments beside the rest
        stay."""
        if was == now:
            return []
        if not (isinstance(was, dict) and isinstance(now, dict) and was and now):
            return [self._set(path, now)]
        edits: list[Edit] = []
        for key, value in now.items():
            if key not in was:
                edits.append(self._set((*path, key), value))
            else:
                edits += self.merge((*path, key), was[key], value)
        return edits + [self._remove((*path, key)) for key in was if key not in now]

    def restore(self, mapping: str, name: str) -> None:
        """Take back a ``name: null``: the base's entry is inherited again."""
        self.commit(f"{name} is back", [self._remove((mapping, name))])

    def _set(self, path: tuple[str | int, ...], value: Any) -> SetValue:
        return SetValue(kind=self.kind, id=self.id, path=path, value=value)

    def _remove(self, path: tuple[str | int, ...]) -> RemoveValue:
        return RemoveValue(kind=self.kind, id=self.id, path=path)

    def entry(self, mapping: str, name: str) -> dict[str, Any]:
        """A copy of the entry, to change: one taken over from another file is copied whole."""
        own = as_map(self.own.get(mapping)).get(name)
        return copy.deepcopy(own or self.entries(mapping).get(name, {}))

    def put(self, mapping: str, entries: dict[str, Any]) -> list[Edit]:
        """The edits that give these entries: of one the file states, only what differs, so
        the comments beside everything else stay."""
        own = self.own.get(mapping)
        if not isinstance(own, dict):
            return [self._set((mapping,), entries)]
        edits: list[Edit] = []
        for name, entry in entries.items():
            was = own.get(name)
            if isinstance(was, dict) and isinstance(entry, dict):
                edits += self._differences((mapping, name), was, entry)
            else:
                edits.append(self._set((mapping, name), entry))
        return edits

    def _differences(
        self, path: tuple[str | int, ...], was: dict[str, Any], now: dict[str, Any]
    ) -> list[Edit]:
        """One edit for each thing that differs."""
        edits: list[Edit] = [self._remove((*path, key)) for key in was if key not in now]
        for key, value in now.items():
            old = was.get(key)
            if key in was and old == value:
                continue
            if key in self.by_term and isinstance(old, dict) and isinstance(value, dict):
                # what is new first: a map that is never empty keeps its comments
                edits += [
                    self._set((*path, key, inner), found)
                    for inner, found in value.items()
                    if inner not in old or old[inner] != found
                ]
                edits += [self._remove((*path, key, inner)) for inner in old if inner not in value]
                continue
            if key not in self.by_row or not isinstance(old, list) or len(value) < len(old):
                edits.append(self._set((*path, key), value))
                continue
            for index, row in enumerate(value):
                before = old[index] if index < len(old) else None
                if before == row:
                    continue
                if isinstance(before, dict) and row:
                    edits += self._differences((*path, key, index), before, row)
                else:
                    edits.append(self._set((*path, key, index), row))
        return edits

    def change_entry(
        self, label: str, mapping: str, name: str, change: Callable[[dict[str, Any]], None]
    ) -> None:
        base = str(self.own.get("base") or "")
        if name in as_map(self.own.get(mapping)) or name not in self.entries(mapping):
            base = ""
        entry = self.entry(mapping, name)
        change(entry)
        self.commit(label, self.put(mapping, {name: entry}), copied_from=base)

    def field(self, mapping: str, name: str, key: str, value: Any) -> None:
        """Set one field of an entry; empty removes it."""

        def change(entry: dict[str, Any]) -> None:
            if value is None or value == "":
                entry.pop(key, None)
            else:
                entry[key] = value

        self.change_entry(f"{name}: {key.replace('_', ' ')} changed", mapping, name, change)

    def rename_file(self, text: str, named_by: list[str]) -> str:
        """Give the file another name; returns it. Other files are not changed, so one that
        ``named_by`` still names is refused."""
        new = re.sub(r"[^A-Za-z0-9_-]+", "_", text.strip()).strip("_-")
        if not new:
            raise Refused("A file needs a name.")
        if new == self.id:
            return self.id
        if named_by:
            them = "them" if len(named_by) > 1 else "that"
            raise Refused(
                f"{self.id} is named by {some(named_by)}. Renaming it here would break {them}."
            )
        try:
            self.ws.rename(self.kind, self.id, new)
        except ConfigError as exc:
            raise Refused(f"{new} is taken.") from exc
        self.said = f"Renamed to {new}"
        return new


def in_view(error: ConfigError) -> str:
    """What is wrong and what to write, without the file and field: the person is typing in it."""
    said = [error.problem, *([error.fix] if error.fix else [])]
    return " ".join(f"{s[:1].upper()}{s[1:]}." for s in said)


def impossible(workspace: Workspace, kind: FileType, id: str) -> list[ImpossibleValue]:
    """The values that can never be right in the file as it would be saved, as ``validate``
    words them, the file named from the project."""
    root = workspace.root
    with workspace.reading():
        try:
            path, _ = store.definition_path(kind, id, root)
        except ConfigError:
            return []
        errors = yaml_errors(path, file_type=kind, project_root=root)
        found = [x for e in errors if isinstance(e, ImpossibleValue) for x in e.every]
    if kind == "fixture":
        found += _channel_errors(checkable(workspace, id), id)
    return [
        e.relocated(file=e.file.relative_to(root)) if e.file and e.file.is_relative_to(root) else e
        for e in found
    ]


def repairable(workspace: Workspace, kind: FileType, id: str) -> bool:
    """Whether the file does not load only for values that can never be right, so that an
    editor can show it and have them put right."""
    root = workspace.root
    with workspace.reading():
        try:
            path, _ = store.definition_path(kind, id, root)
        except ConfigError:
            return False
        errors = yaml_errors(path, file_type=kind, project_root=root)
    return bool(errors) and all(isinstance(e, ImpossibleValue) and e.alone for e in errors)


def _channel_errors(workspace: Workspace, id: str) -> list[ImpossibleValue]:
    """The channels and terminals the fixture names that no instrument has."""
    root = workspace.root
    with workspace.reading():
        try:
            path, _ = store.definition_path("fixture", id, root)
            fixture = store.load_fixture(path)
            stations = [
                station
                for station, chain in store.selectable_stations(root)
                if store.fixture_fits_station(fixture, chain)
            ]
            return [
                error
                for station in stations or [None]
                for error in store.fixture_channel_errors(fixture, station, project_root=root)
            ]
        except ConfigError:
            return []  # a file that does not load is reported by its own load


def checkable(workspace: Workspace, id: str) -> Workspace:
    """A copy of fixture *id* with its routes that do not load put right (or left out, when
    one closes no channel), so the rest can be checked; the workspace itself when none."""
    try:
        content = workspace.content("fixture", id)
    except ConfigError:
        return workspace
    places: list[tuple[KeyPath, Any]] = [(("connections",), content.get("connections"))]
    for index, site in enumerate(as_list(content.get("sites"))):
        places.append((("sites", index, "connections"), as_map(site).get("connections")))
    edits: list[Edit] = []
    for path, wires in places:
        for name, wire in as_map(wires).items():
            route = as_map(as_map(wire).get("route"))
            at = (*path, name, "route")
            channels = route.get("channels")
            if channels == []:
                edits.append(RemoveValue(kind="fixture", id=id, path=at))
                continue
            once = list(dict.fromkeys(as_list(channels)))
            if len(once) < len(as_list(channels)):
                edits.append(SetValue(kind="fixture", id=id, path=(*at, "channels"), value=once))
            wait = route.get("settling_seconds")
            if isinstance(wait, int | float) and wait < 0:
                edits.append(
                    SetValue(kind="fixture", id=id, path=(*at, "settling_seconds"), value=0)
                )
    if not edits:
        return workspace
    trial = workspace.copy()
    trial.change("", edits)
    return trial


def _lost(comments: list[str]) -> str:
    """What the note adds when a change takes comments with it."""
    if not comments:
        return ""
    shown = ", ".join(f"“{c}”" for c in comments[:2])
    if len(comments) == 1:
        return f". The comment {shown} is lost with it"
    more = f" and {len(comments) - 2} more" if len(comments) > 2 else ""
    return f". The comments {shown}{more} are lost with it"
