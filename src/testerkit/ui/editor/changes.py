"""The changes to one file, each as one undo step, and what to say about each. No UI code here."""

from __future__ import annotations

import copy
import re
from collections import Counter
from collections.abc import Callable
from typing import Any

from testerkit import store
from testerkit.config_errors import ConfigError
from testerkit.editing import Edit, RemoveValue, SetValue, Workspace
from testerkit.schema_export import FileType
from testerkit.ui.editor.values import Refused, as_map, count_text, some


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

    def commit(self, label: str, edits: list[Edit], *, copied_from: str = "") -> None:
        """Make one change; it is said only when it changed something. With ``copied_from``
        the change copies what that base states into this file, and how much is said."""
        before = self.ws.text(self.kind, self.id)
        if self.ws.change(label, edits):
            after = self.ws.text(self.kind, self.id)
            lost = Counter(store.definition_comments(before))
            lost -= Counter(store.definition_comments(after))
            self.said = label
            added = len(after.splitlines()) - len(before.splitlines())
            if copied_from and added > 0:
                lines = count_text(added, "line")
                self.said += f". {lines} copied into this file from {copied_from}"
            self.said += _lost(list(lost.elements()))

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


def _lost(comments: list[str]) -> str:
    """What the note adds when a change takes comments with it."""
    if not comments:
        return ""
    shown = ", ".join(f"“{c}”" for c in comments[:2])
    if len(comments) == 1:
        return f". The comment {shown} is lost with it"
    more = f" and {len(comments) - 2} more" if len(comments) > 2 else ""
    return f". The comments {shown}{more} are lost with it"
