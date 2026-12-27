"""The answers of profiles' checks, each kept until a file it read changes: the file stamps of
:meth:`testerkit.editing.Workspace.check`."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from testerkit.execution.profile_steps import test_files
from testerkit.store import definition_files

if TYPE_CHECKING:
    from testerkit.cli.validate_profiles import ProfileCheck
    from testerkit.models.project import ProfileConfig

    Record = Callable[[Path | None], None]

# The folders whose files every profile's answer can depend on.
_FOLDERS = ("assets", "fixtures", "instruments", "parts", "stations")


@dataclass
class _Answer:
    key: tuple[object, ...]
    read: dict[Path, object]
    check: ProfileCheck


class KeptProfiles:
    """*mark* says what a file holds now: what changes when the file does."""

    def __init__(self, mark: Callable[[Path], object]) -> None:
        self._mark = mark
        # Two by profile: one with the unsaved changes, one without.
        self._answers: dict[Path, list[_Answer]] = {}

    def run(self, seen: Record) -> ProfilesRun:
        """The answers for one validation, which tells *seen* what each depends on."""
        return ProfilesRun(self._mark, self._answers, seen)


class ProfilesRun:
    def __init__(
        self,
        mark: Callable[[Path], object],
        answers: dict[Path, list[_Answer]],
        seen: Record,
    ) -> None:
        self._mark, self._answers, self._seen = mark, answers, seen
        self._record: Record | None = None

    def note(self, file: Path | None) -> None:
        """A file that the check which is running reads, or ``None`` for one not located."""
        self._seen(file)
        if self._record is not None:
            self._record(file)

    def answer(
        self,
        root: Path,
        path: Path,
        profile: ProfileConfig,
        sequence_failed: bool | None,
        work: Callable[[Record], ProfileCheck],
    ) -> ProfileCheck:
        """The kept answer for the profile of *path*, else what *work* gives; it is told
        each file the check reads that is not known beforehand."""
        folders = [f for name in _FOLDERS for f in definition_files(root / name, project_root=root)]
        sequences = definition_files(root / "sequences", project_root=root)
        key = (
            sequence_failed,
            tuple(folders),
            tuple(sequences),
            tuple(test_files(root)) if not profile.sequence else (),
        )
        kept = self._answers.get(path, [])
        for answer in kept:
            if answer.key == key and all(self._mark(f) == m for f, m in answer.read.items()):
                for file in answer.read:
                    self._seen(file)
                return answer.check
        read: dict[Path, object] = {}
        complete = True

        def record(file: Path | None) -> None:
            nonlocal complete
            if file is None:
                complete = False
            else:
                read.setdefault(file, self._mark(file))

        # Marked before the check reads them, so that a change made meanwhile is seen.
        for file in [path, root / "testerkit.yaml", *folders]:
            record(file)
        self._record = record
        try:
            check = work(record)
        finally:
            self._record = None
        if complete:
            self._answers[path] = [_Answer(key, read, check), *kept[:1]]
        return check
