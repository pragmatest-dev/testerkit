"""The configuration a run used, beside what git has: UI-free and runner-neutral.

For one run, :func:`load_run_configuration` says for each definition among the files its
``run_config.yaml`` holds what the run used and, when it is known that the file was not
committed, which settings differ. The saved texts are read back with the same loaders as
the files of a project (:func:`saved_project`).

The pieces are separate, so that a history of one definition can use them too: the
project's definition folders at a commit (:func:`commit_snapshot`), the model a section is
built from at that commit (:func:`section_at_commit`), the differences of two saved
contents (:func:`setting_changes`) and the last commit of a definition's files
(:func:`last_change`).

Nothing is guessed: what cannot be read is named by a :data:`Problem`.
"""

from __future__ import annotations

import json
import posixpath
import re
import tempfile
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from datetime import datetime
from difflib import SequenceMatcher
from importlib.metadata import version
from pathlib import Path, PurePosixPath
from typing import Any, Literal, TypedDict

import yaml
from pydantic import BaseModel, ConfigDict, Field

from testerkit.analysis.runs_query import ConfigurationRuns, RunRow
from testerkit.config_errors import ConfigError
from testerkit.data.files import run_file_store
from testerkit.execution._git import git_output
from testerkit.execution.inline import INLINE_FOLDER
from testerkit.execution.phase_policy import policy_for
from testerkit.execution.redaction import redact_section
from testerkit.execution.run_config import OUTSIDE_FOLDER, key_place
from testerkit.models.catalog import InstrumentDefinition
from testerkit.models.names_and_units import reset_project_root, set_project_root
from testerkit.models.part import PartDefinition
from testerkit.models.project import DEVELOPMENT, ProfileConfig, ProjectConfig
from testerkit.models.run_config import (
    ConfigSection,
    SectionKind,
    SectionSource,
    canonical_json,
)
from testerkit.models.sequence import CLEARABLE_KEYS, SequenceConfig
from testerkit.models.station import StationDefinition
from testerkit.models.test_config import FixtureDefinition
from testerkit.sbom import saved_packages
from testerkit.store import (
    load_fixture,
    load_part,
    load_profile,
    load_project_file,
    load_sequence,
    load_station,
    load_strict,
    merged_definition_files,
    parse_definition_text,
    parse_file_map,
    reading_saved_config,
    resolve_catalog_ref,
)

_COMMIT = re.compile(r"^[0-9a-f]{4,64}$")
_SYMLINK, _SUBMODULE = "120000", "160000"
# The folders of definitions, which a commit's copy holds beside ``testerkit.yaml``.
_DEFINITION_FOLDERS = (
    "assets",
    "fixtures",
    "instruments",
    "parts",
    "profiles",
    "sequences",
    "stations",
)
# How many links of a chain of symlinks are followed.
_MAX_LINKS = 8
# What a redacted value reads in saved content (:mod:`testerkit.execution.redaction`).
_REDACTED_MARKS = ("[redacted]", "REDACTED:REDACTED@")
_KIND_ORDER: tuple[SectionKind, ...] = (
    "station",
    "sequence",
    "fixture",
    "part",
    "instrument",
    "profile",
    "project",
)

SectionState = Literal["committed", "modified", "same_settings", "unknown", "inline"]

Problem = Literal[
    "no_commit",
    "no_git",
    "commit_not_found",
    "submodule_commit_unknown",
    "outside_project",
    "link_not_followed",
    "other_project",
    "file_not_in_commit",
    "unreadable",
    "content_unreadable",
]

# The kind folders of definitions, by kind.
KIND_FOLDERS: dict[SectionKind, str] = {
    "station": "stations",
    "fixture": "fixtures",
    "part": "parts",
    "instrument": "instruments",
    "sequence": "sequences",
    "profile": "profiles",
}


class CommitInfo(BaseModel):
    """The last commit that touched a definition's files."""

    commit: str
    date: datetime
    author: str
    message: str


class SettingChange(BaseModel):
    """One setting that differs between the commit's content and the run's.

    ``setting`` is its path with names for list entries (``steps.a.limits.v.high``).
    ``entry`` and ``key`` are the same for people: the entry it belongs to (``a``, or empty)
    and the rest (``limits v high``). ``committed`` and ``run`` are set for ``changed``.
    """

    setting: str
    kind: Literal["changed", "added", "removed", "moved"] = "changed"
    entry: str = ""
    key: str = ""
    committed: str | None = None
    run: str | None = None

    @property
    def label(self) -> str:
        return " ".join(part for part in (self.entry, self.key) if part)


class Setting(BaseModel):
    """One setting of a run's content, named as :class:`SettingChange` names it."""

    setting: str
    value: str
    entry: str = ""
    key: str = ""


class SectionVersion(BaseModel):
    """One section of a run's configuration, against the run's commit."""

    kind: SectionKind
    name: str
    path: str | None = None
    state: SectionState
    problem: Problem | None = None
    changes: list[SettingChange] = Field(default_factory=list)
    # The saved settings that are not defaults, when there is nothing to compare them with.
    settings: list[Setting] = Field(default_factory=list)
    # A redacted value is on both sides, so whether it changed is not known.
    hidden: bool = False
    # The clone's history is cut before the last change of the files.
    history_cut: bool = False
    # A few words on what the definition holds, such as ``4 connections``.
    summary: str = ""
    last_change: CommitInfo | None = None

    @property
    def changed(self) -> bool:
        """Whether the run used something that was not committed."""
        return self.state in ("modified", "same_settings")


