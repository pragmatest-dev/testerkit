"""What the sequence editor reads from the files an edit of its sequence does not change,
kept from one draw to the next. No UI code here."""

from __future__ import annotations

from pathlib import Path

from testerkit.editing import Workspace, file_stamp
from testerkit.execution.test_source import TestSource
from testerkit.ui.pages.sequences.editor_data import Project


class Kept:
    """One page's reading. Each answer is held by the file stamps ``Workspace.check`` uses, so
    an outside edit of a file shows at the next draw."""

    def __init__(self) -> None:
        self._sources: dict[Path, tuple[object, TestSource]] = {}
        self._project: tuple[object, Project] | None = None

    def source(self, path: Path) -> TestSource:
        """A test file as read; parsed again once it changed. Raises as parsing it does."""
        path = path.resolve()
        stamp = file_stamp(path)  # before reading: a change made meanwhile is seen next time
        kept = self._sources.get(path)
        if kept is None or kept[0] != stamp:
            kept = self._sources[path] = stamp, TestSource(path)
        return kept[1]

    def project(self, workspace: Workspace, sequence_id: str) -> Project:
        """The project's other files, read again once one changed, on disk or unsaved."""
        state = sequence_id, workspace.state_besides("sequence", sequence_id)
        if self._project is None or self._project[0] != state:
            self._project = state, Project(workspace, sequence_id, self.source)
        return self._project[1]
