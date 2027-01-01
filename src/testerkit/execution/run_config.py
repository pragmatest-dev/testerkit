"""The configuration a run used, runner-neutral: collect the files, write them beside the run.

A runner adapter (the pytest plugin) decides *which* files a run used; this module puts
their texts into one ``run_config.yaml`` (a map of project path to the file's text, exactly
as written) and writes it through the file store. The list of the run's installed packages
is written the same way.
"""

from __future__ import annotations

import hashlib
import os
from collections.abc import Iterable
from pathlib import Path, PurePosixPath, PureWindowsPath
from uuid import UUID

from testerkit.config_errors import ConfigError
from testerkit.data.files import write_run_file
from testerkit.environment import PackageList, installed_packages
from testerkit.execution.inline import INLINE_FOLDER, INLINE_NAME
from testerkit.models.run_config import SectionKind
from testerkit.models.test_config import FixtureDefinition
from testerkit.store import dump_file_map

# The file-store name, and ``kind`` attribute, of the saved configuration (``run_config.yaml``).
RUN_CONFIG_NAME = "run_config"

# The file-store name, and ``kind`` attribute, of the package list (``packages.json``).
PACKAGES_NAME = "packages"

# The folder, inside a kind folder of ``run_config.yaml``, of files from outside the project.
# Reserved: no definition of the project may lie in a folder of this name.
OUTSIDE_FOLDER = "_outside"


def fixture_at_site(fixture: FixtureDefinition, site_index: int) -> FixtureDefinition:
    """The fixture as one site uses it: that site's connections as the flat ``connections``."""
    if site_index >= len(fixture.sites):
        return fixture
    return fixture.model_copy(
        update={
            "connections": fixture.site_connections(site_index),
            "sites": [],
            "uut_resource_name": fixture.site_uut_resource_name(site_index),
        }
    )


def project_key(file: Path, project_dir: Path, kind: SectionKind | None = None) -> str:
    """The path a file is saved under in ``run_config.yaml``: from the project folder, as the
    project names it (a link keeps its own path). A file outside the project is saved under
    its kind, as ``<kind folder>/_outside/<file name>``; where it was is saved nowhere.

    Raises:
        ValueError: the file is outside the project and *kind* is not given.
    """
    named, root = Path(os.path.abspath(file)), Path(os.path.abspath(project_dir))
    if named.is_relative_to(root):
        return named.relative_to(root).as_posix()
    resolved, root = file.resolve(), project_dir.resolve()
    if resolved.is_relative_to(root):
        return resolved.relative_to(root).as_posix()
    if kind is None:
        raise ValueError(f"{file} is outside the project: its kind is needed")
    return f"{kind}s/{OUTSIDE_FOLDER}/{file.name}"


def key_place(key: str, root: Path) -> Path:
    """Where the file saved under *key* lies in a project rebuilt in *root*.

    Raises:
        ValueError: the key would leave *root*.
    """
    path = PurePosixPath(key)
    if ".." in path.parts or path.is_absolute() or PureWindowsPath(key).drive:
        raise ValueError(f"not a saved file path: {key!r}")
    return root.joinpath(*path.parts)


def inline_key(kind: SectionKind) -> str:
    """The path an inline sequence or profile is saved under."""
    return f"{kind}s/{INLINE_FOLDER}/{INLINE_NAME}.yaml"


class RunConfigNotSaved(ConfigError):
    """A file the run used cannot go into its ``run_config.yaml``, so the run does not start."""


def file_text(file: Path) -> str:
    """A file's text exactly as written, line ends included.

    Raises:
        RunConfigNotSaved: the file is not UTF-8.
    """
    try:
        return file.read_bytes().decode("utf-8")
    except UnicodeDecodeError as exc:
        raise RunConfigNotSaved(
            file=file, problem=f"the file is not UTF-8: {exc}", fix="save it as UTF-8"
        ) from exc


def config_files(
    files: Iterable[Path], project_dir: Path, kind: SectionKind | None = None
) -> dict[str, str]:
    """Each file's text by the path it is saved under; *kind* names the folder of a file
    outside the project.

    Raises:
        RunConfigNotSaved: two files outside the project have the same kind and file name,
            or a file is not UTF-8.
    """
    saved: dict[str, Path] = {}
    for file in files:
        key = project_key(file, project_dir, kind)
        other = saved.setdefault(key, file)
        if other.resolve() != file.resolve():
            raise RunConfigNotSaved(
                file=file,
                problem=(
                    f"the run cannot save its configuration: {other} and {file} are both "
                    f"outside the project and would both be saved as {key}"
                ),
                fix="rename one of the two files, or move it into the project",
            )
    return {key: file_text(file) for key, file in saved.items()}


class _RunConfigText:
    """The text of ``run_config.yaml`` as the file store writes it, byte for byte."""

    testerkit_extension = ".yaml"
    testerkit_mime = "application/yaml"

    def __init__(self, text: str) -> None:
        self.text = text

    def testerkit_serialize(self, dest: Path) -> Path:
        dest.write_bytes(self.text.encode("utf-8"))
        return dest


def config_hash(files: dict[str, str]) -> str:
    """SHA-256 over each file's path and text, independent of how ``run_config.yaml`` is written.

    The files are taken sorted by path; for each, the path and then the text (CRLF counted
    as LF) as UTF-8, each after its byte length as 8 big-endian bytes.
    """
    digest = hashlib.sha256()
    for path, text in sorted(files.items()):
        for part in (path, text.replace("\r\n", "\n")):
            data = part.encode("utf-8")
            digest.update(len(data).to_bytes(8, "big"))
            digest.update(data)
    return digest.hexdigest()


def write_run_config(
    files: dict[str, str], *, run_id: UUID, session_id: UUID, data_dir: Path | None = None
) -> str:
    """Write ``run_config.yaml`` as a run file beside the run; return its URI."""
    return write_run_file(
        RUN_CONFIG_NAME,
        _RunConfigText(dump_file_map(files)),
        run_id=run_id,
        session_id=session_id,
        data_dir=data_dir,
        attributes={"kind": RUN_CONFIG_NAME, "config_hash": config_hash(files)},
    )


def write_package_list(*, run_id: UUID, session_id: UUID, data_dir: Path | None = None) -> str:
    """Write the installed packages as a run file (``packages.json``); return its URI."""
    return write_run_file(
        PACKAGES_NAME,
        PackageList(packages=installed_packages()),
        run_id=run_id,
        session_id=session_id,
        data_dir=data_dir,
        attributes={"kind": PACKAGES_NAME},
    )
