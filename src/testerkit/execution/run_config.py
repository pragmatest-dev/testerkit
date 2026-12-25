"""Run config provenance, runner-neutral: build a section, write the manifest beside the run.

A runner adapter (the pytest plugin) decides *which* config a run used; this module turns
each piece into a :class:`ConfigSection` (its source kind from git, its content hash) and
writes the finished :class:`RunConfigManifest` through the file store.
"""

from __future__ import annotations

import os
from collections.abc import Mapping, Sequence
from pathlib import Path
from uuid import UUID

from pydantic import BaseModel

from testerkit._swap import replace_file
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.files import FileStore, catalog_manager, get_filestore
from testerkit.execution._git import file_source_kinds
from testerkit.execution.phase_policy import rehearsal_line
from testerkit.execution.redaction import redact_section, redact_value
from testerkit.models.run_config import (
    ConfigSection,
    LaunchValue,
    RunConfigManifest,
    SectionKind,
    SectionSource,
    canonical_json,
    sha256_hex,
)

# The file-store name the manifest is written under (``run_config.json``).
MANIFEST_NAME = "run_config"


# The only environment variables a manifest records: the ones TesterKit reads to choose
# config (each has a command-line flag in the override list). Never credentials, server
# settings, per-unit identity, internal ``_TESTERKIT_*`` names or arbitrary environment.
ENV_ALLOWLIST: tuple[str, ...] = (
    "TESTERKIT_AUTO_CONFIRM",
    "TESTERKIT_FIXTURE_SERIAL",
    "TESTERKIT_MOCK_INSTRUMENTS",
    "TESTERKIT_TEST_PHASE",
    "TESTERKIT_TEST_PROFILE",
    "TESTERKIT_UUT_PART_NUMBER",
    "TESTERKIT_UUT_REVISION",
)


def launch_env(environ: Mapping[str, str] | None = None) -> list[LaunchValue]:
    """The allowlisted environment variables that are set, redacted, sorted by name."""
    environ = os.environ if environ is None else environ
    return [redact_value(n, environ[n]) for n in sorted(ENV_ALLOWLIST) if n in environ]


def section_text(content: BaseModel) -> str:
    """A section's resolved content as canonical JSON, secrets redacted (free-form values and
    URL credentials only): the text that is hashed and stored."""
    return canonical_json(redact_section(content.model_dump(mode="json")))


def content_hash(content: BaseModel) -> str:
    """SHA-256 of a section's resolved content: its loaded model as canonical JSON."""
    return sha256_hex(section_text(content))


def section_path(digest: str, data_dir: Path | None = None) -> Path:
    """Where the content with SHA-256 *digest* lives:
    ``<data_dir>/files/_sections/<digest[:2]>/<digest>.json``."""
    return resolve_data_dir(data_dir) / "files" / "_sections" / digest[:2] / f"{digest}.json"


def store_section(content: BaseModel, data_dir: Path | None = None) -> str:
    """Write a section's canonical JSON to the content-addressed store; return its SHA-256.

    Write-once: an existing file is never rewritten (equal hash means equal content). The
    write is atomic (temp file, then rename), so a reader never sees half a section.
    """
    text = section_text(content)
    digest = sha256_hex(text)
    path = section_path(digest, data_dir)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
        temp.write_text(text, encoding="utf-8")
        replace_file(temp, path)
    return digest


def combined_source(kinds: Sequence[str]) -> SectionSource:
    """One source for a section built from several files: ``unknown`` beats ``modified``
    beats ``committed`` (a definition is only as committed as the least committed file)."""
    if "unknown" in kinds:
        return "unknown"
    if "modified" in kinds:
        return "modified"
    return "committed"


def build_section(
    kind: SectionKind,
    name: str,
    content: BaseModel,
    files: Sequence[Path],
    project_dir: Path,
) -> ConfigSection:
    """A section from its loaded model and the definition files it was built from.

    *files* is the definition's own file first, then each base it was merged from. The
    section's path is the first file, shown relative to *project_dir* when it lies inside.
    """
    kinds = file_source_kinds(files, project_dir)
    first = files[0].resolve()
    root = project_dir.resolve()
    path = first.relative_to(root).as_posix() if first.is_relative_to(root) else first.as_posix()
    return ConfigSection(
        kind=kind,
        name=name,
        source=combined_source([kinds[f] for f in files]),
        path=path,
        content_hash=store_section(content),
    )


def inline_section(kind: SectionKind, name: str, content: BaseModel) -> ConfigSection:
    """A section the launch carried inline (E1): no definition file, source ``inline``."""
    return ConfigSection(
        kind=kind, name=name, source="inline", path=None, content_hash=store_section(content)
    )


def read_rehearsal(run_id: str, *, data_dir: Path | str | None = None) -> str | None:
    """ "Rehearsal of production, saved as development" for a run that rehearsed a phase
    (phases design rule 8), read from the run's ``run_config.json``; ``None`` for any other
    run and for one without that file."""
    base = resolve_data_dir(data_dir).resolve()  # a file URI needs an absolute path
    if not (base / "files").exists():
        return None
    rows = catalog_manager.list_artifacts(base / "files", run_id=run_id)
    # A multi-site launch id is its session's id: any of its site runs says it.
    rows = rows or catalog_manager.list_artifacts(base / "files", session_id=run_id)
    uri = next((row["uri"] for row in rows if MANIFEST_NAME in row["uri"]), None)
    raw = FileStore(_data_dir=base).read(uri) if uri else None
    if raw is None:
        return None
    decision = RunConfigManifest.model_validate_json(raw).phase
    # A file with reasons is from before phases refused a run: a demotion, not a rehearsal.
    if decision is None or decision.reasons or decision.requested in (None, decision.phase):
        return None
    return rehearsal_line(decision.requested)


def write_run_config(manifest: RunConfigManifest, *, run_id: UUID, session_id: UUID) -> str:
    """Write the manifest as a run file (``run_config.json``) beside the run; return its URI."""
    return get_filestore().write(
        MANIFEST_NAME,
        manifest,
        session_id=str(session_id),
        run_id=run_id,
        attributes={"kind": "run_config", "config_hash": manifest.config_hash()},
    )
