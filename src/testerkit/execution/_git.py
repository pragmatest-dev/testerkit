"""Git introspection helpers for code traceability.

All git traceability logic is consolidated here. Callers pass a ``cwd``
to control which repository is inspected (defaults to process cwd).
"""

from __future__ import annotations

import logging
import os
import re
import subprocess
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from testerkit.models.names_and_units import project_folder
from testerkit.store import load_project_config

logger = logging.getLogger(__name__)


GIT_TIMEOUT_SECONDS = 5


def _run_git(
    *args: str,
    cwd: Path | str | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run a git command, optionally in a specific directory.

    ``GIT_*`` variables are not passed on: under a git hook or a CI step they name another
    repository than the one at *cwd*.

    ``--no-optional-locks``: ``git status`` otherwise takes ``index.lock`` to save what it
    learned. Killed while it holds it (with the run, or by the timeout here), it leaves the
    file, and the user's next ``git commit`` refuses to work.
    """
    return subprocess.run(
        ["git", "--no-optional-locks", *args],
        capture_output=True,
        text=True,
        timeout=GIT_TIMEOUT_SECONDS,
        cwd=cwd,
        env=_git_env(),
    )


def git_output(*args: str, cwd: Path, stdin: bytes | None = None) -> bytes | None:
    """The bytes git printed, ``None`` when it failed, timed out or is not installed.

    Paths are taken literally (no pathspec patterns) and ``GIT_*`` is not passed on, as in
    :func:`_run_git`.
    """
    try:
        done = subprocess.run(
            ["git", "--no-optional-locks", "--literal-pathspecs", *args],
            input=stdin,
            capture_output=True,
            timeout=GIT_TIMEOUT_SECONDS,
            cwd=cwd,
            env=_git_env(),
        )
    except (subprocess.TimeoutExpired, FileNotFoundError, NotADirectoryError):
        return None
    return done.stdout if done.returncode == 0 else None


def _git_env() -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}


@dataclass(frozen=True, slots=True)
class GitInfo:
    """Resolved git traceability fields."""

    commit: str | None = None
    branch: str | None = None
    remote: str | None = None


def get_git_info(cwd: Path | str | None = None) -> GitInfo:
    """Resolve all git traceability fields for the given directory.

    Single entry point that runs all three git queries. Returns a
    ``GitInfo`` with ``None`` for any field that can't be determined.

    Args:
        cwd: Directory inside the git repo to inspect.  Defaults to
            the process working directory.
    """
    return GitInfo(
        commit=get_git_commit(cwd),
        branch=get_git_branch(cwd),
        remote=get_git_remote(cwd),
    )


def is_git_tracked(file: Path) -> bool:
    """Whether git tracks *file*; ``False`` when git or the repository is not there."""
    try:
        listed = _run_git("ls-files", "--error-unmatch", "--", file.name, cwd=file.parent)
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return False
    return listed.returncode == 0


def get_git_commit(cwd: Path | str | None = None) -> str | None:
    """Get current git commit hash with dirty flag.

    Returns a 12-char short hash, suffixed with ``-dirty`` if the working
    tree has uncommitted changes.  Returns ``None`` if not in a git repo.

    Args:
        cwd: Directory inside the git repo to inspect.  Defaults to the
            process working directory.
    """
    try:
        result = _run_git("rev-parse", "HEAD", cwd=cwd)
        if result.returncode != 0:
            return None
        sha = result.stdout.strip()[:12]

        return f"{sha}-dirty" if commit_problems(cwd) else sha
    except (subprocess.TimeoutExpired, FileNotFoundError):
        pass
    return None


def get_git_branch(cwd: Path | str | None = None) -> str | None:
    """Get current git branch name, or None if detached/not in a repo.

    Args:
        cwd: Directory inside the git repo to inspect.  Defaults to the
            process working directory.
    """
    try:
        result = _run_git("rev-parse", "--abbrev-ref", "HEAD", cwd=cwd)
        if result.returncode == 0:
            branch = result.stdout.strip()
            # "HEAD" means detached HEAD — not useful as a branch name
            return branch if branch != "HEAD" else None
    except (subprocess.TimeoutExpired, FileNotFoundError):
        pass
    return None


def get_git_remote(cwd: Path | str | None = None) -> str | None:
    """Get the URL of the ``origin`` remote, or None if not configured.

    Args:
        cwd: Directory inside the git repo to inspect.  Defaults to the
            process working directory.
    """
    try:
        result = _run_git("remote", "get-url", "origin", cwd=cwd)
        if result.returncode == 0:
            return result.stdout.strip()
    except (subprocess.TimeoutExpired, FileNotFoundError):
        pass
    return None


def repository_address(url: str) -> str:
    """A remote's host and path, the same for its SSH and HTTPS form: no user name or
    password, no ``.git``, no trailing slash."""
    text = url.strip()
    if "://" in text:
        try:
            parts = urlsplit(text)
        except ValueError:  # not an address: it equals only itself
            return text
        host, path = parts.hostname or "", parts.path
    else:
        match = re.match(r"^(?:[^/@]+@)?([^/:]{2,}):/*(.*)$", text)  # ``user@host:path``
        host, path = (match[1].lower(), "/" + match[2]) if match else ("", text)
    return host + path.rstrip("/").removesuffix(".git")


def _git_repo_root(cwd: Path | str | None = None) -> Path | None:
    """Return the git repo root directory, or None if not in a repo."""
    try:
        result = _run_git("rev-parse", "--show-toplevel", cwd=cwd)
        if result.returncode == 0:
            return Path(result.stdout.strip())
    except (subprocess.TimeoutExpired, FileNotFoundError):
        pass
    return None


def _remote_leaf_name(remote_url: str) -> str | None:
    """Extract the repository name from a git remote URL.

    Handles HTTPS (``https://github.com/org/repo.git``) and SSH
    (``git@github.com:org/repo.git``) URLs.
    """
    from posixpath import basename

    name = basename(remote_url.rstrip("/"))
    if name.endswith(".git"):
        name = name[:-4]
    return name or None


def get_project_name(cwd: Path | str | None = None) -> str:
    """Resolve a human-readable project name.

    Resolution chain (first non-None wins):
    1. ``testerkit.yaml`` → ``name`` field
    2. Git remote leaf name (e.g. ``github.com/org/board_a.git`` → ``board_a``)
    3. Git repo root folder name
    4. CWD folder name
    """
    resolved_cwd = Path(cwd) if cwd is not None else project_folder() or Path.cwd()

    try:
        config = load_project_config(resolved_cwd)
        if config.name != "testerkit":
            return config.name
    except Exception:
        logger.debug("Could not read testerkit.yaml for project name", exc_info=True)

    remote = get_git_remote(cwd)
    if remote:
        leaf = _remote_leaf_name(remote)
        if leaf:
            return leaf

    root = _git_repo_root(cwd)
    if root:
        return root.name

    return resolved_cwd.name


def commit_problems(cwd: Path | str | None = None, loaded_files: Iterable[Path] = ()) -> list[str]:
    """Why the code of the repository at *cwd* is not committed; empty when it is.

    Committed means: no file git tracks differs in content from ``HEAD``, none is marked for git
    to ignore its changes, and every file in *loaded_files* that lies inside the repository is
    tracked and is not a link to a file outside it. Files nothing loaded (notes, exports,
    caches, virtual environments) do not matter. No git, or no commit yet, means not committed.

    Args:
        cwd: Directory inside the git repo to inspect. Defaults to the process working
            directory.
        loaded_files: The files a run loaded; those outside the repository are ignored.
    """
    try:
        top = _run_git("rev-parse", "--show-toplevel", cwd=cwd)
        if top.returncode != 0 or _run_git("rev-parse", "HEAD", cwd=cwd).returncode != 0:
            return ["not in a git repository with a commit"]
        root = Path(top.stdout.strip()).resolve()
        status = _run_git(
            "-c",
            "core.filemode=false",
            "status",
            "--porcelain",
            "-z",
            "--no-renames",
            "--untracked-files=no",
            "--ignore-submodules=untracked",
            cwd=root,
        )
        # -v marks a file git was told not to look at: "S" skip-worktree, a lower-case
        # letter assume-unchanged.
        listed = _run_git("ls-files", "-v", "-z", "--recurse-submodules", cwd=root)
        if status.returncode != 0 or listed.returncode != 0:
            return ["git could not read the repository"]
    except subprocess.TimeoutExpired:
        return [f"git did not answer within {GIT_TIMEOUT_SECONDS} s (timed out)"]
    except FileNotFoundError:
        return ["git is not available"]
    problems = [f"{entry[3:]} is changed" for entry in status.stdout.split("\0") if entry]
    tracked: set[Path] = set()
    for entry in filter(None, listed.stdout.split("\0")):
        tag, name = entry[0], entry[2:]
        tracked.add(root / name)
        # A file a sparse checkout left out is not there to have changed.
        if (tag == "S" or tag.islower()) and (root / name).exists():
            problems.append(f"{name} is marked for git to ignore its changes")
    for file in sorted({Path(os.path.abspath(f)) for f in loaded_files}):
        target = file.resolve()
        if target.is_relative_to(root):
            if target not in tracked and target.is_file():
                problems.append(f"{target.relative_to(root).as_posix()} is not tracked by git")
        elif (inside := next((p for p in file.parents if p.resolve() == root), None)) is not None:
            name = file.relative_to(inside).as_posix()
            problems.append(f"{name} is a link to a file outside the repository")
    return problems


def is_git_clean(cwd: Path | str | None = None) -> bool:
    """Whether the code at *cwd* is committed (:func:`commit_problems` finds nothing)."""
    return not commit_problems(cwd)


def file_source_kinds(files: Sequence[Path]) -> dict[Path, str]:
    """Whether each config file's content is the one committed at ``HEAD``.

    ``committed``: the file's git blob hash equals the blob at ``HEAD``. ``modified``: it
    differs, or the file is not in git (untracked, or no commit yet). ``unknown``: git is
    unavailable or the file is not inside a repository. Each file is looked up from its own
    folder, so in the repository that holds it: a submodule's files are not in the project's.
    """
    return {file: _file_source_kind(file) for file in files}


def _file_source_kind(file: Path) -> str:
    resolved = file.resolve()
    cwd, spec = resolved.parent, resolved.name
    try:
        if _run_git("rev-parse", "--git-dir", cwd=cwd).returncode != 0:
            return "unknown"
        working = _run_git("hash-object", "--", spec, cwd=cwd)
        if working.returncode != 0:
            return "unknown"
        head = _run_git("rev-parse", f"HEAD:./{spec}", cwd=cwd)
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return "unknown"
    if head.returncode == 0 and head.stdout.strip() == working.stdout.strip():
        return "committed"
    return "modified"
