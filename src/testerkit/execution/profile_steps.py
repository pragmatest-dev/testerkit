"""A profile's ``steps:``: overrides keyed by step path.

Two uses, one entry model (:class:`~testerkit.models.project.ProfileStep`):

* **A sequence run.** Each key is a step path of the profile's sequence (a bare name,
  or ``call/child`` inside a call). :func:`check_profile_steps` resolves every key and
  :func:`apply_profile_steps` returns the sequence with the entries laid over its steps
  (the profile is the last tier: code < sequence < step < profile).
* **A plain run.** Each key is a discovered test's step path (``test_name`` or
  ``Class/method``) or its pytest node id. :func:`discovered_entry` builds the marker
  fields for one test; :func:`discovered_keys` and :func:`unmatched_keys` report which
  keys name which tests.

Runner-neutral: the pytest plugin calls these at collection.
"""

from __future__ import annotations

import ast
import fnmatch
import os
from collections.abc import Callable, Collection, Iterable, Sequence
from pathlib import Path
from typing import Any, Literal, NamedTuple

from pydantic import ValidationError

from testerkit.config_errors import ConfigError
from testerkit.execution.sequence import (
    check_calls,
    check_interface_value,
    load_called,
    step_requires,
    type_word,
)
from testerkit.models.project import ProfileConfig, ProfileStep
from testerkit.models.sequence import CallStep, PromptStep, SequenceConfig, Step
from testerkit.models.test_config import MeasurementLimitConfig, TestEntry
from testerkit.store import find_sequence_file, load_sequence, load_strict, scan_sequences

__all__ = [
    "ambiguous_keys",
    "apply_profile_interface",
    "apply_profile_steps",
    "check_discovered_steps",
    "check_profile",
    "check_profile_steps",
    "check_skipped_required",
    "discovered_entry",
    "discovered_keys",
    "discovered_removals",
    "override_step",
    "skip_choices",
    "skip_text",
    "static_tests",
    "step_skip",
    "unmatched_keys",
]

_KEYED = ("limits", "params", "prompts", "auto_answers")

# The fields a ProfileStep may set, by the kind of step it overrides.
_TEST_FIELDS = frozenset(
    {
        "limits", "params", "sweeps", "mocks", "retry", "prompts", "characteristics",
        "connections", "requires", "roles", "description", "auto_answers", "marks",
        "on_fail", "skip",
    }
)  # fmt: skip
_CALL_FIELDS = frozenset(
    {"params", "sweeps", "requires", "roles", "description", "on_fail", "skip"}
)
_PROMPT_FIELDS = frozenset(
    {"prompt", "params", "sweeps", "requires", "on_fail", "description", "auto_answer", "skip"}
)
# What a discovered test (a plain pytest test) can take: its markers and a skip.
_DISCOVERED_FIELDS = frozenset(
    {
        "limits", "sweeps", "mocks", "retry", "prompts", "characteristics", "connections",
        "marks", "skip",
    }
)  # fmt: skip


def _kind(step: Step) -> tuple[str, frozenset[str]]:
    if isinstance(step, CallStep):
        return "a call step", _CALL_FIELDS
    if isinstance(step, PromptStep):
        return "a prompt step", _PROMPT_FIELDS
    return "a test step", _TEST_FIELDS


def _error(profile: str, key: str, problem: str, fix: str, field: str | None = None) -> ConfigError:
    return ConfigError(
        field=field or f"steps.{key}", problem=f"profile {profile!r}: {problem}", fix=fix
    )


def _walk(
    sequence: SequenceConfig, file: Path, prefix: str, load_called: Callable[..., Any]
) -> Iterable[tuple[str, Step, SequenceConfig, Path]]:
    """Every step path of *sequence* (calls expanded) with its step and owning sequence."""
    for step in sequence.steps:
        path = f"{prefix}{step.name}"
        yield path, step, sequence, file
        if isinstance(step, CallStep):
            callee, callee_file = load_called(step, file)
            yield from _walk(callee, callee_file, f"{path}/", load_called)


SkipLayer = Literal["sequence", "profile"]


class SkipChoice(NamedTuple):
    """What the layers say about one step's ``skip:``: the file that said it and the value.

    A ``True`` or a reason skips the step; ``False`` is a stated un-skip, which also lifts the
    test function's own ``@pytest.mark.skip``.
    """

    layer: SkipLayer
    name: str
    value: bool | str

    @property
    def skips(self) -> bool:
        """Whether this choice skips the step (a stated ``False`` does not)."""
        return bool(self.value)

    @property
    def text(self) -> str:
        """The recorded reason."""
        return skip_text(self.layer, self.name, self.value)


