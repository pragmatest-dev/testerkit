"""Unsaved changes to a project's definition files.

A :class:`Workspace` holds the text of each file it has open. Nothing is written until
:meth:`Workspace.save`; until then the loaders and ``validate`` can be run over the unsaved
text. All YAML is read and written by :mod:`testerkit.store`.

The working copy of a file is what the file itself states: a value it inherits through
``base:`` is not in it.
"""

from __future__ import annotations

import copy
import os
from collections import Counter
from collections.abc import Iterator, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass, field, replace
from functools import partial
from itertools import groupby
from pathlib import Path
from typing import Any, Literal, cast

from pydantic import BaseModel, Field

from testerkit import store
from testerkit.cli.validate import ValidationReport, validate_project
from testerkit.cli.validate_kept import KeptProfiles
from testerkit.config_errors import ConfigError
from testerkit.execution.sequence import StepVectors, StepWarning
from testerkit.execution.test_source import find_class, source_loader
from testerkit.models.config_problem import ConfigProblem
from testerkit.models.definition_files import SaveResult
from testerkit.schema_export import FileType
from testerkit.utils import pending

__all__ = [
    "CheckResult",
    "Edit",
    "EditorProblem",
    "FileSave",
    "OpenFile",
    "PartialSaveError",
    "RemoveValue",
    "RenameKey",
    "SaveBlockedError",
    "SetValue",
    "Workspace",
    "file_stamp",
]

KeyPath = tuple[str | int, ...]
FileChange = Literal["unchanged", "new", "changed", "deleted"]


class SetValue(BaseModel):
    """Give the file of (``kind``, ``id``) the value ``value`` at ``path``.

    ``path`` is mapping keys and list indexes. Everything above the last step must be in the
    file already; an index equal to the list's length appends. ``None`` writes ``null``, which
    in a ``base:`` file removes an inherited entry.
    """

    kind: FileType
    id: str
    path: KeyPath = Field(min_length=1)
    value: Any


class RemoveValue(BaseModel):
    """Delete what the file of (``kind``, ``id``) states at ``path``."""

    kind: FileType
    id: str
    path: KeyPath = Field(min_length=1)


class RenameKey(BaseModel):
    """Give the mapping entry at ``path`` the key ``name``. Only the key changes in the text:
    the entry keeps its place and its comments."""

    kind: FileType
    id: str
    path: KeyPath = Field(min_length=1)
    name: str = Field(min_length=1)


Edit = SetValue | RemoveValue | RenameKey


class FileSave(SaveResult):
    """What a save does to one file; ``renamed_from`` is the file it was, when it was renamed."""

    renamed_from: Path | None = None


class OpenFile(BaseModel):
    """A file of the workspace and what saving would do to it."""

    kind: FileType
    id: str
    path: Path
    change: FileChange


class EditorProblem(ConfigProblem):
    """One problem ``validate`` finds; ``file`` is relative to the project when inside it."""

    existed_before: bool
    """Its file had a problem without the unsaved changes too, or ``validate`` could not see
    the file then."""


class CheckResult(BaseModel):
    """What one check of the unsaved changes says. ``warnings`` and ``vectors`` are by file,
    for the sequences that have any; a file with a problem has neither."""

    problems: list[EditorProblem]
    warnings: dict[str, list[StepWarning]]
    vectors: dict[str, list[StepVectors]]


class SaveBlockedError(ConfigError):
    """The unsaved changes add problems; nothing was written. ``problems`` is all of them."""

    def __init__(self, problems: list[EditorProblem]) -> None:
        self.problems = problems
        new = [p for p in problems if not p.existed_before]
        files = ", ".join(sorted({p.file for p in new}))
        super().__init__(
            problem=f"nothing was written: the changes add problems in {files}",
            fix=new[0].fix or new[0].problem,
        )


class PartialSaveError(ConfigError):
    """A write failed part way: ``written`` files are saved, ``not_written`` are not."""

    def __init__(self, cause: Exception, written: list[Path], not_written: list[Path]) -> None:
        self.written = written
        self.not_written = not_written
        super().__init__(
            problem=(
                f"the save stopped: {cause}. Written: {_names(written)}. "
                f"Not written: {_names(not_written)}"
            ),
            fix="correct the cause and save again; the files not written keep their changes",
        )


