"""Inline run definitions (E1): a sequence and/or profile carried by the launch itself.

A launch that carries an inline sequence or profile writes each as a run-scoped file under
the data dir (``<data_dir>/files/_inline/<run_id>/``), never in the project tree, and hands
the file's path to the pytest process, and so to every per-site child, through an internal
environment variable. The plugin reads the file with the same loaders a named definition goes
through, so an inline body is checked exactly like a file.
"""

from __future__ import annotations

import os
from pathlib import Path

from testerkit.config_errors import ConfigError
from testerkit.data.data_dir import resolve_data_dir
from testerkit.models.project import ProfileConfig
from testerkit.models.sequence import CallStep, SequenceConfig
from testerkit.store import dump_yaml

#: The name an inline sequence and an inline profile run under (their file's stem).
INLINE_NAME = "inline"

#: Internal carriers of the run-scoped files' paths; not user-facing, not CLI flags.
INLINE_SEQUENCE_ENV = "_TESTERKIT_INLINE_SEQUENCE"
INLINE_PROFILE_ENV = "_TESTERKIT_INLINE_PROFILE"


def inline_dir(run_id: str, data_dir: Path | None = None) -> Path:
    """The run-scoped folder of a run's inline files: ``<data_dir>/files/_inline/<run_id>``."""
    return resolve_data_dir(data_dir) / "files" / "_inline" / run_id


def check_inline_sequence(sequence: SequenceConfig) -> None:
    """Refuse a call step: a call resolves its sequence beside the calling file, and an
    inline sequence has no file beside it.

    Raises:
        ConfigError: the sequence has a call step.
    """
    for index, step in enumerate(sequence.steps):
        if isinstance(step, CallStep):
            raise ConfigError(
                field=f"inline_sequence.steps.{index}.sequence",
                problem=(
                    f"step {step.name!r} calls sequence {step.sequence!r}; an inline sequence "
                    "cannot call another sequence (a call resolves beside the calling file)"
                ),
                fix="write the called steps into the inline sequence, or save the sequence "
                "and run it by name",
            )


def _write(path: Path, model: SequenceConfig | ProfileConfig) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dump_yaml(model.model_dump(exclude_defaults=True)))
    return str(path)


def write_inline_files(
    run_id: str,
    data_dir: Path,
    *,
    sequence: SequenceConfig | None,
    profile: ProfileConfig | None,
) -> dict[str, str]:
    """Write the inline bodies as run-scoped files; return the environment that carries them."""
    folder = inline_dir(run_id, data_dir)
    env: dict[str, str] = {}
    if sequence is not None:
        env[INLINE_SEQUENCE_ENV] = _write(folder / f"{INLINE_NAME}.yaml", sequence)
    if profile is not None:
        env[INLINE_PROFILE_ENV] = _write(folder / "profile" / f"{INLINE_NAME}.yaml", profile)
    return env


def inline_sequence_path() -> Path | None:
    """The inline sequence file this process was launched with, or ``None``."""
    value = os.environ.get(INLINE_SEQUENCE_ENV)
    return Path(value) if value else None


def inline_profile_path() -> Path | None:
    """The inline profile file this process was launched with, or ``None``."""
    value = os.environ.get(INLINE_PROFILE_ENV)
    return Path(value) if value else None
