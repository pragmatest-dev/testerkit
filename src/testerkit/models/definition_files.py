"""The files a merged definition was built from (Y218 (48))."""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel


class DefinitionFile(BaseModel):
    """One file of a definition's chain: its id and its path (relative to ``relative_to``,
    or absolute for a file outside it)."""

    id: str
    path: str


class DefinitionFiles(BaseModel):
    """The files a definition was merged from — itself first, then each base — and the
    folder their paths are relative to (Y218 (48))."""

    relative_to: str
    chain: list[DefinitionFile]


class SaveResult(BaseModel):
    """What saving a definition file did, or with ``preview`` would do.

    ``diff`` is the change as a unified diff, empty when the file would not change.
    ``version`` is the file's version after the call: a hash of its bytes, ``None`` when
    there is no file (a preview of a new one).
    """

    path: Path
    diff: str
    version: str | None