class RunConfiguration(BaseModel):
    """The configuration of one run.

    ``saved`` is ``never_saved`` for a run that names none, ``no_longer_saved`` when the
    file it names is not there and ``unreadable`` when this release cannot read it.
    """

    saved: Literal["saved", "never_saved", "no_longer_saved", "unreadable"]
    commit: str | None = None
    branch: str | None = None
    # The project had changes that were not committed when the run started.
    dirty: bool = False
    git: Literal["found", "no_git", "commit_not_found"] = "no_git"
    sections: list[SectionVersion] = Field(default_factory=list)
    # The run's TesterKit and the installed one, when the run saved another.
    other_release: tuple[str, str] | None = None


# Definitions that build on others with ``base:``, and how far that is followed.
WITH_BASE: tuple[SectionKind, ...] = ("station", "fixture", "part", "instrument")
MAX_BASES = 8


class GitUnavailable(Exception):
    """The project folder is in no git repository, or git did not answer."""


class CommitNotFound(Exception):
    """The repository has no such commit."""


class CommitSnapshot(BaseModel):
    """A temporary copy of a project's definition files at one commit."""

    model_config = ConfigDict(frozen=True)

    root: Path
    """The copy's project folder."""
    repository: Path
    sha: str
    prefix: str
    """The project folder inside the repository, ``""`` or ending in ``/``."""
    submodules: dict[str, tuple[Path, str]] = Field(default_factory=dict)
    """Project-relative submodule folder to its repository and commit."""
    unknown: tuple[str, ...] = ()
    """Submodule folders whose commit cannot be known."""
    links: dict[str, str] = Field(default_factory=dict)
    """Project-relative path of a followed symlink to its target's path in the repository."""
    broken: tuple[str, ...] = ()
    """Project-relative symlinks that lead out of the repository or to nothing in it."""


def _git_text(*args: str, cwd: Path) -> str | None:
    out = git_output(*args, cwd=cwd)
    return None if out is None else out.decode("utf-8", errors="replace")


def _tree(repository: Path, sha: str, paths: Sequence[str]) -> list[tuple[str, str, str]]:
    """``(mode, object, path)`` of every entry under *paths* at *sha*."""
    out = git_output("ls-tree", "-r", "-z", "--full-tree", sha, "--", *paths, cwd=repository)
    if out is None:
        raise GitUnavailable
    entries = []
    for line in filter(None, out.split(b"\0")):
        info, _, path = line.partition(b"\t")
        mode, _, obj = info.decode("ascii").split(" ")
        entries.append((mode, obj, path.decode("utf-8", errors="surrogateescape")))
    return entries


def read_blobs(repository: Path, oids: Sequence[str]) -> list[bytes]:
    """The content of each git object, with one git process.

    Raises:
        GitUnavailable: git did not answer.
    """
    if not oids:
        return []
    asked = "".join(f"{oid}\n" for oid in oids).encode("ascii")
    out = git_output("cat-file", "--batch", cwd=repository, stdin=asked)
    if out is None:
        raise GitUnavailable
    found, at = [], 0
    for _ in oids:
        end = out.index(b"\n", at)
        size = int(out[at:end].split()[-1])
        found.append(out[end + 1 : end + 1 + size])
        at = end + 1 + size + 1
    return found


def _write_blobs(repository: Path, blobs: Sequence[tuple[str, Path]]) -> None:
    """Write each git object to its file."""
    contents = read_blobs(repository, [obj for obj, _ in blobs])
    for (_, target), data in zip(blobs, contents):
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)


def locate_repository(project_dir: Path) -> tuple[Path, str] | None:
    """The repository *project_dir* lies in and its place there (``""`` or ending in ``/``),
    ``None`` when there is none or git does not answer."""
    out = _git_text("rev-parse", "--show-toplevel", "--show-prefix", cwd=project_dir)
    if out is None:
        return None
    top, _, prefix = out.partition("\n")
    return Path(top), prefix.strip("\n")


def _wanted(path: str) -> bool:
    name = PurePosixPath(path).name
    return name.endswith((".yaml", ".yml")) or name == "__init__.py"


def _inside(root: Path, relative: str) -> Path:
    """*relative* under *root*; a tree entry that would leave it is refused."""
    parts = PurePosixPath(relative).parts
    if not parts or PurePosixPath(relative).is_absolute() or ".." in parts:
        raise GitUnavailable
    return root.joinpath(*parts)


def link_target(link: str, text: str) -> str | None:
    """The path in the repository a symlink at *link* holding *text* names; ``None`` when it
    leaves the repository."""
    target = posixpath.normpath(posixpath.join(posixpath.dirname(link), text))
    if posixpath.isabs(text) or target == ".." or target.startswith("../"):
        return None
    return target


def _follow(
    repository: Path, sha: str, link: str, obj: str
) -> tuple[str, list[tuple[str, str, str]]] | None:
    """Where the symlink *link* leads in the same repository at *sha*: the target path and
    the tree entries there. ``None`` when it leaves the repository or nothing is there."""
    for _ in range(_MAX_LINKS):
        out = git_output("cat-file", "blob", obj, cwd=repository)
        if out is None:
            return None
        target = link_target(link, out.decode("utf-8", errors="surrogateescape"))
        if target is None:
            return None
        entries = _tree(repository, sha, [] if target == "." else [target])
        if not entries:
            return None
        if len(entries) != 1 or entries[0][2] != target or entries[0][0] != _SYMLINK:
            return target, entries
        link, obj = target, entries[0][1]
    return None


def _overlaps(target: str, folders: Sequence[str]) -> bool:
    """Whether a linked folder holds, or lies in, a folder that is copied anyway."""
    return target == "." or any(
        f"{folder}/".startswith(f"{target}/") or target.startswith(f"{folder}/")
        for folder in folders
    )


