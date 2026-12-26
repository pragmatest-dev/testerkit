"""Wheel build hook: put the docs into the package at ``testerkit/_docs/``.

It takes the folders that are there, so a topic of ``docs/sidebar.txt`` with no page yet does not
break the build (a ``force-include`` entry for a missing folder does). ``docs/_internal`` is
contributor material and stays out.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from hatchling.builders.hooks.plugin.interface import BuildHookInterface


def docs_folders(root: Path) -> dict[str, str]:
    """Each shipped docs folder under *root*, and where it goes in the wheel."""
    return {
        str(folder): f"testerkit/_docs/{folder.name}"
        for folder in sorted((root / "docs").iterdir())
        if folder.is_dir() and folder.name != "_internal"
    }


class CustomBuildHook(BuildHookInterface):
    def initialize(self, version: str, build_data: dict[str, Any]) -> None:
        # An editable install reads the repo's docs/ and gets no copy.
        if version != "editable":
            build_data["force_include"].update(docs_folders(Path(self.root)))