def skip_text(layer: SkipLayer, name: str, value: bool | str) -> str:
    """The recorded reason: ``skipped by sequence <id>[: <reason>]`` / ``skipped by profile <name>[: <reason>]``."""  # noqa: E501
    return f"skipped by {layer} {name}" + (f": {value}" if isinstance(value, str) else "")


def step_skip(
    key: str, step: Step, sequence_id: str, profile: ProfileConfig | None, profile_name: str
) -> SkipChoice | None:
    """The skip the step's own layers state, or ``None`` when neither states one.

    The layer order is code < sequence < step < profile: the profile's entry at *key* beats
    the step's own ``skip:``. *sequence_id* is the id of the file the step is written in.
    """
    entry = profile.steps.get(key) if profile is not None else None
    if entry is not None and entry.skip is not None:
        return SkipChoice("profile", profile_name, entry.skip)
    if step.skip is not None:
        return SkipChoice("sequence", sequence_id, step.skip)
    return None


def skip_choices(
    name: str,
    profile: ProfileConfig | None,
    sequence: SequenceConfig,
    file: Path,
    load_called: Callable[..., Any],
) -> dict[str, SkipChoice]:
    """The resolved ``skip`` of every step path of *sequence* that any layer states.

    A step inside a call that is skipped (by the sequence or by the profile) takes the call's
    choice. Only the entries whose ``skips`` is true skip a step; a ``False`` entry is a stated
    un-skip.
    """
    choices: dict[str, SkipChoice] = {}

    def visit(
        owner: SequenceConfig, owner_file: Path, prefix: str, inherited: SkipChoice | None
    ) -> None:
        for step in owner.steps:
            path = f"{prefix}{step.name}"
            own = step_skip(path, step, owner.id, profile, name)
            effective = inherited or own
            if effective is not None:
                choices[path] = effective
            if isinstance(step, CallStep):
                callee, callee_file = load_called(step, owner_file)
                below = effective if effective is not None and effective.skips else None
                visit(callee, callee_file, f"{path}/", below)

    visit(sequence, file, "", None)
    return choices


def check_profile_steps(
    name: str,
    profile: ProfileConfig,
    sequence: SequenceConfig,
    file: Path,
    load_called: Callable[..., Any],
) -> None:
    """Every key of ``profile.steps`` names a step of *sequence*, with fields its kind takes.

    A key that resolves to nothing is an error naming where it stopped. Skipping a step that
    another step requires is checked by :func:`check_skipped_required` (over the whole
    sequence) and at planning (over the steps a run selects).
    """
    if not profile.steps:
        return
    steps = {path: step for path, step, _, _ in _walk(sequence, file, "", load_called)}
    for key, entry in profile.steps.items():
        step = steps.get(key)
        if step is None:
            parts = key.split("/")
            resolved = ""
            for i in range(len(parts)):
                candidate = "/".join(parts[: i + 1])
                if candidate not in steps:
                    break
                resolved = candidate
            siblings = sorted(
                path.rpartition("/")[2] for path in steps if path.rpartition("/")[0] == resolved
            )
            where = f"stopped after {resolved!r}" if resolved else "stopped at the top"
            raise _error(
                name,
                key,
                f"`steps.{key}` matches no step of sequence {sequence.id!r} ({where})",
                f"use one of: {', '.join(siblings) or 'none'}; a step inside a call is `call/step`",
            )
        kind, allowed = _kind(step)
        for field in entry.model_fields_set - allowed:
            raise _error(
                name,
                key,
                f"`steps.{key}` is {kind}, which has no `{field}:`",
                f"allowed here: {', '.join(sorted(allowed))}",
                field=f"steps.{key}.{field}",
            )
    _check_unskip_inside_skipped_call(name, profile)


def _check_unskip_inside_skipped_call(name: str, profile: ProfileConfig) -> None:
    """A profile cannot skip a call and un-skip a step inside it."""
    for key, entry in profile.steps.items():
        if entry.skip is not False:
            continue
        parts = key.split("/")
        for i in range(1, len(parts)):
            call = "/".join(parts[:i])
            outer = profile.steps.get(call)
            if outer is not None and outer.skip:
                raise _error(
                    name,
                    key,
                    f"`steps.{key}` un-skips a step of call {call!r}, which it skips",
                    "remove one of the two",
                    field=f"steps.{key}.skip",
                )