@contextmanager
def commit_snapshot(
    project_dir: Path, commit: str, *, dirty: bool, paths: Sequence[str] = ()
) -> Iterator[CommitSnapshot]:
    """``testerkit.yaml``, the definition folders and *paths* of the project at *commit*.

    *commit* is data: only a hexadecimal id is looked up. A symlink is followed when its
    target is in the same repository, and read at the same commit; a linked folder only
    when it leads outside what is copied anyway. A submodule's files are
    taken from its own repository at the commit the project recorded, which is the one the
    run used only when nothing was uncommitted (*dirty* false); else the folder is in
    ``unknown``. The copy is removed when the block ends.

    Raises:
        GitUnavailable: no repository, or git did not answer.
        CommitNotFound: the repository does not have *commit*.
    """
    located = locate_repository(project_dir)
    if located is None:
        raise GitUnavailable
    top, prefix = located
    if not _COMMIT.match(commit):
        raise CommitNotFound
    found = _git_text("rev-parse", "--verify", "--end-of-options", f"{commit}^{{commit}}", cwd=top)
    if found is None:
        raise CommitNotFound
    sha = found.strip()

    wanted = [prefix + path for path in ("testerkit.yaml", *_DEFINITION_FOLDERS, *paths) if path]
    folders = [prefix + folder for folder in _DEFINITION_FOLDERS]
    submodules: dict[str, tuple[Path, str]] = {}
    unknown: list[str] = []
    links: dict[str, str] = {}
    broken: list[str] = []
    with tempfile.TemporaryDirectory(prefix="testerkit-config-") as temporary:
        root = Path(temporary).resolve()
        pending = [(top, sha, wanted, "")]
        while pending:
            repository, at, asked, under = pending.pop()
            blobs: list[tuple[str, Path]] = []
            try:
                entries = [(*entry, "") for entry in _tree(repository, at, asked)]
                # (mode, object, path in the repository, the link's place in the copy)
                while entries:
                    mode, obj, path, placed = entries.pop()
                    relative = placed or under + path
                    if not placed and not under:
                        relative = relative.removeprefix(prefix)
                    if mode == _SUBMODULE:
                        inner = repository / path
                        if dirty or not (inner / ".git").exists():
                            unknown.append(f"{relative}/")
                            continue
                        submodules[f"{relative}/"] = (inner, obj)
                        pending.append((inner, obj, [], f"{relative}/"))
                    elif mode == _SYMLINK:
                        leads = None if placed else _follow(repository, at, path, obj)
                        if leads is None:
                            broken.append(relative)
                            continue
                        target, there = leads
                        folder = not (len(there) == 1 and there[0][2] == target)
                        if folder and not under and _overlaps(target, folders):
                            continue
                        for inner_mode, inner_obj, inner_path in there:
                            rest = inner_path[len(target) :] if target != "." else f"/{inner_path}"
                            if inner_mode == _SYMLINK:
                                broken.append(relative + rest)
                            else:
                                entries.append((inner_mode, inner_obj, inner_path, relative + rest))
                                links[relative + rest] = inner_path
                    elif _wanted(relative) or _wanted(path):
                        blobs.append((obj, _inside(root, relative)))
                _write_blobs(repository, blobs)
            except GitUnavailable:
                if not under:
                    raise
                # A submodule commit its clone has not got: only its files are unknown.
                unknown.append(under)
        yield CommitSnapshot(
            root=root,
            repository=top,
            sha=sha,
            prefix=prefix,
            submodules=submodules,
            unknown=tuple(unknown),
            links=links,
            broken=tuple(broken),
        )


class _Blocked(Exception):
    """A section cannot be rebuilt, for the reason it carries."""

    def __init__(self, problem: Problem) -> None:
        super().__init__(problem)
        self.problem: Problem = problem


def _outside(path: str) -> bool:
    """Whether a saved file was outside the project folder."""
    return OUTSIDE_FOLDER in PurePosixPath(path).parts


def project_settings(project: ProjectConfig) -> ProjectConfig:
    """The ``testerkit.yaml`` settings as they are compared and shown: no profiles (they
    have their own files) and every phase with its defaults filled in."""
    return project.model_copy(
        update={
            "profiles": {},
            "phases": {
                name: policy_for(name, project).complete(name)
                for name in dict.fromkeys((DEVELOPMENT, *project.phases))
            },
        }
    )


def section_model(root: Path, section: ConfigSection) -> BaseModel:
    """The model of the section's file in the project folder *root*, with its bases.

    Raises:
        ConfigError: the files do not load with this release, or are not there.
    """
    path = key_place(section.path, root)
    kind = section.kind
    if kind == "project":
        return project_settings(load_project_file(root))
    if kind == "instrument":
        entry = resolve_catalog_ref(section.name, project_root=root)
        if entry is None:
            raise ConfigError(file=path, problem=f"there is no instrument {section.name!r}")
        return entry
    loader = {
        "station": load_station,
        "fixture": load_fixture,
        "part": load_part,
        "profile": load_profile,
        "sequence": load_sequence,
    }[kind]
    return load_strict(loader, path)


def section_text(content: BaseModel) -> str:
    """A section's model as canonical JSON with secrets hidden: what is compared and shown."""
    return canonical_json(redact_section(content.model_dump(mode="json")))


def section_in_snapshot(snapshot: CommitSnapshot, section: ConfigSection) -> BaseModel:
    """:func:`section_model` at a commit, with a linked file loaded where its link stands.

    Raises:
        ConfigError: the files do not load, or are not in the copy.
    """
    try:
        section = section.model_copy(update={"path": _place(snapshot, section)})
        if any(section.path.startswith(folder) for folder in snapshot.unknown):
            raise _Blocked("submodule_commit_unknown")
        return section_model(snapshot.root, section)
    except _Blocked as blocked:
        raise ConfigError(file=snapshot.root, problem=blocked.problem) from blocked


