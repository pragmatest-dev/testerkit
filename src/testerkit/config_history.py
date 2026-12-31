"""The versions of one definition, newest first: UI-free and runner-neutral.

A version is a commit that changed the definition's file or one of its ``base:`` files, or
settings that runs saved and git does not have. :func:`load_history` lists them with the
runs of each; :func:`describe_versions` says what differs from the version before, for the
ones that are shown; :func:`version_text` and :func:`reusable_text` give one version's file.

Settings that runs saved belong to the file on disk, or to a commit's file, when that file
rebuilt with each group's own phase, site, asset and fixture (the asset and fixture files as
they are now) gives the same settings; else they are a row of their own.

Git is asked a fixed number of times for the list, however many commits and runs there are,
and each commit's file is rebuilt at most once for each thing the runs applied. One saved
configuration is read for each different configuration of the runs, never one for each run.
"""

from __future__ import annotations

import json
import posixpath
import sys
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field

from testerkit import store
from testerkit.analysis.runs_query import ConfigurationRuns, RunRow, RunsQuery
from testerkit.config_errors import ConfigError
from testerkit.config_versions import (
    CommitInfo,
    CommitNotFound,
    CommitSnapshot,
    GitUnavailable,
    ManifestUnreadable,
    RunFacts,
    Setting,
    SettingChange,
    commit_snapshot,
    link_target,
    locate_repository,
    model_of,
    read_blobs,
    read_manifest,
    saved_settings,
    section_at_commit,
    section_in_snapshot,
    setting_changes,
    settings_fingerprint,
    shallow_cuts,
    stated_text,
)
from testerkit.execution._git import (
    get_git_remote,
    get_project_name,
    git_output,
    repository_address,
)
from testerkit.execution.redaction import redact_section
from testerkit.execution.run_config import section_path, section_text
from testerkit.models.names_and_units import reset_project_root, set_project_root
from testerkit.models.project import DEVELOPMENT
from testerkit.models.run_config import ConfigSection, RunConfigManifest, SectionKind

_FOLDERS: dict[SectionKind, str] = {
    "station": "stations",
    "fixture": "fixtures",
    "part": "parts",
    "instrument": "instruments",
    "sequence": "sequences",
    "profile": "profiles",
}
_WITH_BASE: tuple[SectionKind, ...] = ("station", "fixture", "part", "instrument")
# How many ``base:`` files of a chain are followed.
_MAX_BASES = 8
# How many runs of one configuration are asked for its saved file, newest first.
_TRIES = 3
_EARLIEST = datetime.min.replace(tzinfo=UTC)
_LINK_MODE = "120000"
# How many links of a chain of symlinks are followed.
_MAX_LINKS = 8
# A site index no fixture has: the fixture is read whole.
_WHOLE_FIXTURE = sys.maxsize
# What a redacted value reads in saved content.
_REDACTED = ("[redacted]", "REDACTED:REDACTED@")

#: ``commit``: git has it. ``saved``: what runs saved. ``file``: the file on disk, when no
#: commit and no run has it.
VersionSource = Literal["commit", "saved", "file"]


class Unit(BaseModel):
    """One unit that ran with a version, with its newest run."""

    part_number: str = ""
    serial_number: str = ""
    outcome: str = ""
    run_id: str
    last: datetime

    @property
    def failed(self) -> bool:
        return self.outcome in ("failed", "errored")


class Version(BaseModel):
    """One version of a definition."""

    key: str
    source: VersionSource
    current: bool = False
    # What the runs applied to the file, for saved settings that no file holds.
    applied: str = ""
    # Runs of this commit that were not committed and saved the same settings.
    uncommitted_runs: int = 0
    # Those settings hold a hidden value, which cannot be compared.
    hidden: bool = False
    # The commit removed the file.
    removed: bool = False
    commit: CommitInfo | None = None
    # The full id of the commit: of a commit version, else the one a saved version is on top of.
    sha: str | None = None
    # A saved version whose runs name a commit this repository does not have.
    missing_commit: str | None = None
    # The file, relative to the project, as this version has it.
    path: str | None = None
    # A commit version's files in the repository with their git ids: its own, then each base.
    files: list[tuple[str, str]] = Field(default_factory=list)
    content_hash: str | None = None
    facts: RunFacts = Field(default_factory=RunFacts)
    # The version before, which this one is compared with.
    previous: str | None = None
    runs: int = 0
    failed_runs: int = 0
    # Some runs gave no serial number, so how many units ran is not known.
    units_unknown: bool = False
    units: list[Unit] = Field(default_factory=list)
    # The fixtures the runs name, saved section or not.
    run_fixtures: list[str] = Field(default_factory=list)
    first: datetime | None = None
    last: datetime | None = None
    changed_on_disk: datetime | None = None

    @property
    def failed(self) -> int:
        return sum(unit.failed for unit in self.units)


class History(BaseModel):
    """The versions of one definition, newest first.

    ``git`` is ``outside`` for a file that is not in the project's repository (such as a
    definition that comes with TesterKit) and ``submodule`` for one in a submodule; for both,
    and without git, the versions come from runs only.
    """

    kind: SectionKind
    name: str
    # The definition's file relative to the project; ``None`` when there is none now.
    path: str | None = None
    git: Literal["found", "no_git", "no_commit", "no_answer", "outside", "submodule"] = "no_git"
    # A file that is needed and cannot be read, in words; empty when all can.
    unreadable: str = ""
    # A definition folder holds a symlink, so a commit is read from a copy of all of it.
    links: bool = False
    versions: list[Version] = Field(default_factory=list)
    # Runs whose saved configuration is not there or cannot be read.
    unsaved_runs: int = 0
    # The clone's history is cut, so the oldest commit shown may not be the first.
    history_cut: bool = False
    # The index has not read every run file yet.
    indexing: bool = False

    def version(self, key: str) -> Version | None:
        return next((v for v in self.versions if v.key == key), None)


