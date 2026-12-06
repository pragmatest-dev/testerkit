"""The files a merged definition was built from (Y218 (48))."""

from __future__ import annotations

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