def check_skipped_required(
    name: str,
    profile: ProfileConfig,
    sequence: SequenceConfig,
    file: Path,
    load_called: Callable[..., Any],
) -> None:
    """A step that stays in the sequence cannot ``requires:`` a step the profile skips (Y18).

    Checked over the whole sequence; a run narrowed with ``-k`` or a path may leave the
    requiring step out, so planning checks only the steps that run.
    """
    choices = skip_choices(name, profile, sequence, file, load_called)
    skipped = {path: choice for path, choice in choices.items() if choice.skips}
    if not skipped:
        return
    for path, step, _, _ in _walk(sequence, file, "", load_called):
        scope = path.rpartition("/")[0]
        if path in skipped:
            continue
        for required in step_requires(step):
            key = f"{scope}/{required}" if scope else required
            choice = skipped.get(key)
            if choice is None:
                continue
            if choice.layer == "profile":
                raise _error(
                    name,
                    key,
                    f"it skips {key!r}, which step {path!r} requires",
                    "skip the requiring step as well, or do not skip this one",
                    field=f"steps.{key}.skip",
                )
            raise _error(
                name,
                key,
                f"it un-skips {path!r}, which requires {key!r}, skipped by sequence {choice.name}",
                f"un-skip {key!r} as well (`skip: false`), or do not un-skip {path!r}",
                field=f"steps.{path}.skip",
            )


def override_step(step: Step, entry: ProfileStep, profile: str = "", key: str = "") -> Step:
    """*step* with *entry*'s fields laid over it, validated as the step model it is.

    ``limits``, ``params``, ``prompts`` and ``auto_answers`` merge by key (an entry of the
    same name replaces the step's whole; a ``null`` stays, so the removal reaches the
    layers beneath); every other field replaces whole.
    """
    update: dict[str, Any] = {}
    for field in entry.model_fields_set:
        # skip is resolved by step_skip, so the reason can name the file that wrote it.
        if field == "skip":
            continue
        value = getattr(entry, field)
        if field in _KEYED:
            value = {**getattr(step, field, {}), **value}
        update[field] = value
    if not update:
        return step
    try:
        return type(step).model_validate({**step.model_dump(exclude_unset=True), **update})
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(str(part) for part in first["loc"])
        raise _error(
            profile,
            key or step.name,
            f"`steps.{key or step.name}` is not valid for the step: {first['msg']}",
            "fix the entry so the step it makes could have been written in the sequence file",
            field=f"steps.{key or step.name}.{where}" if where else None,
        ) from exc


def apply_profile_steps(
    sequence: SequenceConfig, profile: ProfileConfig, prefix: str = "", name: str = ""
) -> SequenceConfig:
    """*sequence* with the profile's entries laid over its steps; *prefix* is the call path."""
    if not profile.steps:
        return sequence
    steps: list[Step] = []
    for step in sequence.steps:
        key = f"{prefix}{step.name}"
        entry = profile.steps.get(key)
        steps.append(override_step(step, entry, name, key) if entry is not None else step)
    return sequence.model_copy(update={"steps": steps})


def apply_profile_interface(
    name: str, profile: ProfileConfig, sequence: SequenceConfig
) -> SequenceConfig:
    """*sequence* with the profile's ``params:`` as its interface defaults (the lowest tier).

    A call site's value, or a sweep over the param, still wins. A name the sequence does not
    declare, or a ``roles:`` key that is not one of its declared roles, is an error naming
    the profile and the sequence.
    """
    for param in profile.params:
        if param not in sequence.params:
            declared = ", ".join(sorted(sequence.params)) or "none declared"
            raise _error(
                name,
                param,
                f"`params.{param}` is not a param of sequence {sequence.id!r}",
                f"use one of its params: {declared}",
                field=f"params.{param}",
            )
    for role in profile.roles:
        if role not in sequence.roles:
            raise _error(
                name,
                role,
                f"`roles.{role}` is not a role of sequence {sequence.id!r}",
                f"use one of its roles: {', '.join(sorted(sequence.roles)) or 'none declared'}",
                field=f"roles.{role}",
            )
    for param, value in profile.params.items():
        problem = check_interface_value(param, value, sequence.params[param])
        if problem is not None:
            raise _error(
                name,
                param,
                f"`params.{param}`: {problem}",
                f"give `{param}` a {type_word(sequence.params[param])}",
                field=f"params.{param}",
            )
    if not profile.params:
        return sequence
    return sequence.model_copy(update={"params": {**sequence.params, **profile.params}})