class Detail(BaseModel):
    """What a version holds, against the version before."""

    changes: list[SettingChange] = Field(default_factory=list)
    # The settings that are not defaults, when there is no version before.
    settings: list[Setting] = Field(default_factory=list)
    compared: bool = False
    # A hidden value is on both sides, so whether it changed is not known.
    hidden: bool = False
    # Why this version or the one before cannot be read.
    problem: Literal["unreadable", "content_missing", "previous_unreadable"] | None = None


class VersionText(BaseModel):
    """A version as YAML. ``written`` is true when it was made from what a run saved."""

    text: str | None = None
    written: bool = False
    why_not: str = ""


def _git(*args: str, cwd: Path, stdin: str | None = None) -> str:
    data = None if stdin is None else stdin.encode("utf-8", errors="surrogateescape")
    out = git_output(*args, cwd=cwd, stdin=data)
    if out is None:
        raise GitUnavailable
    return out.decode("utf-8", errors="surrogateescape")


def _ids(repository: Path, specs: Sequence[str]) -> list[str | None]:
    """The git object id of each spec, ``None`` for one the repository does not have."""
    if not specs:
        return []
    out = _git(
        "cat-file",
        "--batch-check=%(objectname)",
        cwd=repository,
        stdin="".join(f"{s}\n" for s in specs),
    )
    return [None if " " in line else line for line in out.splitlines()]


class _Rename(BaseModel):
    commit: str
    old: str
    new: str


def _renames(repository: Path, tips: Sequence[str], folder: str) -> list[_Rename]:
    """The files git shows as renamed inside *folder* (a path in the repository)."""
    out = _git(
        "log",
        "--full-history",
        "--diff-filter=R",
        "--name-status",
        "-M",
        "-z",
        "--format=%x01%H",
        *tips,
        "--",
        folder,
        cwd=repository,
    )
    found = []
    for block in filter(None, out.split("\x01")):
        commit, _, rest = block.partition("\0")
        parts = [p for p in rest.lstrip("\n").split("\0") if p]
        for status, old, new in zip(parts[::3], parts[1::3], parts[2::3]):
            if status.lstrip("\n").startswith("R"):
                found.append(_Rename(commit=commit.strip(), old=old, new=new))
    return found


class _Graph(BaseModel):
    """The commits reachable from ``HEAD`` and the runs, oldest first, with their parents."""

    order: list[str]
    parents: dict[str, list[str]]


def _graph(repository: Path, tips: Sequence[str]) -> _Graph:
    out = _git("rev-list", "--topo-order", "--reverse", "--parents", *tips, cwd=repository)
    rows = [line.split() for line in out.splitlines()]
    return _Graph(order=[r[0] for r in rows], parents={r[0]: r[1:] for r in rows})


def _ancestry(graph: _Graph, marked: Sequence[str]) -> dict[str, int]:
    """For each commit, a bit for each of *marked* that is it or an ancestor of it."""
    bits = {commit: 1 << at for at, commit in enumerate(marked)}
    masks: dict[str, int] = {}
    for commit in graph.order:
        mask = bits.get(commit, 0)
        for parent in graph.parents[commit]:
            mask |= masks.get(parent, 0)
        masks[commit] = mask
    return masks


def _steps(renames: Sequence[_Rename], path: str) -> list[_Rename]:
    """The renames that led to *path*, newest first."""
    found: list[_Rename] = []
    current = path
    for _ in range(_MAX_BASES):
        step = next((r for r in renames if r.new == current), None)
        if step is None or step in found:
            break
        found.append(step)
        current = step.old
    return found


class _Lineage:
    """The path the definition's file has at each commit, going back over renames."""

    def __init__(self, graph: _Graph, renames: Sequence[_Rename], path: str) -> None:
        self.steps = _steps(renames, path)
        # renames that took the path away: what had it before them is another definition
        away = [r.commit for r in renames if r.old == path and r not in self.steps]
        self.away = set(away)
        marked = [s.commit for s in self.steps] + away
        self._masks = _ancestry(graph, marked)
        self._away = ((1 << len(away)) - 1) << len(self.steps)
        self.path = path
        self.paths = [path, *(s.old for s in self.steps)]

    def at(self, commit: str) -> str:
        mask = self._masks.get(commit, 0)
        for at, step in enumerate(self.steps):
            if mask >> at & 1:
                return step.new
        return self.steps[-1].old if self.steps else self.path

    def reused(self, commit: str) -> bool:
        """Whether a file at the path at *commit* is one that was renamed away later."""
        return self._masks.get(commit, 0) & self._away != self._away


def _base_name(data: bytes, path: Path) -> str | None:
    try:
        content = store.parse_definition_text(store.definition_text(data, path), path)
    except ConfigError:
        return None
    base = content.get("base")
    return base if isinstance(base, str) else None


def _followed(repository: Path, links: set[str], specs: Sequence[tuple[str, str]]) -> list:
    """The ``(path, git id)`` each ``(commit, path)`` holds, a symlink followed to its target
    at the same commit; ``None`` where the commit has no file there."""
    found: list[tuple[str, str] | None] = [None] * len(specs)
    asked = [(at, commit, path) for at, (commit, path) in enumerate(specs)]
    for _ in range(_MAX_LINKS):
        oids = _ids(repository, [f"{commit}:{path}" for _, commit, path in asked])
        linked = []
        for (at, commit, path), oid in zip(asked, oids):
            if oid in links:
                linked.append((at, commit, path, oid))
            elif oid:
                found[at] = (path, oid)
        if not linked:
            break
        unique = sorted({oid for *_, oid in linked})
        texts = dict(zip(unique, read_blobs(repository, unique)))
        asked = []
        for at, commit, path, oid in linked:
            target = link_target(path, texts[oid].decode("utf-8", errors="surrogateescape"))
            if target is not None:
                asked.append((at, commit, target))
    return found