def _definition_files(snapshot: CommitSnapshot, section: ConfigSection) -> list[str]:
    """The project-relative files the section is built from: its own, then each base."""
    own = [section.path]
    if section.kind not in ("station", "fixture", "part", "instrument"):
        return own
    found = merged_definition_files(section.kind, section.name, project_root=snapshot.root)
    base = Path(found.relative_to)
    chain = [(base / file.path).resolve() for file in found.chain]
    return [f.relative_to(snapshot.root).as_posix() for f in chain] or own


def last_change(snapshot: CommitSnapshot, files: Sequence[str]) -> tuple[CommitInfo | None, bool]:
    """The last commit, at or before the snapshot's, that touched one of *files* (paths
    relative to the project folder), and whether the history is cut before it (a shallow
    clone). No commit when they span repositories, none did, or the history is cut."""
    places = set()
    paths = []
    for file in files:
        inner = next((s for s in snapshot.submodules if file.startswith(s)), None)
        if inner is None:
            places.add((snapshot.repository, snapshot.sha))
            paths.append(snapshot.prefix + file)
        else:
            places.add(snapshot.submodules[inner])
            paths.append(file.removeprefix(inner))
        if file in snapshot.links:
            paths.append(snapshot.links[file])
    if len(places) != 1:
        return None, False
    [(repository, sha)] = places
    out = _git_text(
        "log", "-1", "--format=%H%x00%h%x00%aI%x00%an%x00%s", sha, "--", *paths, cwd=repository
    )
    if not out or not out.strip():
        return None, False
    full, commit, date, author, message = out.rstrip("\n").split("\0", 4)
    if full in shallow_cuts(repository):
        return None, True
    found = CommitInfo(
        commit=commit, date=datetime.fromisoformat(date), author=author, message=message
    )
    return found, False


def shallow_cuts(repository: Path) -> set[str]:
    """The commits a shallow clone has no parents of: each seems to add every file."""
    if (_git_text("rev-parse", "--is-shallow-repository", cwd=repository) or "").strip() != "true":
        return set()
    listed = _git_text("rev-parse", "--git-path", "shallow", cwd=repository)
    if listed is None:
        return set()
    try:
        return set((repository / listed.strip()).read_text(encoding="ascii").split())
    except OSError:
        return set()


# The keys that hold named entries, with what one entry is called. A name after one of
# them says enough by itself.
_CONTAINERS = {
    "instruments": "instrument",
    "steps": "step",
    "main": "step",
    "setup": "setup step",
    "cleanup": "cleanup step",
    "connections": "connection",
    "characteristics": "characteristic",
    "sites": "site",
    "phases": "phase",
}
# The keys that name an entry of a list.
_NAME_KEYS = ("name", "id", "test")
_ABSENT = object()


class _Part(BaseModel):
    """One step of a setting's path: a field, or the name of an entry."""

    model_config = ConfigDict(frozen=True)

    text: str
    entry: bool = False


class _Naming(TypedDict):
    setting: str
    entry: str
    key: str


def _naming(path: tuple[_Part, ...]) -> _Naming:
    """``setting``, ``entry`` and ``key`` of a path."""
    words = [
        part
        for at, part in enumerate(path)
        if not (part.text in _CONTAINERS and at + 1 < len(path) and path[at + 1].entry)
    ]
    entry = words.pop(0).text if words and words[0].entry else ""
    return {
        "setting": ".".join(part.text for part in path),
        "entry": entry,
        "key": " ".join(part.text for part in words),
    }


def _entry_naming(path: tuple[_Part, ...]) -> _Naming:
    """The naming of a whole entry that was added, removed or moved: ``step c``."""
    last, before = list(reversed(path))[:2] if len(path) > 1 else (None, None)
    noun = _CONTAINERS.get(before.text) if before else None
    if noun is None or last is None or not last.entry:
        return _naming(path)
    named = _naming(path[:-2])
    named["setting"] = ".".join(part.text for part in path)
    named["key"] = " ".join(x for x in (named["key"], noun, last.text) if x)
    return named


def _under(path: tuple[_Part, ...], key: str) -> tuple[_Part, ...]:
    named = bool(path) and not path[-1].entry and path[-1].text in _CONTAINERS
    return (*path, _Part(text=key, entry=named))


def _clears(path: tuple[_Part, ...]) -> bool:
    """Whether a written ``null`` at *path* takes a setting away (:data:`CLEARABLE_KEYS`,
    and an entry of ``limits:`` or ``mocks:``)."""
    return bool(path) and (
        path[-1].text in CLEARABLE_KEYS or (len(path) > 1 and path[-2].text in ("limits", "mocks"))
    )


def _text(value: Any, path: tuple[_Part, ...], *, quote: bool = False) -> str:
    if value is _ABSENT:
        return "not set"
    if value is None:
        return "cleared" if _clears(path) else "null"
    if isinstance(value, dict):
        return "set"
    if isinstance(value, list):
        return "a list"
    if isinstance(value, str) and value and not quote:
        return value
    return json.dumps(value, ensure_ascii=False)


def _hides(value: Any) -> bool:
    return isinstance(value, str) and any(mark in value for mark in _REDACTED_MARKS)


def _identities(items: list[Any]) -> list[str] | None:
    """The name of each entry of a list, when each has one of its own."""
    for key in _NAME_KEYS:
        names = [item.get(key) if isinstance(item, dict) else None for item in items]
        if all(isinstance(name, str) and name for name in names) and len(set(names)) == len(names):
            return names  # type: ignore[return-value]
    return None


