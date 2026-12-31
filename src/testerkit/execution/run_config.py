"""The configuration a run used, runner-neutral: collect the files, write them beside the run.

A runner adapter (the pytest plugin) decides *which* files a run used; this module puts
their texts into one ``run_config.yaml`` (a map of project path to the file's text, exactly
as written) and writes it through the file store. The list of the run's installed packages
is written the same way.
"""

from __future__ import annotations

import os
from collections.abc import Iterable
from pathlib import Path, PurePosixPath, PureWindowsPath
from uuid import UUID

from testerkit.data.files import write_run_file
from testerkit.environment import PackageList, installed_packages
from testerkit.execution.inline import INLINE_FOLDER, INLINE_NAME
from testerkit.models.run_config import SectionKind, sha256_hex
from testerkit.models.test_config import FixtureDefinition
from testerkit.store import dump_file_map

# The file-store name, and ``kind`` attribute, of the saved configuration (``run_config.yaml``).
RUN_CONFIG_NAME = "run_config"

# The file-store name, and ``kind`` attribute, of the package list (``packages.json``).
PACKAGES_NAME = "packages"

# The folder, inside the folder a saved configuration is rebuilt in, of files whose key is
# a full path.
_OUTSIDE = "_outside"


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


def project_key(file: Path, project_dir: Path) -> str:
    """The path a file is saved under in ``run_config.yaml``: from the project folder, as the
    project names it (a link keeps its own path); a file outside it, its full path."""
    named, root = Path(os.path.abspath(file)), Path(os.path.abspath(project_dir))
    if named.is_relative_to(root):
        return named.relative_to(root).as_posix()
    resolved, root = file.resolve(), project_dir.resolve()
    return (
        resolved.relative_to(root).as_posix()
        if resolved.is_relative_to(root)
        else resolved.as_posix()
    )


def key_place(key: str, root: Path) -> Path:
    """Where the file saved under *key* lies in a project rebuilt in *root*.

    Raises:
        ValueError: the key would leave *root*.
    """
    path = PurePosixPath(key)
    if ".." in path.parts:
        raise ValueError(f"not a saved file path: {key!r}")
    if path.is_absolute() or PureWindowsPath(key).drive:
        return root.joinpath(_OUTSIDE, *(p.strip(":") for p in path.parts if p != "/"))
    return root.joinpath(*path.parts)


def inline_key(kind: SectionKind) -> str:
    """The path an inline sequence or profile is saved under."""
    return f"{kind}s/{INLINE_FOLDER}/{INLINE_NAME}.yaml"


def file_text(file: Path) -> str:
    """A file's text exactly as written, line ends included."""
    return file.read_bytes().decode("utf-8")


def config_files(files: Iterable[Path], project_dir: Path) -> dict[str, str]:
    """Each file's text by the path it is saved under."""
    return {project_key(file, project_dir): file_text(file) for file in files}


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
    """SHA-256 of the ``run_config.yaml`` that holds *files*."""
    return sha256_hex(dump_file_map(files))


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