def _names(paths: Sequence[Path]) -> str:
    return ", ".join(str(path) for path in paths) or "none"


@dataclass
class _Doc:
    path: Path
    disk: bytes | None
    """The bytes read, or last written; ``None`` for no file."""
    text: str | None
    """The unsaved text; ``None`` for no file."""

    @property
    def original(self) -> str | None:
        return None if self.disk is None else store.definition_text(self.disk, self.path)

    @property
    def change(self) -> FileChange:
        if self.text == self.original:
            return "unchanged"
        if self.disk is None:
            return "new"
        return "deleted" if self.text is None else "changed"


_Key = tuple[FileType, str]

_ValueEdit = SetValue | RemoveValue
_Stamp = tuple[int, int, int, int]
# The files whose content a check can depend on, and the folders that are never looked in.
_CHECKED_SUFFIXES = (".py", ".yaml", ".yml", ".so", ".pyd")
_UNWATCHED = frozenset({".git", "__pycache__", "node_modules"})


def file_stamp(path: str | Path) -> _Stamp | None:
    """What changes when the file at *path* does; ``None`` for no file."""
    try:
        found = os.stat(path)
    except OSError:
        return None
    return found.st_mtime_ns, found.st_ctime_ns, found.st_size, found.st_ino


def _mark(path: Path) -> object:
    """What the file at *path* holds: its unsaved text, else its stamp."""
    return pending.pending_text(path) if pending.is_pending(path) else file_stamp(path)


def _project_stamps(root: Path) -> dict[str, _Stamp | None]:
    """A stamp of every config and code file of the project, and the name of every folder.
    Virtual environments, the data folder and projects inside this one are left out."""
    try:
        data_dir = str(store.load_project_data_dir(root) or "")
    except ValueError:  # testerkit.yaml does not load
        data_dir = ""
    found: dict[str, _Stamp | None] = {}
    seen: set[tuple[int, int]] = set()  # a link can lead back to a folder above it
    folders = [str(root)]
    while folders:
        folder = folders.pop()
        try:
            here = os.stat(folder)
            with os.scandir(folder) as scan:
                entries = list(scan)
        except OSError:
            continue
        if (here.st_dev, here.st_ino) in seen:
            continue
        seen.add((here.st_dev, here.st_ino))
        names = {entry.name for entry in entries}
        if folder != str(root) and names & {"pyvenv.cfg", "testerkit.yaml"}:
            continue
        for entry in entries:
            if entry.is_dir():
                if entry.name not in _UNWATCHED and entry.path != data_dir:
                    found[entry.path] = None
                    folders.append(entry.path)
            elif entry.name.endswith(_CHECKED_SUFFIXES):
                found[entry.path] = file_stamp(entry.path)
    return found


@dataclass
class _Seen:
    """The files a check's answer depends on, as they were before it read them."""

    stamps: dict[Path, _Stamp | None] = field(default_factory=dict)
    complete: bool = True
    """``False``: a change could go unnoticed, so the answer is not kept."""

    def __call__(self, path: Path | None) -> None:
        if path is None:
            self.complete = False
        else:
            self.stamps.setdefault(path, file_stamp(path))


@dataclass
class _Unchanged:
    """What ``validate`` says about the files without the unsaved changes."""

    project: dict[str, _Stamp | None]
    stale: dict[Path, str | None]
    """The open texts that are not what the disk holds."""
    read: dict[Path, _Stamp | None]
    files: set[str]
    """The files with a problem."""
    unseen: bool

    def holds(self, project: dict[str, _Stamp | None], stale: dict[Path, str | None]) -> bool:
        return (
            self.project == project
            and self.stale == stale
            and all(file_stamp(path) == stamp for path, stamp in self.read.items())
        )


@dataclass
class _Step:
    label: str
    before: dict[_Key, str | None]
    after: dict[_Key, str | None]
    saved: bool = False
    """Whether a save wrote what it did: it is then no unsaved change until it is undone."""