def _at(items: Any, index: int) -> Any:
    return items[index] if isinstance(items, list) and index < len(items) else _ABSENT


class _Comparison:
    """The changes from the commit's content to the run's.

    A key only the run has is a change, ``null`` included. A key only the commit's content
    has is one unless the file at the commit did not state it (*stated*, the content with
    its defaults left out): then it is a default the run's release did not have.
    """

    def __init__(self) -> None:
        self.changes: list[SettingChange] = []
        self.hidden = False

    def value(self, before: Any, after: Any, stated: Any, path: tuple[_Part, ...]) -> None:
        if isinstance(before, dict) and isinstance(after, dict):
            for key in dict.fromkeys((*before, *after)):
                said = stated.get(key, _ABSENT) if isinstance(stated, dict) else _ABSENT
                self.value(
                    before.get(key, _ABSENT), after.get(key, _ABSENT), said, _under(path, key)
                )
        elif isinstance(before, list) and isinstance(after, list):
            self.listed(before, after, stated, path)
        elif before is _ABSENT:
            if isinstance(after, dict | list):
                self.changes.append(SettingChange(kind="added", **_entry_naming(path)))
            else:
                self.changes.append(
                    SettingChange(committed="not set", run=_text(after, path), **_naming(path))
                )
        elif after is _ABSENT:
            if stated is _ABSENT:
                return
            if isinstance(before, dict | list):
                self.changes.append(SettingChange(kind="removed", **_entry_naming(path)))
            else:
                self.changed(path, committed=_text(before, path), run="not set")
        elif type(before) is not type(after) or before != after:
            # One side is text and the other is not: quotes say which.
            text = isinstance(before, str), isinstance(after, str)
            quote = text[0] != text[1] and before is not None and after is not None
            unwritten = before is None and stated is _ABSENT
            self.changed(
                path,
                committed="not set" if unwritten else _text(before, path, quote=quote),
                run=_text(after, path, quote=quote),
            )
        elif _hides(before):
            self.hidden = True

    def changed(self, path: tuple[_Part, ...], *, committed: str, run: str) -> None:
        self.changes.append(SettingChange(committed=committed, run=run, **_naming(path)))

    def listed(
        self, before: list[Any], after: list[Any], stated: Any, path: tuple[_Part, ...]
    ) -> None:
        names, ran = _identities(before), _identities(after)
        if names is not None and ran is not None:
            self.named(before, after, stated, path, names, ran)
            return
        # Entries with no names pair by position.
        for index in range(max(len(before), len(after))):
            if index >= len(after):
                self.item("removed", before[index], index, path)
            elif index >= len(before):
                self.item("added", after[index], index, path)
            else:
                part = _Part(text=f"entry {index + 1}")
                self.value(before[index], after[index], _at(stated, index), (*path, part))

    def item(
        self, kind: Literal["added", "removed"], item: Any, index: int, path: tuple[_Part, ...]
    ) -> None:
        named = _naming(path)
        what = f"entry {index + 1}" if isinstance(item, dict | list) else _text(item, path)
        named["key"] = " ".join(x for x in (named["key"], what) if x)
        named["setting"] += f".{what}"
        self.changes.append(SettingChange(kind=kind, **named))

    def named(
        self,
        before: list[Any],
        after: list[Any],
        stated: Any,
        path: tuple[_Part, ...],
        names: list[str],
        ran: list[str],
    ) -> None:
        def entry(name: str) -> tuple[_Part, ...]:
            return (*path, _Part(text=name, entry=True))

        for name in (n for n in names if n not in ran):
            self.changes.append(SettingChange(kind="removed", **_entry_naming(entry(name))))
        for name in (n for n in ran if n not in names):
            self.changes.append(SettingChange(kind="added", **_entry_naming(entry(name))))
        common = [n for n in names if n in ran]
        now = [n for n in ran if n in names]
        matcher = SequenceMatcher(a=common, b=now, autojunk=False)
        kept = {
            common[i] for a, _, size in matcher.get_matching_blocks() for i in range(a, a + size)
        }
        for name in common:
            if name not in kept:
                self.changes.append(SettingChange(kind="moved", **_entry_naming(entry(name))))
        for index, name in enumerate(names):
            if name in ran:
                self.value(before[index], after[ran.index(name)], _at(stated, index), entry(name))


def setting_changes(committed: str, ran: str, stated: str) -> tuple[list[SettingChange], bool]:
    """The settings that differ between two saved contents (canonical JSON texts), and
    whether a redacted value is on both sides. *stated* is the committed content without
    the defaults its file did not write."""
    found = _Comparison()
    found.value(json.loads(committed), json.loads(ran), json.loads(stated), ())
    return found.changes, found.hidden


_MODELS: dict[SectionKind, type[BaseModel]] = {
    "station": StationDefinition,
    "fixture": FixtureDefinition,
    "part": PartDefinition,
    "sequence": SequenceConfig,
    "profile": ProfileConfig,
    "project": ProjectConfig,
    "instrument": InstrumentDefinition,
}


def _without_defaults(kind: SectionKind, content: dict[str, Any]) -> Any:
    """*content* without the settings that only hold a default; all of it when this
    release cannot read it as that kind."""
    try:
        model = _validated(kind, content)
        return model.model_dump(mode="json", exclude_defaults=True)
    except (ConfigError, ValueError):
        return content


def _validated(kind: SectionKind, content: dict[str, Any], name: str = "_") -> BaseModel:
    """The model of a saved content, which leaves out the ``id`` a file's name gives."""
    model = _MODELS[kind]
    if "id" in model.model_fields and "id" not in content:
        content = {"id": name, **content}
    return model.model_validate(content)


