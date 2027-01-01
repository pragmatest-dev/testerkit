"""Inline run definitions (E1): a sequence and/or profile carried by the launch itself.

A launch that carries an inline sequence or profile writes each as a run-scoped file under
the data dir (``<data_dir>/files/_inline/<run_id>/``), never in the project tree, and hands
the file's path to the pytest process, and so to every per-site child, through an internal
environment variable. The plugin reads the file with the same loaders a named definition goes
through, so an inline body is checked exactly like a file.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

from testerkit.config_errors import ConfigError
from testerkit.data.data_dir import files_folder, resolve_data_dir
from testerkit.models.project import ProfileConfig
from testerkit.models.sequence import CODE_STEPS, SequenceConfig, SequenceLimit, SequenceStepConfig
from testerkit.store import dump_yaml, load_profile, load_sequence, sparse_dump

#: The name an inline sequence and an inline profile run under (their file's stem).
INLINE_NAME = "inline"

#: The folder that holds the inline files in a run's saved configuration; reserved in projects.
INLINE_FOLDER = "_inline"

#: Internal carriers of the run-scoped files' paths; not user-facing, not CLI flags.
INLINE_SEQUENCE_ENV = "_TESTERKIT_INLINE_SEQUENCE"
INLINE_PROFILE_ENV = "_TESTERKIT_INLINE_PROFILE"


def inline_dir(run_id: str, data_dir: Path | None = None) -> Path:
    """The run-scoped folder of a run's inline files: ``<data_dir>/files/_inline/<run_id>``."""
    return files_folder(resolve_data_dir(data_dir)) / INLINE_FOLDER / run_id


def check_inline_sequence(sequence: SequenceConfig) -> None:
    """Refuse a call step: a call resolves its sequence beside the calling file, and an
    inline sequence has no file beside it.

    Raises:
        ConfigError: the sequence has a call step.
    """
    for section, index, step in sequence.listed_steps():
        if isinstance(step, SequenceStepConfig):
            raise ConfigError(
                field=f"inline_sequence.{sequence.keyed_word(section)}.{index}.sequence",
                problem=(
                    f"step {step.name!r} calls sequence {step.sequence!r}; an inline sequence "
                    "cannot call another sequence (a call resolves beside the calling file)"
                ),
                fix="write the called steps into the inline sequence, or save the sequence "
                "and run it by name",
            )


def check_inline_marks(
    sequence: SequenceConfig | None = None, profile: ProfileConfig | None = None
) -> None:
    """Refuse ``marks:`` anywhere in an inline body (for now): pytest evaluates a string
    ``skipif`` / ``xfail`` condition, so a mark in a body nobody committed would run its text.

    Raises:
        ConfigError: a ``marks:`` key is set at the sequence's top level, on a step, or on a
            profile step.
    """
    places: list[tuple[str, object]] = []
    if sequence is not None:
        places.append(("inline_sequence", sequence))
        places += [
            (f"inline_sequence.{sequence.keyed_word(sec)}.{i}", s)
            for sec, i, s in sequence.listed_steps()
        ]
    if profile is not None:
        places += [(f"inline_profile.steps.{k}", s) for k, s in profile.steps.items()]
    for field, place in places:
        if getattr(place, "marks", None):
            raise ConfigError(
                field=f"{field}.marks",
                problem="`marks:` is not accepted in inline bodies for now",
                fix="remove `marks:` from the inline body, or save the sequence or profile "
                "as a file and run it by name",
            )


def _is_dotted_name(ref: str) -> bool:
    parts = ref.split(".")
    return len(parts) > 1 and all(part.isidentifier() for part in parts)


def check_inline_limits(
    sequence: SequenceConfig | None = None, profile: ProfileConfig | None = None
) -> None:
    """Refuse a ``callable:`` limit that is Python text anywhere in an inline body: a launch may
    name code that is already on the machine (``my_limits.vout``), but not contain code.

    Raises:
        ConfigError: a ``callable:`` in a limit, or in one of its bands, is not a dotted name.
    """

    def check(limit: SequenceLimit, field: str) -> None:
        if limit.callable is not None and not _is_dotted_name(limit.callable):
            raise ConfigError(
                field=f"{field}.callable",
                problem="Python text is not accepted in inline bodies; `callable:` must be the "
                "dotted name of a function",
                fix="put the code in a function and name it (`my_limits.vout`), or save the "
                "sequence or profile as a file and run it by name",
            )
        for i, band in enumerate(limit.bands):
            check(band, f"{field}.bands.{i}")

    places: list[tuple[str, dict[str, SequenceLimit | None]]] = []
    if sequence is not None:
        places.append(("inline_sequence", sequence.limits))
        places += [
            (f"inline_sequence.{sequence.keyed_word(sec)}.{i}", s.limits)
            for sec, i, s in sequence.listed_steps()
            if isinstance(s, CODE_STEPS)
        ]
    if profile is not None:
        places += [(f"inline_profile.steps.{k}", s.limits) for k, s in profile.steps.items()]
    for field, limits in places:
        for name, limit in limits.items():
            if limit is not None:
                check(limit, f"{field}.limits.{name}")


def inline_has_mocks(
    sequence: SequenceConfig | None = None, profile: ProfileConfig | None = None
) -> bool:
    """Whether an inline body carries ``mocks:`` (sequence top level, a step, a profile step)."""
    owners: list[object] = []
    if sequence is not None:
        owners += [sequence, *sequence.all_steps]
    if profile is not None:
        owners += list(profile.steps.values())
    return any(getattr(owner, "mocks", None) for owner in owners)


def load_inline_bodies() -> tuple[SequenceConfig | None, ProfileConfig | None]:
    """The inline bodies this process was launched with, read from their run-scoped files and
    checked for ``marks:``, Python text in limits and call steps again, so a hand-set
    environment variable cannot bypass the launch's checks.

    Raises:
        ConfigError: a body carries ``marks:`` or Python text in a ``callable:`` limit, or the
            sequence has a call step.
    """
    sequence_path, profile_path = inline_sequence_path(), inline_profile_path()
    sequence = load_sequence(sequence_path) if sequence_path else None
    profile = load_profile(profile_path) if profile_path else None
    check_inline_marks(sequence, profile)
    check_inline_limits(sequence, profile)
    if sequence is not None:
        check_inline_sequence(sequence)
    return sequence, profile


def _write(path: Path, model: SequenceConfig | ProfileConfig) -> str:
    """Write a body readable only by the launching user: it may hold a secret."""
    path.parent.mkdir(mode=0o700, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as file:
        file.write(dump_yaml(sparse_dump(model)))
    return str(path)


def remove_inline_files(run_id: str, data_dir: Path) -> None:
    """Delete a run's inline files; the run's saved configuration keeps their texts."""
    shutil.rmtree(inline_dir(run_id, data_dir), ignore_errors=True)


def write_inline_files(
    run_id: str,
    data_dir: Path,
    *,
    sequence: SequenceConfig | None,
    profile: ProfileConfig | None,
) -> dict[str, str]:
    """Write the inline bodies as run-scoped files; return the environment that carries them."""
    folder = inline_dir(run_id, data_dir)
    if sequence is not None or profile is not None:
        folder.parent.mkdir(parents=True, exist_ok=True)
        folder.mkdir(mode=0o700)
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