class Workspace:
    """Several open files of one project, their unsaved changes and the undo history.

    A file is opened by the first call that names it.
    """

    def __init__(self, project_root: Path) -> None:
        self.root = Path(project_root).resolve()
        self._docs: dict[_Key, _Doc] = {}
        self._undo: list[_Step] = []
        self._redo: list[_Step] = []
        self._links: dict[_Key, set[_Key]] = {}
        """Which names one file has been renamed between, both ways."""
        self._before: _Unchanged | None = None
        """The kept answer for the unchanged files."""
        self._profiles = KeptProfiles(_mark)

    # -- files ------------------------------------------------------------

    def open(self, kind: FileType, id: str) -> OpenFile:
        """Read the file; one already open keeps its unsaved changes.

        Raises:
            ConfigError: there is no such file, or it is not a YAML mapping.
        """
        key = (kind, id)
        if key not in self._docs:
            path, _ = store.definition_path(kind, id, self.root)
            data = store.read_definition_bytes(path)
            if data is None:
                raise ConfigError(file=path, problem=f"there is no {kind} {id!r}")
            text = store.definition_text(data, path)
            store.parse_definition_text(text, path)
            self._docs[key] = _Doc(path, data, text)
        return self._state(key)

    def new(self, kind: FileType, id: str, content: dict[str, Any]) -> OpenFile:
        """A file that is not there yet, holding *content*; one undo step.

        Raises:
            ConfigError: *id* is taken, or cannot name a file.
        """
        key = (kind, id)
        doc = self._docs.get(key)
        if doc is None:
            path, there = store.definition_path(kind, id, self.root)
            if there:
                raise ConfigError(file=path, problem=f"{kind} {id!r} already exists")
            doc = _Doc(path, None, None)
        elif doc.text is not None:
            raise ConfigError(file=doc.path, problem=f"{kind} {id!r} already exists")
        text = store.new_definition_text(content)
        store.parse_definition_text(text, doc.path)
        self._docs[key] = doc
        self._commit(f"New {kind} {id}", {key: text})
        return self._state(key)

    def replace_text(self, kind: FileType, id: str, text: str, label: str) -> bool:
        """Give the file of (``kind``, ``id``) the whole of *text*; one undo step. ``False``
        when it already holds that.

        Raises:
            ConfigError: there is no such file, or *text* is not a YAML mapping.
        """
        doc, _ = self._present(kind, id)
        store.parse_definition_text(text, doc.path)
        return self._commit(label, {(kind, id): text})

    def duplicate(self, kind: FileType, id: str, new_id: str) -> None:
        """A new file with the text of another, its comments with it; one undo step.

        Raises:
            ConfigError: *new_id* is taken, or cannot name a file.
        """
        _, text = self._present(kind, id)
        key = (kind, new_id)
        doc = self._docs.get(key)
        if doc is None:
            path, there = store.definition_path(kind, new_id, self.root)
            if there:
                raise ConfigError(file=path, problem=f"{kind} {new_id!r} already exists")
            doc = _Doc(path, None, None)
        elif doc.text is not None:
            raise ConfigError(file=doc.path, problem=f"{kind} {new_id!r} already exists")
        self._docs[key] = doc
        self._commit(f"Copy {kind} {id} to {new_id}", {key: text})

    def delete(self, kind: FileType, id: str) -> None:
        """Mark the file to be deleted by the next save; one undo step."""
        self._present(kind, id)
        self._commit(f"Delete {kind} {id}", {(kind, id): None})

    def rename(self, kind: FileType, id: str, new_id: str) -> None:
        """Give the file another id, its text kept as it is; one undo step.

        Files that name it are not changed: :meth:`problems` reports what that breaks.

        Raises:
            ConfigError: *new_id* is taken, or cannot name a file.
        """
        doc, text = self._present(kind, id)
        key: _Key = (kind, id)
        new: _Key = (kind, new_id)
        there = self._docs.get(new)
        if there is None:
            path, exists = store.definition_path(kind, new_id, self.root)
            if not exists:
                there = _Doc(doc.path.with_name(f"{new_id}{doc.path.suffix}"), None, None)
        # A file marked as deleted can take a name back only for the file it was.
        elif there.text is not None or (there.disk is not None and new not in self._linked(key)):
            there = None
        if there is None:
            raise ConfigError(file=doc.path, problem=f"the name {new_id!r} is taken")
        self._docs[new] = there
        self._links.setdefault(key, set()).add(new)
        self._links.setdefault(new, set()).add(key)
        self._commit(f"Rename {kind} {id} to {new_id}", {key: None, new: text})

    def current_id(self, kind: FileType, id: str) -> str | None:
        """The id that the file known as *id* has now, after renames; ``None`` when it is gone."""
        asked: _Key = (kind, id)
        for key in [asked, *self._linked(asked)]:
            doc = self._docs.get(key)
            if doc is None:
                if store.definition_path(key[0], key[1], self.root)[1]:
                    return key[1]
            elif doc.text is not None:
                return key[1]
        return None

    def content(self, kind: FileType, id: str) -> dict[str, Any]:
        """A copy of what the file itself states, with the unsaved changes."""
        doc, text = self._present(kind, id)
        return store.parse_definition_text(text, doc.path)

    def text(self, kind: FileType, id: str) -> str:
        """The file's text as a save would write it."""
        _, text = self._present(kind, id)
        return text

    def reading(self) -> AbstractContextManager[None]:
        """Run the store's loaders over the project as a save would leave it."""
        return store.pending_texts(self._pending())

    def effective(self, kind: FileType, id: str) -> dict[str, Any]:
        """:meth:`content` with the ``base:`` chain merged, unsaved changes to a base included."""
        doc, _ = self._present(kind, id)
        with store.pending_texts(self._pending()):
            return store.merged_content(kind, doc.path)

    # -- changes ----------------------------------------------------------

    def change(self, label: str, edits: Sequence[Edit]) -> bool:
        """Make *edits*, to one file or several, in order, as one undo step.

        Returns whether they changed any text; when they did not, there is no new step.

        Whether the result is a valid definition is for :meth:`problems`, not for this call.

        Raises:
            ConfigError: an edit names nothing, or a file's text cannot hold the change.
                Nothing is changed.
        """
        texts: dict[_Key, str | None] = {}
        for key, run in groupby(edits, lambda edit: (edit.kind, edit.id)):
            doc, current = self._present(*key)
            text = texts.get(key) or current
            for renaming, found in groupby(run, lambda edit: isinstance(edit, RenameKey)):
                if renaming:
                    for edit in cast(Iterator[RenameKey], found):
                        text = store.renamed_key_text(text, edit.path, edit.name, doc.path)
                else:
                    text = _changed(text, list(cast(Iterator[_ValueEdit], found)), doc.path)
            texts[key] = text
        return self._commit(label, texts)

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    def undo(self) -> str | None:
        """Take back the last step; its label, ``None`` when there is none."""
        if not self._undo:
            return None
        step = self._undo.pop()
        self._set(step.before)
        self._redo.append(step)
        return step.label

    def redo(self) -> str | None:
        """Make the last step undone again; its label, ``None`` when there is none."""
        if not self._redo:
            return None
        step = self._redo.pop()
        self._set(step.after)
        self._undo.append(step)
        return step.label

    def step_files(self, *, redo: bool = False) -> list[tuple[FileType, str]]:
        """The files that the next :meth:`undo` (or :meth:`redo`) would change."""
        steps = self._redo if redo else self._undo
        return list(steps[-1].before) if steps else []

    def take(self, label: str, trial: Workspace) -> bool:
        """Make the changes of *trial*, a :meth:`copy` of this one, here as one undo step,
        without writing them a second time. Returns whether any text changed."""
        for key, doc in trial._docs.items():
            self._docs.setdefault(key, replace(doc, text=doc.original))
        return self._commit(label, {key: doc.text for key, doc in trial._docs.items()})

    def state_besides(self, kind: FileType, id: str) -> object:
        """What the loaders read, the file of (*kind*, *id*) left out: equal to an earlier
        answer while no other file of the project changed, on disk or unsaved."""
        unsaved = {
            doc.path: doc.text
            for key, doc in self._docs.items()
            if key != (kind, id) and doc.change != "unchanged"
        }
        return _project_stamps(self.root), unsaved

    def copy(self) -> Workspace:
        """The same unsaved changes and history, to change apart from these."""
        other = Workspace(self.root)
        other._docs = {key: replace(doc) for key, doc in list(self._docs.items())}
        other._undo, other._redo = list(self._undo), list(self._redo)
        other._links = {key: set(found) for key, found in list(self._links.items())}
        return other

    def changed(self) -> list[OpenFile]:
        """The files a save would write or delete."""
        return [self._state(key) for key, doc in self._docs.items() if doc.change != "unchanged"]

    def is_new(self, kind: FileType, id: str) -> bool:
        """Whether the file was made here and never saved; a renamed saved file is not."""
        doc = self._docs.get((kind, id))
        if doc is None or doc.disk is not None or doc.text is None:
            return False
        return (kind, id) not in self._renames()

    def discard(self) -> None:
        """Drop every unsaved change and the history; files are read again when next named."""
        self._docs.clear()
        self._links.clear()
        self._undo.clear()
        self._redo.clear()
        self._before = None

    def reread(self) -> list[Path]:
        """Forget each file that has no unsaved change and no longer holds what was read, so it
        is read again; its undo steps go with it. Returns those files."""
        moved = {
            key: doc.path
            for key, doc in self._docs.items()
            if doc.change == "unchanged" and store.read_definition_bytes(doc.path) != doc.disk
        }
        self._forget(set(moved))
        return list(moved.values())

    def drop(self, path: Path) -> None:
        """Drop the unsaved changes and undo steps of the file, under each name it had, and
        read it again. A change that went into several files is dropped from all of them, so
        :meth:`dropped_with` says which lose theirs with it. Other files keep theirs."""
        self._forget(self._together(path))

    def dropped_with(self, path: Path) -> list[Path]:
        """The other files whose unsaved changes :meth:`drop` of *path* drops too."""
        keys = self._together(path)
        found = [
            doc.path
            for key, doc in self._docs.items()
            if key in keys and doc.path != path and doc.change != "unchanged"
        ]
        return list(dict.fromkeys(found))

    def _together(self, path: Path) -> set[_Key]:
        """The names of the file, and of every file an unsaved change shares with one of them."""
        # what is not on disk: a step made and not saved, or one saved and undone
        unsaved = [set(step.before) for step in self._undo if not step.saved]
        unsaved += [set(step.before) for step in self._redo if step.saved]
        keys = {key for key, doc in self._docs.items() if doc.path == path}
        while True:
            more = {other for key in keys for other in self._linked(key)}
            more.update(*(files for files in unsaved if keys & files))
            if more <= keys:
                return keys
            keys |= more

    def _forget(self, keys: set[_Key]) -> None:
        for key in keys:
            self._docs.pop(key, None)
            self._links.pop(key, None)
        # a step kept would put an old text back over what the file holds now
        self._undo = [step for step in self._undo if not keys & step.before.keys()]
        self._redo = [step for step in self._redo if not keys & step.before.keys()]
        self._before = None

    # -- checking and saving ----------------------------------------------

    def problems(self) -> list[EditorProblem]:
        """The problems of :meth:`check`."""
        return self.check().problems

    def check(self) -> CheckResult:
        """What ``testerkit validate`` would report once saved, from one run of it over the
        unsaved text. A second run, over the files as they are, says what was there before;
        its answer is kept until a file it depends on changes.

        Problems are judged by file: one ``existed_before`` when its file had any problem
        without the changes. ``validate`` checks nothing else while ``testerkit.yaml`` does not
        load, so after that every problem of an unchanged file counts as there before too.

        Safe to call from a worker thread. The project's test files are read, never run.
        """
        docs = [doc for doc in list(self._docs.values()) if doc.change != "unchanged"]
        if docs:
            report = self._validate({doc.path: doc.text for doc in docs}, _Seen())
            before = self._unchanged(docs)
            had = before.files | {
                str(new.path)
                for new, old in self._renames().values()
                if str(old.path) in before.files
            }
            unseen = before.unseen
        else:  # this run is the answer for the unchanged files too
            project, seen = _project_stamps(self.root), _Seen()
            report = self._validate({}, seen)
            self._keep(project, {}, seen, report)
            had, unseen = set(), False
        changed = {doc.path for doc in docs}
        return CheckResult(
            problems=[
                _editor_problem(
                    problem,
                    self.root,
                    not docs
                    or problem.file in had
                    or (unseen and Path(problem.file) not in changed),
                )
                for problem in _found(report)
            ],
            warnings={
                result.file: result.step_warnings for result in report.files if result.step_warnings
            },
            vectors={result.file: result.vectors for result in report.files if result.vectors},
        )

    def preview(self) -> list[SaveResult]:
        """One unified diff per changed file; ``version`` is the version the change was made to.

        A renamed file is one :class:`FileSave`, under its new name.
        """
        renames = self._renames()
        gone = {old.path for _, old in renames.values()}
        results: list[SaveResult] = []
        for key, doc in self._docs.items():
            if doc.change == "unchanged" or (doc.path in gone and doc.text is None):
                continue
            source = renames[key][1] if key in renames else doc
            diff = store.definition_diff(doc.path, source.original or "", doc.text or "")
            version = None if source.disk is None else store.version_of(source.disk)
            if source is doc:
                results.append(FileSave(path=doc.path, diff=diff, version=version))
                continue
            said = f"rename from {source.path}\nrename to {doc.path}\n"
            results.append(
                FileSave(path=doc.path, diff=said + diff, version=version, renamed_from=source.path)
            )
        return results

    def sides(self) -> dict[Path, tuple[str, str]]:
        """The text each file of :meth:`preview` had and would have, by its path."""
        renames = self._renames()
        return {
            doc.path: (
                (renames[key][1] if key in renames else doc).original or "",
                doc.text or "",
            )
            for key, doc in list(self._docs.items())
            if doc.change != "unchanged"
        }

    def save(self) -> list[SaveResult]:
        """Write the changed files and delete the deleted ones.

        What is checked and written is what there is when the call starts: a change made while
        it runs stays unsaved. Everything is checked before the first write: :meth:`problems`
        finds none that is new, each file to be written loads, also one that did not load
        before, and each version still holds.
        Returns what :meth:`preview` showed, with each file's new version.

        Raises:
            SaveBlockedError: the changes add problems.
            ConfigError: a file to be written does not load.
            StaleVersionError: a file changed, appeared or went since it was read.
            UnwritableChangeError: a file or its folder is read-only.
            PartialSaveError: a write failed after the checks.
        """
        taken = self.copy()
        read = {key: doc.disk for key, doc in taken._docs.items()}
        steps, undone = list(self._undo), list(self._redo)
        try:
            saved = taken._save()
            for step in steps:
                step.saved = True
            for step in undone:
                step.saved = False
            return saved
        finally:  # what was written is what the files hold now, also after a failure
            for key, doc in taken._docs.items():
                if doc.disk is not read[key] and key in self._docs:
                    self._docs[key].disk = doc.disk
            self._before = None

    def _save(self) -> list[SaveResult]:
        """:meth:`save`, of a copy that nothing else changes."""
        keys = [key for key, doc in self._docs.items() if doc.change != "unchanged"]
        renames = self._renames()
        # A renamed file first, while the file it was is as read, and deletions last: a
        # failure then leaves a file too many, not one too few.
        keys.sort(key=lambda key: (self._docs[key].text is None, key not in renames))
        if not keys:
            return []
        problems = self.problems()
        if not all(problem.existed_before for problem in problems):
            raise SaveBlockedError(problems)
        self._check_loads(keys)
        for key in keys:
            self._check_unmoved(key)
        results = {result.path: result for result in self.preview()}
        # A renamed file keeps the bytes, line ends and permissions of the file it was.
        sources = {key: old for key, (_, old) in renames.items()}
        saved: list[SaveResult] = []
        for index, key in enumerate(keys):
            doc = self._docs[key]
            try:
                self._write(doc, sources.get(key))
            except (OSError, ConfigError) as exc:
                paths = [self._docs[other].path for other in keys]
                raise PartialSaveError(exc, paths[:index], paths[index:]) from exc
            version = None if doc.disk is None else store.version_of(doc.disk)
            if doc.path in results:  # not the old name of a renamed file
                saved.append(results[doc.path].model_copy(update={"version": version}))
        return saved

    # -- internal ---------------------------------------------------------

    def _linked(self, key: _Key) -> list[_Key]:
        """The other names *key*'s file has been renamed between."""
        found = [key]
        for one in found:  # grows while it is walked
            found += [other for other in self._links.get(one, ()) if other not in found]
        return found[1:]

    def _renames(self) -> dict[_Key, tuple[_Doc, _Doc]]:
        """By new name, each renamed file a save has to make: what it becomes and what it was.

        The file it was is deleted, or holds a new file made under the old name since.
        """
        found: dict[_Key, tuple[_Doc, _Doc]] = {}
        taken: set[_Key] = set()
        for key, doc in self._docs.items():
            if doc.disk is not None or doc.text is None:
                continue
            for other in self._linked(key):
                old = self._docs[other]
                if old.disk is not None and other not in taken:
                    found[key] = (doc, old)
                    taken.add(other)
                    break
        return found

    def _state(self, key: _Key) -> OpenFile:
        doc = self._docs[key]
        return OpenFile(kind=key[0], id=key[1], path=doc.path, change=doc.change)

    def _present(self, kind: FileType, id: str) -> tuple[_Doc, str]:
        """The open file and its text; a file marked as deleted is an error."""
        self.open(kind, id)
        doc = self._docs[(kind, id)]
        if doc.text is None:
            raise ConfigError(file=doc.path, problem=f"there is no {kind} {id!r}")
        return doc, doc.text

    def _pending(self) -> dict[Path, str | None]:
        return {doc.path: doc.text for doc in self._docs.values() if doc.change != "unchanged"}

    def _set(self, texts: dict[_Key, str | None]) -> None:
        for key, text in texts.items():
            self._docs[key].text = text

    def _commit(self, label: str, texts: dict[_Key, str | None]) -> bool:
        texts = {key: text for key, text in texts.items() if text != self._docs[key].text}
        if not texts:
            return False
        self._undo.append(_Step(label, {key: self._docs[key].text for key in texts}, texts))
        self._redo.clear()
        self._set(texts)
        return True

    def _check_loads(self, keys: list[_Key]) -> None:
        with store.pending_texts(self._pending()):
            for key in keys:
                doc = self._docs[key]
                if doc.text is not None:
                    store.check_definition_loads(key[0], doc.path)

    def _unchanged(self, docs: list[_Doc]) -> _Unchanged:
        """The kept answer for the files without the changes, else a new one."""
        stale = {
            doc.path: doc.original
            for doc in docs
            if store.read_definition_bytes(doc.path) != doc.disk
        }
        # Stamped before the run: an edit made while it runs is seen by the next check.
        project = _project_stamps(self.root)
        kept = self._before
        if kept is not None and kept.holds(project, stale):
            return kept
        seen = _Seen()
        return self._keep(project, stale, seen, self._validate(stale, seen))

    def _keep(
        self,
        project: dict[str, _Stamp | None],
        stale: dict[Path, str | None],
        seen: _Seen,
        report: ValidationReport,
    ) -> _Unchanged:
        files = {problem.file for problem in _found(report)}
        answer = _Unchanged(project, stale, seen.stamps, files, report.not_checked is not None)
        self._before = answer if seen.complete else None
        return answer

    def _validate(self, texts: dict[Path, str | None], seen: _Seen) -> ValidationReport:
        # Set here, not by the caller: a context variable does not follow into a thread.
        with store.pending_texts(texts):
            profiles = self._profiles.run(seen)
            return validate_project(
                self.root,
                load_test=source_loader(self.root, profiles.note),
                find_driver=partial(find_class, root=self.root, on_file=seen),
                kept=profiles,
            )

    def _check_unmoved(self, key: _Key) -> None:
        kind, id = key
        doc = self._docs[key]
        if doc.disk is None:
            path, there = store.definition_path(kind, id, self.root)
            if there:
                raise store.StaleVersionError(
                    file=path,
                    problem=f"{kind} {id!r} was created meanwhile; nothing was written",
                    fix="discard the change and open the file",
                )
        else:
            store.check_version(doc.path, store.version_of(doc.disk))
        store.check_writable(doc.path)

    def _write(self, doc: _Doc, source: _Doc | None = None) -> None:
        if doc.text is None and doc.disk is None:
            return  # a link that was moved to its new name
        if doc.text is None:
            assert doc.disk is not None  # a deletion is of a file that was read
            store.delete_definition_file(doc.path, version=store.version_of(doc.disk))
            doc.disk = None
        elif source is not None and source.disk is not None:
            moved = source.text is None
            doc.disk = store.write_renamed_definition(
                doc.path, doc.text, source.path, source.disk, moved=moved
            )
            if moved and not os.path.lexists(source.path):
                source.disk = None
        else:
            doc.disk = store.write_definition_text(doc.path, doc.text, original=doc.disk)