def check_profile(
    name: str, profile: ProfileConfig, project_root: Path | None = None
) -> tuple[SequenceConfig, Path] | None:
    """The checks a run makes of a profile against its sequence, without running anything.

    The sequence must exist (and its calls resolve), every ``steps:`` key must name a step
    with fields its kind takes, and ``params:`` / ``roles:`` must name what the sequence
    declares. Returns the sequence with the profile's ``params:`` applied and its file, or
    ``None`` for a profile that names no sequence. Raises :class:`ConfigError`.
    """
    if not profile.sequence:
        return None
    file = find_sequence_file(profile.sequence, project_root=project_root)
    if file is None:
        ids = sorted(s.id for s in scan_sequences(project_root=project_root).items)
        raise ConfigError(
            field="sequence",
            problem=f"profile {name!r} names sequence {profile.sequence!r}, which does not exist",
            fix=f"name one of: {', '.join(ids) or 'no sequence files found'}",
        )
    sequence = load_strict(load_sequence, file)
    check_calls(sequence, file)
    check_profile_steps(name, profile, sequence, file, load_called)
    check_skipped_required(name, profile, sequence, file, load_called)
    return apply_profile_interface(name, profile, sequence), file


# -- plain runs --------------------------------------------------------------------------


def _is_node_id(key: str) -> bool:
    return "::" in key


def _step_path(cls_name: str | None, func_name: str) -> str:
    return f"{cls_name}/{func_name}" if cls_name else func_name


def check_discovered_steps(name: str, profile: ProfileConfig) -> None:
    """Each ``steps:`` entry of a profile without a sequence uses only fields a plain test takes."""
    for key, entry in profile.steps.items():
        for field in entry.model_fields_set - _DISCOVERED_FIELDS:
            raise _error(
                name,
                key,
                f"`steps.{key}` names a discovered test, which has no `{field}:`",
                f"allowed here: {', '.join(sorted(_DISCOVERED_FIELDS))}; "
                "`params`, `requires`, `roles`, `on_fail` and prompt steps need a sequence",
                field=f"steps.{key}.{field}",
            )


def discovered_keys(
    profile: ProfileConfig, cls_name: str | None, func_name: str, node_id: str
) -> list[str]:
    """The profile keys that name one discovered test (by step path, then by node id)."""
    path = _step_path(cls_name, func_name)
    base = node_id.split("[", 1)[0]
    return [
        key
        for key in profile.steps
        if (key == path and not _is_node_id(key)) or (_is_node_id(key) and key == base)
    ]


def _discovered_fields(
    profile: ProfileConfig, cls_name: str | None, func_name: str, node_id: str, name: str = ""
) -> tuple[dict[str, Any], str | Literal[False] | None]:
    """The fields the profile's entries give one discovered test, merged, and its skip.

    A name key applies first and a node-id key over it. ``limits`` and ``prompts`` merge by
    name (a ``null`` stays); every other field replaces whole. The skip is the reason to
    record, ``False`` for a stated ``skip: false``, or ``None`` when the profile says nothing.
    """
    skip: str | Literal[False] | None = None
    fields: dict[str, Any] = {}
    keys = sorted(
        discovered_keys(profile, cls_name, func_name, node_id), key=lambda k: _is_node_id(k)
    )
    for key in keys:
        step = profile.steps[key]
        for field in step.model_fields_set & _DISCOVERED_FIELDS:
            if field == "skip":
                if step.skip is not None:
                    skip = skip_text("profile", name, step.skip) if step.skip else False
                continue
            value = getattr(step, field)
            if field in ("limits", "prompts"):
                value = {**fields.get(field, {}), **value}
            fields[field] = value
    return fields, skip


def discovered_removals(
    profile: ProfileConfig | None, cls_name: str | None, func_name: str, node_id: str
) -> tuple[list[str], list[str]]:
    """The limit and prompt names a profile removes (``name: null``) from one discovered test."""
    if profile is None:
        return [], []
    fields, _ = _discovered_fields(profile, cls_name, func_name, node_id)
    return (
        sorted(n for n, v in fields.get("limits", {}).items() if v is None),
        sorted(n for n, v in fields.get("prompts", {}).items() if v is None),
    )