def _settings(value: Any, kept: Any, path: tuple[_Part, ...]) -> Iterator[Setting]:
    """Every setting of a saved content that is set and is not just a default."""
    if isinstance(value, dict):
        for key, inner in value.items():
            said = kept.get(key, _ABSENT) if isinstance(kept, dict) else _ABSENT
            yield from _settings(inner, said, _under(path, key))
    elif isinstance(value, list):
        names = _identities(value)
        for index, inner in enumerate(value):
            if names is None:
                part = _Part(text=f"entry {index + 1}")
            else:
                part = _Part(text=names[index], entry=True)
            yield from _settings(inner, _at(kept, index), (*path, part))
    elif value is None:
        if _clears(path):
            yield Setting(value="cleared", **_naming(path))
    elif kept is not _ABSENT:
        # An entry's name is its heading already.
        if path[-1].text not in _NAME_KEYS or not (len(path) > 1 and path[-2].entry):
            yield Setting(value=_text(value, path), **_naming(path))


def saved_settings(kind: SectionKind, saved: str) -> list[Setting]:
    """The settings of a saved content (canonical JSON text) that are not just defaults."""
    content = json.loads(saved)
    return list(_settings(content, _without_defaults(kind, content), ()))


def settings_fingerprint(kind: SectionKind, saved: str) -> str:
    """One text for equal settings: a saved content (canonical JSON) without the settings that
    only hold a default, so a setting a newer release adds is no difference."""
    return canonical_json(_without_defaults(kind, json.loads(saved)))


def _count(items: Any, word: str) -> str:
    number = len(items or ())
    return f"{number} {word}{'' if number == 1 else 's'}" if number else ""


def _summary(kind: SectionKind, content: dict[str, Any]) -> str:
    if kind == "station":
        return _count(content.get("instruments"), "instrument")
    if kind == "fixture":
        return _count(content.get("connections"), "connection")
    if kind == "part":
        return _count(content.get("characteristics"), "characteristic")
    if kind == "sequence":
        return _count(content.get("steps") or content.get("main"), "step")
    if kind == "project" and content.get("default_station"):
        return f"Default station {content['default_station']}"
    return ""


def _saved_content(section: ConfigSection, root: Path) -> tuple[str | None, Problem | None]:
    """The section's saved settings, from the project rebuilt in *root*, or why they can't
    be read."""
    token = set_project_root(root)
    try:
        return section_text(section_model(root, section)), None
    except (ConfigError, ValueError, OSError, yaml.YAMLError):
        return None, "content_unreadable"
    finally:
        reset_project_root(token)


def _other_project(snapshot: CommitSnapshot, sections: Sequence[ConfigSection], here: Path) -> bool:
    """Whether the run is of another project than the one in this folder of the repository:
    its name is neither the one at the commit nor the one the folder has now."""
    ran = next((s.name for s in sections if s.kind == "project"), None)
    if ran is None:
        return False
    names = []
    for root in (snapshot.root, here):
        try:
            names.append(load_project_file(root).name)
        except ConfigError:
            return False
    return ran not in names


def _place(snapshot: CommitSnapshot, section: ConfigSection) -> str:
    """The section's file as the copy holds it. A linked file saved by its target's path
    is loaded where the link stands, so its bases and roles resolve from there."""
    path = section.path
    here = snapshot.repository.resolve()
    target = here / snapshot.prefix / path
    links = [link for link, to in snapshot.links.items() if here / to == target]
    named = [link for link in links if PurePosixPath(link).stem == section.name]
    if named:
        return named[0]
    if links and path.split("/")[0] not in _DEFINITION_FOLDERS:
        return links[0]
    if _outside(path):
        raise _Blocked("outside_project")
    return path


def _in_submodule(snapshot: CommitSnapshot, path: str) -> bool:
    """Whether a folder above the project-relative *path* is a submodule at the commit."""
    above = [parent.as_posix() for parent in PurePosixPath(snapshot.prefix + path).parents][:-1]
    listed = _git_text(
        "ls-tree", "--full-tree", snapshot.sha, "--", *above, cwd=snapshot.repository
    )
    return bool(above) and any(line.startswith(_SUBMODULE) for line in (listed or "").splitlines())


def stated_text(snapshot: CommitSnapshot, kind: SectionKind, content: BaseModel) -> str:
    """The commit's content without the defaults its files did not write."""
    if kind == "project":
        content = load_project_file(snapshot.root)
    return json.dumps(content.model_dump(mode="json", exclude_unset=True))


def _compare(
    section: ConfigSection,
    version: SectionVersion,
    saved: str | None,
    snapshot: CommitSnapshot,
) -> None:
    """Fill *version* from the files at the run's commit."""
    token = set_project_root(snapshot.root)
    try:
        section = section.model_copy(update={"path": _place(snapshot, section)})
        path = section.path
        if any(path.startswith(folder) for folder in snapshot.unknown):
            raise _Blocked("submodule_commit_unknown")
        if not (snapshot.root / path).is_file():
            linked = any(path == b or path.startswith(f"{b}/") for b in snapshot.broken)
            if linked:
                raise _Blocked("link_not_followed")
            in_submodule = _in_submodule(snapshot, path)
            raise _Blocked("submodule_commit_unknown" if in_submodule else "file_not_in_commit")
        files = _definition_files(snapshot, section)
        version.last_change, version.history_cut = last_change(snapshot, files)
        if saved is None or section.source != "modified":
            return
        content = section_model(snapshot.root, section)
        version.changes, version.hidden = setting_changes(
            section_text(content), saved, stated_text(snapshot, section.kind, content)
        )
        if not version.changes:
            version.state = "same_settings"
    except _Blocked as blocked:
        version.problem = blocked.problem
    except (ConfigError, ValueError, OSError, yaml.YAMLError):
        # A submodule that cannot be known may hold a base of a definition beside it.
        folder = section.path.split("/")[0]
        hidden_base = any(u.split("/")[0] == folder for u in snapshot.unknown)
        version.problem = "submodule_commit_unknown" if hidden_base else "unreadable"
    finally:
        reset_project_root(token)