def _states(
    repository: Path,
    graph: _Graph,
    lineage: _Lineage,
    candidates: dict[str, list[str]],
    links: set[str],
) -> dict[str, tuple[tuple[str, str], ...]]:
    """For each commit, ``(path, git id)`` of the definition's file and then of each base;
    nothing without the file. *candidates* is the files a ``base:`` of each name may be."""
    own = _followed(repository, links, [(c, lineage.at(c)) for c in graph.order])
    chains = {c: [state] for c, state in zip(graph.order, own) if state}
    names: dict[str, str | None] = {}
    todo = list(chains)
    for _ in range(_MAX_BASES):
        unread = sorted({chains[c][-1][1] for c in todo} - names.keys())
        for oid, data in zip(unread, read_blobs(repository, unread)):
            names[oid] = _base_name(data, repository / "base.yaml")
        asked: list[tuple[str, str]] = []
        for commit in todo:
            base = names[chains[commit][-1][1]]
            seen = {path for path, _ in chains[commit]}
            asked += [(commit, p) for p in candidates.get(base or "", []) if p not in seen]
        todo = []
        for (commit, _), state in zip(asked, _followed(repository, links, asked)):
            if state and commit not in todo:
                chains[commit].append(state)
                todo.append(commit)
        if not todo:
            break
    return {c: tuple(chain) for c, chain in chains.items()}


class _Commits(BaseModel):
    """Which version each commit has."""

    # commit -> the commit that made the version it has, None without the file
    version: dict[str, str | None]
    # version commit -> the version commit before it
    previous: dict[str, str | None]
    removals: set[str]


def _version_commits(graph: _Graph, states: dict[str, tuple[tuple[str, str], ...]]) -> _Commits:
    version: dict[str, str | None] = {}
    previous: dict[str, str | None] = {}
    removals: set[str] = set()
    for commit in graph.order:
        state = states.get(commit, ())
        parents = graph.parents[commit]
        same = next((p for p in parents if states.get(p, ()) == state), None)
        if same is not None:
            version[commit] = version[same]
            continue
        before = next((version[p] for p in parents if version[p] is not None), None)
        had = any(states.get(p) for p in parents)
        if not state:
            version[commit] = commit if had else None
            if had:
                removals.add(commit)
                previous[commit] = before
            continue
        version[commit] = commit
        previous[commit] = None if before in removals else before
    return _Commits(version=version, previous=previous, removals=removals)


def _commit_infos(repository: Path, shas: Sequence[str]) -> dict[str, CommitInfo]:
    if not shas:
        return {}
    out = _git(
        "log",
        "--no-walk=unsorted",
        "--stdin",
        "--format=%H%x00%h%x00%aI%x00%an%x00%s",
        cwd=repository,
        stdin="".join(f"{s}\n" for s in shas),
    )
    found = {}
    for line in out.splitlines():
        full, short, date, author, message = line.split("\0", 4)
        found[full] = CommitInfo(
            commit=short, date=datetime.fromisoformat(date), author=author, message=message
        )
    return found


class _File(BaseModel):
    """The definition's file as it is now."""

    # Relative to the project; None when there is no file, or it is not in the project.
    path: str | None = None
    # The same file with links followed: what a run saves.
    real: str | None = None
    exists: bool = False


def _current_file(kind: SectionKind, name: str, project_dir: Path) -> _File:
    root = project_dir.resolve()
    if kind == "project":
        path = root / "testerkit.yaml"
        exists = path.is_file()
    else:
        path, exists = store.definition_path(kind, name, root)
        if not exists and kind == "instrument":
            chain = store.merged_definition_files(kind, name, project_root=root)
            if chain.chain:
                return _File(exists=True)  # it comes with TesterKit
    if not exists:
        return _File()
    real = path.resolve()
    return _File(
        path=path.relative_to(root).as_posix(),
        real=real.relative_to(root).as_posix() if real.is_relative_to(root) else real.as_posix(),
        exists=True,
    )


def _candidates(
    repository: Path, tips: Sequence[str], folder: str
) -> tuple[dict[str, list[str]], set[str]]:
    """Every file that was ever in *folder*, by the name a ``base:`` gives it, and the git
    ids of the symlinks there."""
    out = _git(
        "log", "--raw", "--no-renames", "--no-abbrev", "-z", "--format=", *tips, "--", folder,
        cwd=repository,
    )  # fmt: skip
    paths: set[str] = set()
    links: set[str] = set()
    parts = [p.strip("\n") for p in out.split("\0")]
    for info, path in zip(parts[::1], parts[1::1]):
        if not info.startswith(":"):
            continue
        _, new_mode, _, new_oid, _ = info.split()
        if new_mode == _LINK_MODE:
            links.add(new_oid)
        paths.add(path)
    found: dict[str, list[str]] = {}
    for path in sorted(paths):
        if path.endswith((".yaml", ".yml")):
            found.setdefault(PurePosixPath(path).stem, []).append(path)
    return found, links