def discovered_entry(
    profile: ProfileConfig | None,
    cls_name: str | None,
    func_name: str,
    node_id: str,
    name: str = "",
) -> tuple[TestEntry, str | Literal[False] | None]:
    """The marker fields a profile (named *name*) gives one discovered test, and its skip.

    The skip is the reason to record, ``False`` for a stated ``skip: false``, or ``None``.
    A name key applies first and a node-id key over it. Keyed fields merge by name; the
    rest replace whole.
    """
    entry = TestEntry()
    if profile is None:
        return entry, None
    fields, skip = _discovered_fields(profile, cls_name, func_name, node_id, name)
    # A ``null`` removes a limit or prompt the test's code gives (:func:`discovered_removals`).
    for field in ("limits", "prompts"):
        if field in fields:
            fields[field] = {n: v for n, v in fields[field].items() if v is not None}
    if "limits" in fields:
        try:
            fields["limits"] = {
                name: MeasurementLimitConfig.model_validate(limit.model_dump(exclude_unset=True))
                for name, limit in fields["limits"].items()
            }
        except ValidationError as exc:
            raise ConfigError(
                field=f"steps.{func_name}.limits",
                problem=f"a limit of {_step_path(cls_name, func_name)!r} is not valid for a "
                f"plain test: {exc.errors()[0]['msg']}",
                fix="`{param: name}` bounds need a sequence; write the value",
            ) from exc
    return entry.model_copy(update=fields), skip


def unmatched_keys(
    profile: ProfileConfig, tests: Collection[tuple[str | None, str, str]]
) -> list[str]:
    """The ``steps:`` keys that name none of *tests* (each ``(class, function, node id)``)."""
    matched: set[str] = set()
    for cls_name, func_name, node_id in tests:
        matched.update(discovered_keys(profile, cls_name, func_name, node_id))
    return [key for key in profile.steps if key not in matched]


def _name_matches(name: str, patterns: Sequence[str]) -> bool:
    """pytest's rule: a pattern with a glob character is a glob, any other is a prefix."""
    return any(
        fnmatch.fnmatch(name, pat) if any(c in pat for c in "*?[") else name.startswith(pat)
        for pat in patterns
    )


def static_tests(
    root: Path,
    *,
    scan: Sequence[Path] | None = None,
    files: Sequence[str] = ("test_*.py", "*_test.py"),
    functions: Sequence[str] = ("test",),
    classes: Sequence[str] = ("Test",),
    skip_dirs: Sequence[str] = (".*", "build", "dist", "node_modules", "venv", "*.egg"),
) -> list[tuple[str | None, str, str]]:
    """Every test the project's test files define, read without importing them.

    Each is ``(class, function, node id)`` for a top-level test function or a method of a
    top-level test class, with the node id written as pytest prints it (no ``[...]``).
    Parametrized and generated tests appear once under their base name. Used to tell a profile
    key naming a test the run did not collect (narrowed away by a path) from one naming no
    test at all.
    """
    tests: list[tuple[str | None, str, str]] = []
    for base in scan or [root]:
        for folder, dirs, names in os.walk(base):
            dirs[:] = [d for d in dirs if not _name_matches_glob(d, skip_dirs)]
            for file_name in sorted(names):
                if not _name_matches_glob(file_name, files):
                    continue
                path = Path(folder) / file_name
                try:
                    tree = ast.parse(path.read_text(encoding="utf-8"))
                except (SyntaxError, UnicodeDecodeError, OSError):
                    continue
                rel = path.relative_to(root).as_posix() if path.is_relative_to(root) else str(path)
                for node in tree.body:
                    is_def = isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                    if is_def and _name_matches(node.name, functions):
                        tests.append((None, node.name, f"{rel}::{node.name}"))
                    elif isinstance(node, ast.ClassDef) and _name_matches(node.name, classes):
                        for item in node.body:
                            is_method = isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
                            if is_method and _name_matches(item.name, functions):
                                nid = f"{rel}::{node.name}::{item.name}"
                                tests.append((node.name, item.name, nid))
    return tests


def _name_matches_glob(name: str, patterns: Sequence[str]) -> bool:
    return any(fnmatch.fnmatch(name, pat) for pat in patterns)


def ambiguous_keys(
    profile: ProfileConfig, tests: Collection[tuple[str | None, str, str]]
) -> dict[str, list[str]]:
    """The name keys that match more than one test, with the node ids to use instead."""
    nodes: dict[str, set[str]] = {}
    for cls_name, func_name, node_id in tests:
        for key in discovered_keys(profile, cls_name, func_name, node_id):
            if not _is_node_id(key):
                nodes.setdefault(key, set()).add(node_id.split("[", 1)[0])
    return {key: sorted(ids) for key, ids in nodes.items() if len(ids) > 1}
