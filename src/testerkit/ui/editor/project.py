"""Reading the project's other files, the unsaved changes included. No UI code here."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from testerkit import store
from testerkit.config_errors import ConfigError
from testerkit.editing import Workspace


def file_content(workspace: Workspace, path: Path) -> dict[str, Any] | None:
    """What one file states, with its unsaved changes; ``None`` for one that is gone or does
    not load (the problem list reports that one)."""
    for changed in workspace.changed():
        if changed.path == path:
            if changed.change == "deleted":
                return None
            return workspace.content(changed.kind, changed.id)
    try:
        data = store.read_definition_bytes(path)
        if data is None:
            return None
        return store.parse_definition_text(store.definition_text(data, path), path)
    except (ConfigError, OSError):
        return None


def folder_contents(
    workspace: Workspace, folder: str, *, but: str = ""
) -> dict[str, dict[str, Any]]:
    """By file name, what each definition file of one of the project's folders states."""
    directory = workspace.root / folder
    paths = set(store.definition_files(directory, project_root=workspace.root))
    paths |= {f.path for f in workspace.changed() if f.path.is_relative_to(directory)}
    found = {p.stem: file_content(workspace, p) for p in sorted(paths) if p.stem != but}
    return {name: content for name, content in found.items() if content is not None}