class _Run(BaseModel):
    """A group of runs and the section of the definition in their saved configuration."""

    group: ConfigurationRuns
    section: ConfigSection
    manifest: RunConfigManifest

    @property
    def commit(self) -> str:
        return (self.group.git_commit or "").removesuffix("-dirty")

    def facts(self, kind: SectionKind) -> RunFacts:
        """What the run applied to the file of a definition of *kind*, and nothing else."""
        g, manifest = self.group, self.manifest
        if kind == "project":
            return RunFacts(phase=manifest.phase.phase if manifest.phase else DEVELOPMENT)
        if kind == "fixture":
            return RunFacts(
                site_index=g.site_index or 0, fixture_serial_number=g.fixture_serial_number
            )
        if kind == "station":
            return RunFacts(
                station_serial_number=g.station_serial_number,
                fixture_serial_number=g.fixture_serial_number,
                fixture=next((s for s in manifest.sections if s.kind == "fixture"), None),
            )
        return RunFacts()


def _applied(kind: SectionKind, facts: Sequence[RunFacts]) -> str:
    """In a few words what the runs applied to the file, else nothing."""

    def several(word: str, values: Sequence[object]) -> str:
        named = list(dict.fromkeys(str(v) for v in values if v))
        return f"{word}{'s' if len(named) > 1 else ''} {', '.join(named)}" if named else ""

    if kind == "project":
        phases = several("phase", [f.phase for f in facts if f.phase != DEVELOPMENT])
        return f"in {phases}" if phases else ""
    fixtures = several("fixture", [f.fixture.name for f in facts if f.fixture])
    assets = several(
        "asset", [x for f in facts for x in (f.station_serial_number, f.fixture_serial_number)]
    )
    said = " and ".join(filter(None, (fixtures, assets)))
    said = f"with {said}" if said else ""
    if any(f.site_index for f in facts):
        sites = several("site", sorted({f.site_index + 1 for f in facts}))
        said = f"{said} at {sites}".strip()
    return said


def _manifests(
    groups: Sequence[ConfigurationRuns], data_dir: Path
) -> dict[str, RunConfigManifest | None]:
    """The saved configuration of each different ``config_hash``, read from its newest run."""
    by_hash: dict[str, list[ConfigurationRuns]] = {}
    for group in groups:
        if group.config_hash:
            by_hash.setdefault(group.config_hash, []).append(group)
    found: dict[str, RunConfigManifest | None] = {}
    for config_hash, of_it in by_hash.items():
        found[config_hash] = None
        for group in sorted(of_it, key=lambda g: g.last, reverse=True)[:_TRIES]:
            row = RunRow(run_id=group.run_id, session_id=group.session_id, started_at=group.last)
            try:
                manifest = read_manifest(row, data_dir)
            except ManifestUnreadable:
                continue
            if manifest is not None:
                found[config_hash] = manifest
                break
    return found


def _units(runs: Sequence[_Run], version: Version) -> None:
    units: dict[tuple[str, str], Unit] = {}
    for run in runs:
        g = run.group
        failed = g.outcome in ("failed", "errored")
        version.runs += g.runs
        if g.fixture_definition and g.fixture_definition not in version.run_fixtures:
            version.run_fixtures.append(g.fixture_definition)
        version.failed_runs += g.runs if failed else 0
        version.first = min(filter(None, (version.first, g.first)))
        version.last = max(filter(None, (version.last, g.last)))
        if not g.uut_serial_number:
            version.units_unknown = True
            continue
        key = (g.uut_part_number or "", g.uut_serial_number)
        if key not in units or units[key].last < g.last:
            units[key] = Unit(
                part_number=key[0],
                serial_number=key[1],
                outcome=g.outcome or "",
                run_id=g.run_id,
                last=g.last,
            )
    version.units = sorted(units.values(), key=lambda u: u.last, reverse=True)


@contextmanager
def _project(root: Path) -> Iterator[None]:
    token = set_project_root(root)
    try:
        yield
    finally:
        reset_project_root(token)


def _section(kind: SectionKind, path: str | None, name: str) -> ConfigSection:
    stem = PurePosixPath(path).stem if path and kind != "project" else name
    return ConfigSection(kind=kind, name=stem, source="committed", path=path, content_hash="0" * 64)


def _on_disk(root: Path) -> CommitSnapshot:
    """The project folder as it is, where a commit's copy would be."""
    return CommitSnapshot(root=root, repository=root, sha="", prefix="")


def _model(
    kind: SectionKind, name: str, path: str | None, facts: RunFacts, root: Path
) -> BaseModel:
    """The settings a run with *facts* would use of the files as they are (pending texts
    included).

    Raises:
        ConfigError, ValueError, OSError, yaml.YAMLError: they do not load.
    """
    with _project(root):
        return section_at_commit(_on_disk(root), _section(kind, path, name), facts)


_UNLOADABLE = (ConfigError, ValueError, OSError, yaml.YAMLError)


def of_repository(
    groups: Sequence[ConfigurationRuns], remote: str | None
) -> list[ConfigurationRuns]:
    """The groups of runs of the repository at *remote*; a run that saved no address, and
    every run without a *remote*, is taken too."""
    if not remote:
        return list(groups)
    here = repository_address(remote)
    return [g for g in groups if not g.git_remote or repository_address(g.git_remote) == here]


def _mtime(path: Path) -> datetime | None:
    try:
        return datetime.fromtimestamp(path.stat().st_mtime, UTC)
    except OSError:
        return None


