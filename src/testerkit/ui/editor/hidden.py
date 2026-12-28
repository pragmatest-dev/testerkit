"""What an editor shows of a file, a change or a message, with the user and password of an
address as dots. Every editor shows every unsaved file, so every editor uses this.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from testerkit import store
from testerkit.config_errors import ConfigError
from testerkit.editing import Workspace
from testerkit.execution.redaction import HIDDEN, hide_userinfo, userinfo_in

ADDRESSES: tuple[tuple[str, str], ...] = (("server", "url"), ("files", "backend"))
"""The settings that are an address, which may hold a password."""
NOT_SHOWN = "# Not shown: the file holds a password.\n"
PROJECT_FILE = "testerkit.yaml"
# scheme://name:password@ with no space; host:8000/x@y is a port
_WITH_PASSWORD = re.compile(
    r"([A-Za-z][A-Za-z0-9+.-]*://)[^\s/@:]*:(?!\d+/)\S*?@(?=[^\s/@]+(?:[/?#]|\s|$))"
)
_QUOTED = re.compile("“([^”]*)”")
_COMMENT = re.compile(r"(?:(?<=\s)|^)#.*$", re.MULTILINE)


def _walk(value: Any, path: tuple[Any, ...] = ()) -> Iterable[str]:
    """The user and password parts in the keys and values of what a file holds."""
    if isinstance(value, dict):
        for key, held in value.items():
            yield from userinfo_in(str(key))
            yield from _walk(held, (*path, key))
    elif isinstance(value, list):
        for held in value:
            yield from _walk(held, path)
    elif isinstance(value, str):
        yield from userinfo_in(value, address=path in ADDRESSES)


def _held(text: str, path: Path) -> set[str] | None:
    """The parts in what *text* says when read; ``None`` when it cannot be read."""
    try:
        return set(_walk(store.parse_definition_text(text, path)))
    except ConfigError:
        return None


def _strings(value: Any) -> Iterable[str]:
    if isinstance(value, dict):
        for key, held in value.items():
            yield str(key)
            yield from _strings(held)
    elif isinstance(value, list):
        for held in value:
            yield from _strings(held)
    elif isinstance(value, str):
        yield value


class Hidden:
    """What to hide. testerkit.yaml, its problems and the project page's notes (``wide``) lose
    everything that may be a password. Other files keep their text: there only a password of an
    address in testerkit.yaml goes, and one written as scheme://name:password@.
    """

    def __init__(self, parts: set[str] | None = None, known: set[str] | None = None) -> None:
        self.parts = parts or set()
        """What testerkit.yaml and the unsaved files hold."""
        self.known = {who for who in known or () if ":" in who}
        """The passwords of the addresses in testerkit.yaml, each with its user."""

    def _whole(self, who: str) -> re.Pattern[str]:
        return re.compile(rf"(?<!\w){re.escape(who)}@")

    def _narrow(self, text: str) -> str:
        for who in sorted(self.known, key=len, reverse=True):
            text = self._whole(who).sub(f"{HIDDEN}@", text)
        return _WITH_PASSWORD.sub(rf"\g<1>{HIDDEN}@", text)

    def _narrow_holds(self, text: str, path: Path) -> bool:
        """Whether a known password is still in what another file says."""
        shown = self._narrow(text)
        try:
            read = store.parse_definition_text(shown, path) if shown.strip() else {}
        except ConfigError:
            return False
        return any(self._whole(who).search(s) for s in _strings(read) for who in self.known)

    def _known(self, text: str, parts: set[str]) -> str:
        for who in sorted(parts, key=len, reverse=True):
            text = text.replace(f"{who}@", f"{HIDDEN}@")
        return text

    def text(self, text: str, *, wide: bool = True) -> str:
        """A message."""
        if not wide:
            return self._narrow(text)
        text = self._known(text, self.parts)
        # a text quoted back may be an address typed without its scheme
        text = _QUOTED.sub(lambda m: f"“{hide_userinfo(m[1], address=True)}”", text)
        return hide_userinfo(text)

    def value(self, value: Any, *, address: bool = False) -> Any:
        """A value, or a map or list of them, as it is read from a file."""
        if isinstance(value, dict):
            return {self.value(k): self.value(v) for k, v in value.items()}
        if isinstance(value, list):
            return [self.value(v) for v in value]
        if not isinstance(value, str):
            return value
        return self._known(value, self.parts | set(userinfo_in(value, address=address)))

    def _lines(self, text: str, parts: set[str]) -> str:
        """The parts known from the values, and whatever a comment holds."""
        return _COMMENT.sub(lambda m: hide_userinfo(m[0]), self._known(text, parts))

    def file(self, text: str, path: Path) -> str | None:
        """A file's text; ``None`` when something in it cannot be replaced."""
        held = _held(text, path) if text.strip() else set()
        if held is None:
            return None
        shown = self._lines(text, self.parts | held)
        left = _held(shown, path) if shown.strip() else set()
        if left is None or left or any(f"{who}@" in shown for who in self.parts | held):
            return None
        return shown

    def diff(self, path: Path, before: str, after: str, diff: str) -> str:
        """The change from *before* to *after*, whose unified diff is *diff*."""
        if path.name != PROJECT_FILE:
            holds = self._narrow_holds(before, path) or self._narrow_holds(after, path)
            return NOT_SHOWN if holds else self._narrow(diff)
        if self.file(before, path) is None or self.file(after, path) is None:
            return NOT_SHOWN
        parts = self.parts | (_held(before, path) or set()) | (_held(after, path) or set())
        return self._lines(diff, parts)


def hidden_for(workspace: Workspace) -> Hidden:
    """What is to be hidden while these unsaved changes are shown."""
    project = workspace.root / PROJECT_FILE
    sides = workspace.sides()
    texts = [(path, text) for path, both in sides.items() for text in both if text.strip()]
    settings = [text for path, text in texts if path.name == PROJECT_FILE]
    if (data := store.read_definition_bytes(project)) is not None:
        try:
            settings.append(store.definition_text(data, project))
        except ConfigError:
            pass
    texts += [(project, text) for text in settings]
    parts = {who for path, text in dict.fromkeys(texts) for who in _held(text, path) or ()}
    known: set[str] = set()
    for text in settings:
        try:
            read = store.parse_definition_text(text, project)
        except ConfigError:
            continue
        for first, second in ADDRESSES:
            held = read.get(first) if isinstance(read, dict) else None
            value = held.get(second) if isinstance(held, dict) else None
            if isinstance(value, str):
                known.update(userinfo_in(value, address=True))
    return Hidden(parts, known)
