# pyright: reportAttributeAccessIssue=false, reportCallIssue=false
"""CycloneDX SBOM generation and environment extraction from Parquet files.

Uses cyclonedx-python-lib for proper SBOM generation with schema validation.
Install with: uv pip install 'testerkit[sbom]'

SBOM needs the full installed-package list, which is not part of
``EnvironmentSnapshot`` (the snapshot stores only top-level deps and a
lockfile hash). The list is the run file ``packages.json``, saved at run start.

Pyright note: ``cyclonedx-python-lib`` decorates all its models with
``@serializable.serializable_class`` which produces a union return type
(``Bom | _JsonSerializable | _XmlSerializable``). Pyright then rejects
every attribute access and kwarg on the resulting classes, even though
the runtime types are correct. We disable the two affected rules at
file scope — this is an upstream stub-shape issue, not a TesterKit bug.
Upstream tracking: https://github.com/CycloneDX/cyclonedx-python-lib
"""

from __future__ import annotations

import re
from datetime import UTC, timedelta
from itertools import count
from pathlib import Path

from testerkit.analysis.runs_query import RunRow
from testerkit.data.files import run_file_store
from testerkit.environment import EnvironmentSnapshot, Package, PackageList
from testerkit.execution.run_config import PACKAGES_NAME

NO_PACKAGE_LIST = "No package list was saved with this run."


def environment_from_parquet(parquet_path: Path) -> EnvironmentSnapshot | None:
    """Read EnvironmentSnapshot from Parquet file-level metadata.

    Returns None if the file has no environment data (e.g., older runs).
    """
    import pyarrow.parquet as pq

    metadata = pq.read_metadata(parquet_path)
    file_meta = metadata.metadata
    if file_meta is None:
        return None

    raw = file_meta.get(b"environment_json")
    if raw is None:
        return None

    return EnvironmentSnapshot.model_validate_json(raw)


def saved_packages(data_dir: Path | str, run: RunRow) -> list[Package] | None:
    """The packages saved with *run*, or ``None`` when it saved none.

    Read by address from the run's file store, which may be a configured files backend:
    ``file://{date}/{session_id}/packages.json``, numbered ``packages_2.json`` and on when
    several runs of one session saved theirs.
    """
    if not run.session_id or run.started_at is None:
        return None
    store = run_file_store(data_dir)
    started = run.started_at.astimezone(UTC).date()
    # The file is written just after the run starts, so it can carry the next day's date.
    for date in (started, started + timedelta(days=1)):
        for number in count(1):
            suffix = f"_{number}" if number > 1 else ""
            uri = f"file://{date.isoformat()}/{run.session_id}/{PACKAGES_NAME}{suffix}.json"
            meta = store.read_attributes(uri)
            if meta is None:
                break
            if meta.run_id == run.run_id and (raw := store.read(uri)) is not None:
                return PackageList.model_validate_json(raw).packages
    return None


def generate_cyclonedx(snapshot: EnvironmentSnapshot, packages: list[Package]) -> str:
    """Convert EnvironmentSnapshot to CycloneDX 1.6 JSON string.

    *packages* is the list saved with the run (:func:`saved_packages`).

    Requires cyclonedx-python-lib (install with ``uv pip install 'testerkit[sbom]'``).

    Raises:
        ImportError: If cyclonedx library is not installed.
    """
    try:
        from cyclonedx.model import Property
        from cyclonedx.model.bom import Bom
        from cyclonedx.model.component import Component, ComponentType
        from cyclonedx.model.dependency import Dependency
        from cyclonedx.output.json import JsonV1Dot6
        from packageurl import PackageURL
    except ImportError:
        raise ImportError(
            "cyclonedx-python-lib is required for SBOM export. "
            "Install with: uv pip install 'testerkit[sbom]'"
        ) from None

    bom = Bom()

    # Root component: the test environment itself
    bom.metadata.component = Component(
        name="test-environment",
        type=ComponentType.APPLICATION,
        version=snapshot.lockfile_hash or snapshot.testerkit_version,
    )

    # Tool that generated this SBOM
    bom.metadata.tools.components.add(
        Component(
            name="testerkit",
            type=ComponentType.APPLICATION,
            version=snapshot.testerkit_version,
        )
    )

    # Environment properties
    bom.metadata.properties.add(Property(name="python:version", value=snapshot.python_version))
    bom.metadata.properties.add(Property(name="os:name", value=snapshot.os_name))
    bom.metadata.properties.add(Property(name="os:version", value=snapshot.os_version))
    bom.metadata.properties.add(Property(name="platform:machine", value=snapshot.platform_machine))
    if snapshot.lockfile_hash:
        bom.metadata.properties.add(Property(name="lockfile:hash", value=snapshot.lockfile_hash))

    # Add each installed package as a component
    root_dep = Dependency(ref=bom.metadata.component.bom_ref)

    for package in packages:
        name, version = package.name, package.version
        comp = Component(
            name=name,
            type=ComponentType.LIBRARY,
            version=version,
            purl=PackageURL(type="pypi", name=name.lower(), version=version),
        )
        bom.components.add(comp)
        root_dep.dependencies.add(Dependency(ref=comp.bom_ref))

    bom.dependencies.add(root_dep)

    outputter = JsonV1Dot6(bom)
    return outputter.output_as_string(indent=2)


def _normalized(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def format_environment_table(snapshot: EnvironmentSnapshot, packages: list[Package] | None) -> str:
    """Format environment snapshot as a human-readable table.

    The project's direct dependencies are shown with the versions in *packages*, the list
    saved with the run; ``None`` (no list saved) shows no dependencies.
    """
    lines = [
        "Environment:",
        f"  Python:    {snapshot.python_version}",
        f"  OS:        {snapshot.os_name} {snapshot.os_version}",
        f"  Machine:   {snapshot.platform_machine}",
        f"  TesterKit:    {snapshot.testerkit_version}",
    ]
    if packages is not None:
        lines.append(f"  Deps:      {len(snapshot.dependencies)}")
        lines.append(f"  Packages:  {len(packages)}")
    if snapshot.lockfile_hash:
        lines.append(f"  Lockfile:  {snapshot.lockfile_hash}")
    lines.append("")
    if packages is None:
        lines.append(f"  {NO_PACKAGE_LIST}")
        return "\n".join(lines)
    versions = {_normalized(p.name): p.version for p in packages}
    lines.append("  Dependencies:")
    for requirement in snapshot.dependencies:
        # The requirement as ``pyproject.toml`` writes it: its name comes first.
        match = re.match(r"\s*([A-Za-z0-9._-]+)", requirement)
        name = match.group(1) if match else requirement
        version = versions.get(_normalized(name), "")
        lines.append(f"    {name} {version}".rstrip())
    return "\n".join(lines)