class _GitHistory(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    top: Path
    prefix: str
    head: str | None
    resolved: dict[str, str]
    graph: _Graph
    lineage: _Lineage
    states: dict[str, tuple[tuple[str, str], ...]]
    commits: _Commits


def _git_history(
    kind: SectionKind,
    top: Path,
    prefix: str,
    path: str,
    renames: Sequence[_Rename],
    candidates: dict[str, list[str]],
    links: set[str],
    head: str,
    commits: Sequence[str],
) -> _GitHistory:
    """The history of the file at *path* and of the runs' *commits* (short ids)."""
    short = sorted({c for c in commits if c and all(x in "0123456789abcdef" for x in c)})
    found = _ids(top, [f"{c}^{{commit}}" for c in short])
    resolved = {c: sha for c, sha in zip(short, found) if sha}
    graph = _graph(top, sorted({head, *resolved.values()}))
    lineage = _Lineage(graph, renames, path)
    states = _states(top, graph, lineage, candidates if kind in _WITH_BASE else {}, links)
    return _GitHistory(
        top=top,
        prefix=prefix,
        head=head,
        resolved=resolved,
        graph=graph,
        lineage=lineage,
        states=states,
        commits=_version_commits(graph, states),
    )


def _disk_state(top: Path, chain: Sequence[Path]) -> tuple[tuple[str, str], ...]:
    """``(path, git id)`` of each file as it is on disk, as a commit would store it."""
    root = top.resolve()
    paths = [f.resolve() for f in chain]
    if not paths or not all(p.is_relative_to(root) and p.is_file() for p in paths):
        return ()
    named = [p.relative_to(root).as_posix() for p in paths]
    out = _git("hash-object", "--stdin-paths", cwd=top, stdin="\n".join(named) + "\n")
    return tuple(zip(named, out.split()))


def _unreadable(exc: Exception, path: str, root: Path) -> str:
    """Which file could not be read, in words that hold no content of it."""
    file = getattr(exc, "file", None) or root / path
    named = Path(file).resolve()
    shown = named.relative_to(root).as_posix() if named.is_relative_to(root) else named.name
    if isinstance(exc, ConfigError) and exc.field == "base" and "not found" in exc.problem:
        return f"{shown}: {exc.problem}"
    return f"{shown} can't be read"


def _chain(kind: SectionKind, name: str, path: str, root: Path) -> list[Path]:
    """The files the definition on disk is built from."""
    if kind in _WITH_BASE:
        found = store.merged_definition_files(kind, name, project_root=root)
        if found.chain:
            return [Path(found.relative_to) / f.path for f in found.chain]
    return [root / path]


def load_history(kind: SectionKind, name: str, *, project_dir: Path, data_dir: Path) -> History:
    """The versions of the definition *name* of *kind* in the project at *project_dir*, with
    the runs saved in *data_dir*. ``project`` is ``testerkit.yaml``, whatever *name* says."""
    root = project_dir.resolve()
    now = _current_file(kind, name, root)
    history = History(kind=kind, name=name, path=now.path)
    repository = locate_repository(root)
    path = now.real or ("testerkit.yaml" if kind == "project" else f"{_FOLDERS[kind]}/{name}.yaml")
    if (now.exists and now.path is None) or PurePosixPath(path).is_absolute():
        history.git = "outside"
    elif repository is None:
        inside = any((folder / ".git").exists() for folder in (root, *root.parents))
        history.git = "no_answer" if inside else "no_git"
    else:
        # A submodule has its own history, which the commits of the runs are not in.
        folder = (root / path).parent
        holder = locate_repository(folder) if folder.is_dir() else None
        history.git = "found"
        if holder is not None and holder[0].resolve() != repository[0].resolve():
            history.git = "submodule"

    project, remote = get_project_name(root), get_git_remote(root)
    query_kind = None if kind in ("instrument", "project") else kind
    git: _GitHistory | None = None
    with RunsQuery(_data_dir=data_dir) as runs:
        history.indexing = not runs.index_built()

        def ask(*ids: str) -> list[ConfigurationRuns]:
            found = runs.configuration_runs(project=project, kind=query_kind, definitions=ids)
            return of_repository(found, remote)

        if history.git == "found" and repository is not None:
            top, prefix = repository
            try:
                head = _ids(top, ["HEAD^{commit}"])[0]
                folder = f"{prefix}{_FOLDERS[kind]}" if kind in _FOLDERS else ""
                renames = _renames(top, [head], folder) if folder and head else []
                named, links = _candidates(top, [head], folder) if folder and head else ({}, set())
                path = prefix + path
                if not now.exists:  # a deleted file may have been in a folder of its own
                    path = next(iter(named.get(name, [])), path)
                stems = [PurePosixPath(s.old).stem for s in _steps(renames, path)]
                groups = ask(name, *(n for n in stems if n != name and query_kind))
                commits = [(g.git_commit or "").removesuffix("-dirty") for g in groups]
                if head is None:
                    history.git = "no_commit"
                else:
                    git = _git_history(
                        kind, top, prefix, path, renames, named, links, head, commits
                    )
                    history.links = bool(links)
            except GitUnavailable:
                history.git, git = "no_answer", None
                groups = ask(name)
            path = path.removeprefix(prefix)
        else:
            groups = ask(name)

    manifests = _manifests(groups, data_dir)
    prefix = git.prefix if git else ""
    paths = [p.removeprefix(prefix) for p in git.lineage.paths] if git else [path]
    used: list[_Run] = []
    for group in groups:
        manifest = manifests.get(group.config_hash or "")
        if manifest is None:
            history.unsaved_runs += group.runs
            continue
        for section in manifest.sections:
            if section.kind != kind or section.source == "inline" or section.path is None:
                continue
            outside = history.git == "outside" and PurePosixPath(section.path).is_absolute()
            gone = not now.exists and PurePosixPath(section.path).stem == name
            if (
                kind == "project"
                or section.path in paths
                or gone
                or (outside and section.name == name)
            ):
                used.append(_Run(group=group, section=section, manifest=manifest))

    committed: dict[str, list[_Run]] = {}
    saved: dict[tuple[str, str, str], list[_Run]] = {}
    for run in used:
        sha = git.resolved.get(run.commit) if git else None
        if git and sha:
            expected = git.lineage.at(sha).removeprefix(prefix)
            if kind != "project" and run.section.path != expected:
                continue
            if run.section.path == path and git.lineage.reused(sha):
                continue
        version = git.commits.version.get(sha) if git and sha else None
        if run.section.source == "committed" and version is not None:
            committed.setdefault(version, []).append(run)
        else:
            missing = run.commit if git and run.commit and not sha else ""
            key = (run.section.content_hash, missing, run.facts(kind).model_dump_json())
            saved.setdefault(key, []).append(run)

    history.versions = _commit_versions(history, git, now)
    _Placing(history, git, now, root, data_dir).place(committed, saved)
    if git is None:
        for at, version in enumerate(history.versions[:-1]):
            version.previous = history.versions[at + 1].key
    return history


def _commit_versions(history: History, git: _GitHistory | None, now: _File) -> list[Version]:
    """A version for each commit that changed the definition, newest first."""
    if git is None:
        return []
    lineage = git.lineage
    shas = [c for c, v in git.commits.version.items() if v == c]
    if now.exists:  # a path used again: what had it before is another definition
        shas = [
            c for c in shas
            if lineage.at(c) != lineage.path or not (lineage.reused(c) or c in lineage.away)
        ]  # fmt: skip
    infos = _commit_infos(git.top, shas)
    cut = shallow_cuts(git.top)
    history.history_cut = any(c in cut for c in shas)
    position = {c: at for at, c in enumerate(git.graph.order)}
    found = []
    for sha in shas:
        state = git.states.get(sha, ())
        before = git.commits.previous.get(sha)
        version = Version(
            key=sha,
            source="commit",
            removed=sha in git.commits.removals,
            # A cut history does not say which commit made the file what it is.
            commit=None if sha in cut else infos[sha],
            sha=sha,
            path=state[0][0].removeprefix(git.prefix) if state else None,
            files=list(state),
            previous=before if before in shas else None,
        )
        found.append(((position[sha], infos[sha].date), version))
    return [v for _, v in sorted(found, key=lambda pair: pair[0], reverse=True)]


class _Contents:
    """The settings of versions, each read once for each set of facts."""

    def __init__(self, history: History, root: Path, data_dir: Path, top: Path | None) -> None:
        self.history = history
        self.root = root
        self.data_dir = data_dir
        self.top = top
        self._read: dict[tuple[str, str], tuple[str, str] | None] = {}
        self._blobs: dict[str, bytes] = {}
        self._prints: dict[tuple[str, str], str | None] = {}

    def of(self, version: Version, facts: RunFacts) -> tuple[str, str] | None:
        """The version's saved text and that text without unstated defaults; ``None`` when
        it cannot be read."""
        key = (version.key, facts.model_dump_json())
        if key not in self._read:
            self._read[key] = self._load(version, facts)
        return self._read[key]

    def fingerprint(self, version: Version, facts: RunFacts) -> str | None:
        # Every group no file matches asks each commit: worked out once.
        key = (version.key, facts.model_dump_json())
        if key not in self._prints:
            content = self.of(version, facts)
            self._prints[key] = (
                settings_fingerprint(self.history.kind, content[0]) if content else None
            )
        return self._prints[key]

    def _commit_blobs(self, top: Path, version: Version) -> list[bytes]:
        """The version's files; the first call reads those of every commit with one process."""
        if any(oid not in self._blobs for _, oid in version.files):
            listed = (*self.history.versions, version)
            oids = list(
                dict.fromkeys(o for v in listed for _, o in v.files if o not in self._blobs)
            )
            self._blobs.update(zip(oids, read_blobs(top, oids)))
        return [self._blobs[oid] for _, oid in version.files]

    def _load(self, version: Version, facts: RunFacts) -> tuple[str, str] | None:
        kind, name = self.history.kind, self.history.name
        try:
            if version.source == "saved":
                digest = version.content_hash or ""
                text = section_path(digest, self.data_dir).read_text(encoding="utf-8")
                return (text, text) if isinstance(json.loads(text), dict) else None
            if version.removed or version.path is None:
                return None
            # Links are followed only in a copy of the whole commit.
            if version.source == "commit" and self.history.links:
                with commit_snapshot(
                    self.root, version.sha or "", dirty=False, paths=[version.path]
                ) as snapshot:
                    with _project(snapshot.root):
                        section = _section(kind, version.path, name)
                        content = section_in_snapshot(snapshot, section, facts)
                        return section_text(content), stated_text(snapshot, kind, content)
            # A commit's files stand in for those on disk; the others are as they are now.
            texts: dict[Path, str | None] = {}
            if version.source == "commit" and self.top is not None:
                blobs = self._commit_blobs(self.top, version)
                for (path, _), data in zip(version.files, blobs):
                    texts[self.top / path] = store.definition_text(data, self.top / path)
            with store.pending_texts(texts):
                content = _model(kind, name, version.path, facts, self.root)
                return section_text(content), stated_text(_on_disk(self.root), kind, content)
        except (*_UNLOADABLE, CommitNotFound, GitUnavailable) as exc:
            if version.source == "file":
                self.history.unreadable = _unreadable(exc, version.path or "", self.root)
            return None


class _Placing:
    """Gives each run's saved settings the row whose file holds them, and marks Current."""

    def __init__(
        self,
        history: History,
        git: _GitHistory | None,
        now: _File,
        root: Path,
        data_dir: Path,
    ) -> None:
        self.history = history
        self.git = git
        self.path = now.path
        self.root = root
        self.commits = [v for v in history.versions if not v.removed]
        self.contents = _Contents(history, root, data_dir, git.top if git else None)
        self.file = Version(key="file", source="file", current=True, path=now.path)

    def current_commit(self) -> Version | None:
        """The newest commit whose file is the one on disk: the same files, else the same
        settings with no hidden value among them. A setting that was put back is marked at
        the newer of the two."""
        git, path = self.git, self.path
        if path is None:
            return None
        # The file is compared whole: a fixture's later sites count too.
        whole = RunFacts(site_index=_WHOLE_FIXTURE if self.history.kind == "fixture" else 0)
        disk = self.contents.fingerprint(self.file, whole)
        if git is None or disk is None:
            return None
        try:
            chain = _chain(self.history.kind, self.history.name, path, self.root)
            state = _disk_state(git.top, chain)
        except _UNLOADABLE as exc:
            self.history.unreadable = _unreadable(exc, path, self.root)
            return None
        same = next((v for v in self.commits if tuple(v.files) == state), None)
        if same or any(mark in disk for mark in _REDACTED):
            return same
        return next((v for v in self.commits if self.contents.fingerprint(v, whole) == disk), None)

    def place(
        self,
        committed: dict[str, list[_Run]],
        saved: dict[tuple[str, str, str], list[_Run]],
    ) -> None:
        history, contents = self.history, self.contents
        current = self.current_commit()
        # Without a commit that is Current, the file on disk is a row of its own.
        readable = self.path and contents.fingerprint(self.file, RunFacts()) is not None
        first = [current] if current else [self.file] if readable else []
        here: list[_Run] = []
        left: dict[tuple[str, str], list[_Run]] = {}
        for (content_hash, missing, _), runs in saved.items():
            facts = runs[0].facts(history.kind)
            stored = Version(key=content_hash, source="saved", content_hash=content_hash)
            settings = contents.fingerprint(stored, RunFacts())
            row = settings and next(
                (v for v in (*first, *self.commits) if contents.fingerprint(v, facts) == settings),
                None,
            )
            if not row:
                left.setdefault((content_hash, missing), []).extend(runs)
                continue
            row.hidden = row.hidden or any(mark in (settings or "") for mark in _REDACTED)
            if row is self.file:
                here.extend(runs)
            else:
                committed.setdefault(row.key, []).extend(runs)
                row.uncommitted_runs += sum(
                    r.group.runs for r in runs if r.section.source == "modified"
                )
        for version in history.versions:
            _units(committed.get(version.key, []), version)
        if current is not None:
            current.current = True
        self._insert(left)
        if current is not None or not readable:
            return
        row = self.file
        if self.git:
            row.sha = self.git.head
            row.previous = self.git.commits.version.get(self.git.head or "")
        row.changed_on_disk = _mtime(self.root / (self.path or ""))
        _units(here, row)
        history.versions.insert(0, row)

    def _insert(self, left: dict[tuple[str, str], list[_Run]]) -> None:
        """A row for each saved content no file holds, after the commit it is on top of."""
        history, git, kind = self.history, self.git, self.history.kind
        position = {c: at for at, c in enumerate(git.graph.order)} if git else {}
        dated = [(v.commit.date, position[v.key]) for v in history.versions if v.commit]
        keyed: list[tuple[tuple[float, datetime], Version]] = [
            ((position.get(v.key, 0), v.commit.date if v.commit else _EARLIEST), v)
            for v in history.versions
        ]
        for (content_hash, missing), runs in left.items():
            newest = max(runs, key=lambda r: r.group.last)
            facts = [r.facts(kind) for r in runs]
            sha = git.resolved.get(newest.commit) if git else None
            base = git.commits.version.get(sha) if git and sha else None
            version = Version(
                key=f"saved-{content_hash[:16]}{missing and '-' + missing}",
                source="saved",
                applied=_applied(kind, facts),
                sha=sha,
                missing_commit=missing or None,
                path=newest.section.path,
                content_hash=content_hash,
                # A run that applied something speaks for the row, else the newest.
                facts=next((f for f in facts if f != RunFacts()), newest.facts(kind)),
                previous=base,
            )
            _units(runs, version)
            first = version.first or newest.group.first
            if base is not None and base in position:
                place = position[base] + 0.5
            else:
                # Without a commit it is on top of, it stands by the day it was first used.
                place = max((at for date, at in dated if date <= first), default=-1) + 0.25
            keyed.append(((place if git else 0, first), version))
        history.versions = [v for _, v in sorted(keyed, key=lambda pair: pair[0], reverse=True)]


def describe_versions(
    history: History, keys: Sequence[str], *, project_dir: Path, data_dir: Path
) -> dict[str, Detail]:
    """What each of the versions *keys* holds, against the version before it."""
    root = project_dir.resolve()
    repository = locate_repository(root)
    contents = _Contents(history, root, data_dir, repository[0] if repository else None)
    found = {}
    for key in keys:
        version = history.version(key)
        if version is None or version.removed:
            continue
        detail = found[key] = Detail()
        before = history.version(version.previous or "")
        # A commit against a commit is file against file; else both as the runs had them.
        facts = version.facts
        files = version.source != "saved" and (before is None or before.source != "saved")
        if files and history.kind == "fixture":
            facts = RunFacts(site_index=_WHOLE_FIXTURE)
        content = contents.of(version, facts)
        if content is None:
            detail.problem = "content_missing" if version.source == "saved" else "unreadable"
            continue
        if before is not None and not before.removed:
            earlier = contents.of(before, facts)
            if earlier is not None:
                detail.compared = True
                detail.changes, detail.hidden = setting_changes(earlier[0], content[0], earlier[1])
                continue
            detail.problem = "previous_unreadable"
        detail.settings = saved_settings(history.kind, content[0])
    return found


def _masked(text: str, path: Path) -> VersionText:
    """A file's text: not shown when a setting is a password or token, and with the user and
    password of an address in a comment hidden."""
    try:
        content = store.parse_definition_text(text, path)
    except ConfigError:
        return VersionText(why_not="This version cannot be read by this release")
    if redact_section(content) != content:
        return VersionText(why_not="Not shown: the file holds a password or token")
    return VersionText(text=redact_section(text))


def _file_at(version: Version, project_dir: Path) -> str | None:
    """The text of a commit version's own file."""
    repository = locate_repository(project_dir)
    if repository is None or not version.files or version.path is None:
        return None
    try:
        [data] = read_blobs(repository[0], [version.files[0][1]])
        return store.definition_text(data, project_dir / version.path)
    except (ConfigError, GitUnavailable):
        return None


def _written(history: History, version: Version, data_dir: Path) -> str | None:
    """YAML written from what a run saved."""
    try:
        text = section_path(version.content_hash or "", data_dir).read_text(encoding="utf-8")
        return store.authoring_dump(model_of(history.kind, text, history.name))
    except (ConfigError, ValueError, OSError):
        return None


def version_text(history: History, key: str, *, project_dir: Path, data_dir: Path) -> VersionText:
    """The YAML of a version: the file as git or the disk has it, or written from what a run
    saved."""
    version = history.version(key)
    if version is None or version.removed:
        return VersionText(why_not="This commit removed the file")
    root = project_dir.resolve()
    if version.source == "saved":
        written = _written(history, version, data_dir)
        if written is None:
            return VersionText(why_not="The run's saved settings cannot be read")
        return VersionText(text=written, written=True)
    path = root / (version.path or "")
    if version.source == "file":
        try:
            data = store.read_definition_bytes(path)
            text = store.definition_text(data or b"", path)
        except (ConfigError, OSError):
            return VersionText(why_not="The file cannot be read")
        return _masked(text, path)
    text = _file_at(version, root)
    if text is None:
        return VersionText(why_not="This version cannot be read by this release")
    return _masked(text, path)


def reusable_text(history: History, key: str, *, project_dir: Path, data_dir: Path) -> VersionText:
    """The text to fill the editor with for "Use this version", or why it is not offered."""
    version = history.version(key)
    root = project_dir.resolve()
    if version is None or version.current or version.removed or history.path is None:
        return VersionText()
    target = root / history.path
    if version.source == "saved":
        return _reusable_saved(history, version, root, data_dir)
    text = _file_at(version, root)
    repository = locate_repository(root)
    contents = _Contents(history, root, data_dir, repository[0] if repository else None)
    if text is None or contents.of(version, RunFacts()) is None:
        return VersionText(why_not="This version cannot be read by this release")
    if repository is not None and len(version.files) > 1:
        top = repository[0]
        bases = version.files[1:]
        on_disk = _disk_state(top, [top / path for path, _ in bases])
        if [oid for _, oid in on_disk] != [oid for _, oid in bases]:
            return VersionText(why_not="Its base file has changed since")
    try:
        stated = store.parse_definition_text(text, target)
    except ConfigError:
        return VersionText(why_not="This version cannot be read by this release")
    if stated.get("id", history.name) != history.name and history.kind != "project":
        return VersionText(why_not="It names the file it had then")
    return VersionText(text=text)


def _not_the_file(history: History, version: Version) -> str:
    """Why what a run saved of this kind may hold more, or less, than the file did."""
    kind = history.kind
    applied = _applied(kind, [version.facts]).removeprefix("with ")
    if kind == "project":
        return "The run saved testerkit.yaml with its phase applied"
    if kind == "fixture":
        if version.facts.fixture_serial_number:
            return f"Includes the values of asset {version.facts.fixture_serial_number}"
        if version.facts.site_index:
            return "The run saved one site of this fixture"
        return "The run does not say whether this fixture has sites"
    if kind == "station" and (applied or version.run_fixtures):
        return f"Includes the values of {applied or 'a fixture'}"
    return ""


def _reusable_saved(history: History, version: Version, root: Path, data_dir: Path) -> VersionText:
    """A version only a run has can be written to the file when the run applied nothing to the
    file it used, and the file then loads with the settings the run saved."""
    kind, path = history.kind, history.path or ""
    target = root / path
    if why_not := _not_the_file(history, version):
        return VersionText(why_not=why_not)
    try:
        saved = section_path(version.content_hash or "", data_dir).read_text(encoding="utf-8")
    except OSError:
        return VersionText(why_not="The run's saved settings cannot be read")
    if any(mark in saved for mark in _REDACTED):
        return VersionText(why_not="A password or token is hidden in it")
    try:
        current = store.read_definition_bytes(target) or b""
        now = store.parse_definition_text(store.definition_text(current, target), target)
    except (ConfigError, OSError):
        now = {}
    if now.get("base"):
        return VersionText(why_not="The run saved it merged with its base file")
    text = _written(history, version, data_dir)
    if text is None:
        return VersionText(why_not="This version cannot be read by this release")
    try:
        with store.pending_texts({target: text}):
            loaded = _model(
                kind,
                history.name,
                posixpath.normpath(path),
                RunFacts(phase=version.facts.phase),
                root,
            )
    except _UNLOADABLE:
        return VersionText(why_not="The file written from it does not load")
    written = settings_fingerprint(kind, section_text(loaded))
    if written != settings_fingerprint(kind, saved):
        return VersionText(why_not="It cannot be written back exactly")
    return VersionText(text=text, written=True)