def _source_at_snapshot(
    section: ConfigSection, files: Mapping[str, str], snapshot: CommitSnapshot
) -> tuple[SectionSource | None, Problem | None]:
    """:func:`_source_of` against the copy of the run's commit, or why it is not known."""

    def at_commit(key: str) -> bytes | None:
        if _outside(key):
            raise _Blocked("outside_project")
        if any(key.startswith(folder) for folder in snapshot.unknown):
            raise _Blocked("submodule_commit_unknown")
        place = _place(snapshot, section) if key == section.path else key
        if (snapshot.root / place).is_file():
            return (snapshot.root / place).read_bytes()
        if any(key == link or key.startswith(f"{link}/") for link in snapshot.broken):
            raise _Blocked("link_not_followed")
        if _in_submodule(snapshot, key):
            raise _Blocked("submodule_commit_unknown")
        return None

    try:
        return _source_of(section_files(section.kind, files, section.path), at_commit), None
    except _Blocked as blocked:
        return None, blocked.problem


def commit_reader(repository: Path, sha: str, prefix: str) -> Callable[[str], bytes | None]:
    """Reads a saved file's path as the commit *sha* has it, ``None`` when it does not.

    The reader is for :func:`source_at`, which answers ``None`` where the commit does not tell.
    """

    def read(key: str) -> bytes | None:
        if _outside(key):
            raise _Blocked("outside_project")
        path = prefix + key
        entries = _tree(repository, sha, [path])
        if not entries:
            above = [p.as_posix() for p in PurePosixPath(path).parents][:-1]
            listed = (
                _git_text("ls-tree", "--full-tree", sha, "--", *above, cwd=repository)
                if above
                else None
            )
            if any(line.startswith((_SUBMODULE, _SYMLINK)) for line in (listed or "").splitlines()):
                raise _Blocked("link_not_followed")
            return None
        mode, obj, found = entries[0]
        if mode == _SYMLINK:
            leads = _follow(repository, sha, found, obj)
            if leads is None or [entry[2] for entry in leads[1]] != [leads[0]]:
                raise _Blocked("link_not_followed")
            obj = leads[1][0][1]
        return git_output("cat-file", "blob", obj, cwd=repository)

    return read


def source_at(
    files: Mapping[str, str], at_commit: Callable[[str], bytes | None]
) -> SectionSource | None:
    """:func:`_source_of` with :func:`commit_reader`: ``None`` where it is not known."""
    try:
        return _source_of(files, at_commit)
    except (_Blocked, GitUnavailable):
        return None


def section_files(kind: SectionKind, files: Mapping[str, str], path: str) -> dict[str, str]:
    """Of the saved *files*, the one at *path* and each one it builds on."""
    found = {path: files[path]}
    if kind not in WITH_BASE:
        return found
    at = path
    for _ in range(MAX_BASES):
        try:
            base = parse_definition_text(files[at], Path(at)).get("base")
        except ConfigError:
            break
        folder = PurePosixPath(at).parent
        at = next(
            (
                key
                for key in sorted(files, key=lambda k: PurePosixPath(k).parent != folder)
                if base and PurePosixPath(key).stem == str(base) and key not in found
            ),
            "",
        )
        if not at:
            break
        found[at] = files[at]
    return found


def _section_version(
    section: ConfigSection,
    files: Mapping[str, str],
    saved_root: Path,
    snapshot: CommitSnapshot | None,
    git_problem: Problem | None,
    other: bool,
) -> SectionVersion:
    version = SectionVersion(
        kind=section.kind,
        name=section.name,
        path=section.path,
        state="unknown",
    )
    source, problem = section.source, None
    if source is None:
        if snapshot is None:
            problem = git_problem
        elif other:
            problem = "other_project"
        else:
            source, problem = _source_at_snapshot(section, files, snapshot)
    section = section.model_copy(update={"source": source})
    version.state, version.problem = source or "unknown", problem
    saved, saved_problem = _saved_content(section, saved_root)
    if saved is not None:
        version.summary = _summary(section.kind, json.loads(saved))
    if source in ("committed", "modified") and snapshot is not None:
        _compare(section, version, saved, snapshot)
    # The run used what its commit has: nothing is in question.
    if section.source == "committed":
        version.problem = None
        return version
    if saved is None:
        version.problem = saved_problem
    elif version.state in ("unknown", "inline") or (
        version.state == "modified" and version.problem is not None
    ):
        version.settings = saved_settings(section.kind, saved)
    return version


def _other_release(run: RunRow, data_dir: Path) -> tuple[str, str] | None:
    """The TesterKit the run saved and the installed one, when they differ."""
    try:
        packages = saved_packages(data_dir, run) or []
    except ValueError:
        return None
    ran = next((p.version for p in packages if p.name.lower() == "testerkit"), None)
    now = version("testerkit")
    return (ran, now) if ran and ran != now else None


class RunConfigUnreadable(Exception):
    """The run's saved configuration is there and this release cannot read it."""


def read_run_config(run: RunRow, data_dir: Path) -> dict[str, str] | None:
    """The files of the ``run_config.yaml`` at the run's ``run_config_uri``, or ``None`` when
    the run names none or the file is not there.

    Raises:
        RunConfigUnreadable: this release cannot read it.
    """
    if not run.run_config_uri:
        return None
    raw = run_file_store(data_dir).read(run.run_config_uri)
    if raw is None:
        return None
    try:
        files = parse_file_map(raw.decode("utf-8"))
        for key in files:
            key_place(key, Path())
    except ValueError as exc:
        raise RunConfigUnreadable from exc
    return files