def _changed(text: str, edits: list[_ValueEdit], file: Path) -> str:
    """*text* with *edits* made. They are written in one patch where that reads as one
    after another would; else, and where it is refused or takes a comment with it, one
    patch is written for each."""
    if len(edits) > 1 and _reads_alike(text, edits, file):
        try:
            once = _patched(text, edits, file)
        except store.UnwritableChangeError:
            pass
        else:
            kept = Counter(store.definition_comments(once))
            if not Counter(store.definition_comments(text)) - kept:
                return once
    for edit in edits:
        text = _patched(text, [edit], file)
    return text


def _reads_alike(text: str, edits: list[_ValueEdit], file: Path) -> bool:
    """Whether one patch writes *edits* as one patch each would. So it is for values written
    over plain ones and for new entries, each at a place of its own. A removal, a map or list
    that is written over, and two edits of one place can come out another way."""
    data = store.parse_definition_text(text, file)
    taken: list[KeyPath] = []
    for edit in edits:
        if isinstance(edit, RemoveValue):
            return False
        for place in taken:
            depth = min(len(place), len(edit.path))
            if edit.path[:depth] == place[:depth]:
                return False
        taken.append(edit.path)
        holder: Any = data
        for step in edit.path:
            try:
                holder = holder[step]
            except (KeyError, IndexError, TypeError):
                break  # a new entry
        else:
            if isinstance(holder, dict | list) or isinstance(edit.value, dict | list):
                return False
    return True


def _patched(text: str, edits: list[_ValueEdit], file: Path) -> str:
    data = store.parse_definition_text(text, file)
    for edit in edits:
        _apply(data, copy.deepcopy(edit), file)  # a later edit can change what one set
    return store.patched_definition_text(text, data, file)


def _apply(data: dict[str, Any], edit: _ValueEdit, file: Path) -> None:
    """Make *edit* in *data*, a file's content."""

    def refuse(problem: str, fix: str) -> ConfigError:
        field = ".".join(str(step) for step in edit.path)
        return store.UnwritableChangeError(file=file, field=field, problem=problem, fix=fix)

    holder: Any = data
    for step in edit.path[:-1]:
        try:
            holder = holder[step]
        except (KeyError, IndexError, TypeError) as exc:
            raise refuse(
                f"the file holds nothing at {step!r}", "set the whole value one level up"
            ) from exc
    last = edit.path[-1]
    if isinstance(holder, list) and isinstance(last, int):
        end = len(holder) if isinstance(edit, RemoveValue) else len(holder) + 1
        if not 0 <= last < end:
            raise refuse(f"the list has no item {last!r}", f"use an index below {end}")
        if isinstance(edit, RemoveValue):
            del holder[last]
        elif last == len(holder):
            holder.append(edit.value)
        else:
            holder[last] = edit.value
    elif isinstance(holder, dict) and isinstance(last, str):
        if isinstance(edit, SetValue):
            holder[last] = edit.value
        elif last in holder:
            del holder[last]
        else:
            raise refuse(
                f"the file does not state {last!r}",
                "to remove what `base:` gives, set it to null",
            )
    else:
        raise refuse(f"nothing can hold {last!r} there", "name a key of a mapping, or a list index")


def _found(report: ValidationReport) -> list[ConfigProblem]:
    return [problem for result in report.files for problem in result.problems]


def _editor_problem(problem: ConfigProblem, root: Path, existed_before: bool) -> EditorProblem:
    file = Path(problem.file)
    if file.is_relative_to(root):
        file = file.relative_to(root)
    here = f"{root}{os.sep}"  # a message that names another file says it from the project
    return EditorProblem(
        **problem.model_dump(exclude={"file", "problem", "fix"}),
        file=str(file),
        problem=problem.problem.replace(here, ""),
        fix=None if problem.fix is None else problem.fix.replace(here, ""),
        existed_before=existed_before,
    )