@contextmanager
def saved_project(files: Mapping[str, str]) -> Iterator[Path]:
    """A temporary project folder holding the saved *files*, for the loaders to read."""
    with tempfile.TemporaryDirectory(prefix="testerkit-run-config-") as temporary:
        root = Path(temporary).resolve()
        for key, text in files.items():
            target = key_place(key, root)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(text.encode("utf-8"))
        yield root


def _lines(content: bytes) -> bytes:
    return content.replace(b"\r\n", b"\n")


def _source_of(
    files: Mapping[str, str], at_commit: Callable[[str], bytes | None] | None = None
) -> SectionSource | None:
    """Where the saved *files* of one definition came from, worked out when it is shown.

    ``inline`` by their path; else ``committed`` when each is the text *at_commit* gives
    (line endings aside) and ``modified`` when one is not. ``None`` without a commit to read.
    """
    if any(INLINE_FOLDER in PurePosixPath(key).parts for key in files):
        return "inline"
    if at_commit is None:
        return None
    for key, text in files.items():
        committed = at_commit(key)
        if committed is None or _lines(committed) != _lines(text.encode("utf-8")):
            return "modified"
    return "committed"


def _stated(key: str, text: str) -> dict[str, Any]:
    try:
        return parse_definition_text(text, Path(key))
    except ConfigError:
        return {}


def _kind_of(key: str, ids: Mapping[SectionKind, str | None]) -> SectionKind | None:
    """The kind of a saved file: by its kind folder, else, for a file the run was given by
    path, by the definition the run names."""
    path = PurePosixPath(key)
    folders: dict[str, SectionKind] = {folder: kind for kind, folder in KIND_FOLDERS.items()}
    if not path.is_absolute() and path.parts[0] in folders:
        return folders[path.parts[0]]
    return next((kind for kind, name in ids.items() if name == path.stem), None)


def _role_definitions(stated: Mapping[str, Any]) -> set[str]:
    """The instrument definitions that the roles of a station or fixture file name."""
    roles = stated.get("instruments")
    if not isinstance(roles, dict):
        return set()
    return {
        str(role["definition"])
        for role in roles.values()
        if isinstance(role, dict) and role.get("definition")
    }


def sections_of(
    files: Mapping[str, str], ids: Mapping[SectionKind, str | None]
) -> list[ConfigSection]:
    """The definitions among the saved *files*; a file that another one only builds on
    (``base:``) is part of that one. *ids* are the definitions the run names; an instrument
    definition is also listed when a role names it."""
    stated = {key: _stated(key, text) for key, text in files.items()}
    kinds: dict[str, SectionKind | None] = {
        key: "project" if PurePosixPath(key).name == "testerkit.yaml" else _kind_of(key, ids)
        for key in files
    }
    bases = {(kinds[key], str(data["base"])) for key, data in stated.items() if "base" in data}
    used = {("instrument", name) for data in stated.values() for name in _role_definitions(data)}
    used |= {(kind, name) for kind, name in ids.items() if name}
    found = []
    for key in sorted(files):
        kind, stem = kinds[key], PurePosixPath(key).stem
        if kind is None or ((kind, stem) in bases and (kind, stem) not in used):
            continue
        source = _source_of({key: files[key]})
        name = stem
        if kind == "project":
            name = str(stated[key].get("name") or stem)
        found.append(ConfigSection(kind=kind, name=name, source=source, path=key))
    return found


def definition_ids(
    run: RunRow | ConfigurationRuns,
) -> dict[SectionKind, str | None]:
    """The definitions a run names."""
    return {
        "station": run.station_definition,
        "fixture": run.fixture_definition,
        "part": run.part_definition,
        "sequence": run.sequence_id,
        "profile": run.profile_id,
    }


def load_run_configuration(run: RunRow, *, project_dir: Path, data_dir: Path) -> RunConfiguration:
    """The configuration *run* used, compared with its commit in the repository that holds
    *project_dir*; *data_dir* holds the run's saved files."""
    commit = (run.git_commit or "").removesuffix("-dirty")
    dirty = (run.git_commit or "").endswith("-dirty")
    result = RunConfiguration(
        saved="saved", commit=commit or None, branch=run.git_branch, dirty=dirty
    )
    try:
        files = read_run_config(run, data_dir)
    except RunConfigUnreadable:
        result.saved = "unreadable"
        return result
    if files is None:
        result.saved = "no_longer_saved" if run.run_config_uri else "never_saved"
        return result
    result.other_release = _other_release(run, data_dir)
    sections = sections_of(files, definition_ids(run))

    with saved_project(files) as saved_root, reading_saved_config():

        def versions(snapshot: CommitSnapshot | None, problem: Problem | None) -> None:
            other = snapshot is not None and _other_project(snapshot, sections, project_dir)
            result.sections = [
                _section_version(s, files, saved_root, snapshot, problem, other) for s in sections
            ]

        if not commit:
            versions(None, "no_commit")
        else:
            try:
                # Every saved file, not only the sections': a base can lie outside the
                # definition folders.
                paths = [key for key in files if not _outside(key)]
                with commit_snapshot(project_dir, commit, dirty=dirty, paths=paths) as snapshot:
                    result.git = "found"
                    versions(snapshot, None)
            except GitUnavailable:
                versions(None, "no_git")
            except CommitNotFound:
                result.git = "commit_not_found"
                versions(None, "commit_not_found")
    result.sections.sort(key=lambda s: (not s.changed, _KIND_ORDER.index(s.kind), s.name))
    return result
