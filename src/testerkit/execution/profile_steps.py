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
from collections.abc import Callable, Collection, Iterable, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Literal, NamedTuple

from pydantic import ValidationError

from testerkit.config_errors import ConfigError
from testerkit.data.models import Outcome
from testerkit.execution.inline import INLINE_NAME, inline_profile_path
from testerkit.execution.sequence import (
    SkipChoice,
    check_calls,
    check_interface_value,
    kind_phrase,
    load_called,
    param_refs,
    resolve_names,
    step_level,
    step_requires,
    swept_names,
    unmet_requirement,
)
from testerkit.models.names_and_units import get_project_root, project_folder
from testerkit.models.project import ProfileConfig, ProfileStep
from testerkit.models.sequence import (
    CLEANUP_REQUIRES_FIX,
    CODE_STEPS,
    SECTIONS,
    ActionStep,
    PromptStep,
    SequenceConfig,
    SequenceStepConfig,
    Step,
)
from testerkit.models.test_config import MeasurementLimitConfig, TestEntry
from testerkit.store import (
    find_definition_file,
    find_sequence_file,
    load_sequence,
    load_strict,
    scan_sequences,
)

__all__ = [
    "Laid",
    "Layer",
    "ambiguous_key_error",
    "ambiguous_keys",
    "apply_profile_interface",
    "apply_profile_steps",
    "check_discovered_steps",
    "check_profile",
    "check_profile_steps",
    "discovered_entry",
    "discovered_limit_layers",
    "discovered_keys",
    "discovered_removals",
    "discovered_replaced",
    "discovered_skip",
    "no_test_error",
    "override_step",
    "profile_replaced",
    "skip_choices",
    "skip_effects",
    "static_tests",
    "test_files",
    "step_skip",
    "unmatched_keys",
]

_KEYED = ("limits", "params", "prompts", "auto_answers")
# The maps a profile changes by name; a step's ``roles:`` have no layer beneath the step.
_BY_NAME = (*_KEYED, "roles")
# The words an error names a step's list by (``main`` is the older word for ``steps``).
_LIST_WORDS = ("setup", "steps", "main", "cleanup")

# The fields a ProfileStep may set, by the kind of step it overrides.
_TEST_FIELDS = frozenset(
    {
        "limits", "params", "sweeps", "mocks", "retry", "prompts", "characteristics",
        "connections", "requires", "roles", "description", "auto_answers", "marks",
        "on_fail", "on_error", "timeout_seconds", "skip",
    }
)  # fmt: skip
# An action states no limits of its own.
_ACTION_FIELDS = _TEST_FIELDS - {"limits"}
_CALL_FIELDS = frozenset(
    {
        "params",
        "sweeps",
        "requires",
        "roles",
        "description",
        "on_fail",
        "on_error",
        "timeout_seconds",
        "skip",
    }
)
_PROMPT_FIELDS = frozenset(
    {
        "prompt",
        "params",
        "sweeps",
        "requires",
        "on_fail",
        "on_error",
        "description",
        "auto_answer",
        "skip",
    }
)
# What a discovered test (a plain pytest test) can take: its markers and a skip.
_DISCOVERED_FIELDS = frozenset(
    {
        "limits", "sweeps", "mocks", "retry", "prompts", "characteristics", "connections",
        "marks", "skip",
    }
)  # fmt: skip


def _kind(step: Step) -> tuple[str, frozenset[str]]:
    if isinstance(step, SequenceStepConfig):
        return "a call step", _CALL_FIELDS
    if isinstance(step, PromptStep):
        return "a prompt step", _PROMPT_FIELDS
    if isinstance(step, ActionStep):
        return "an action step", _ACTION_FIELDS
    return "a test step", _TEST_FIELDS


def _error(profile: str, key: str, problem: str, fix: str, field: str | None = None) -> ConfigError:
    return ConfigError(
        field=field or f"steps.{key}", problem=f"profile {profile!r}: {problem}", fix=fix
    )


def _walk(
    sequence: SequenceConfig, file: Path, prefix: str, load_called: Callable[..., Any]
) -> Iterable[tuple[str, Step, SequenceConfig, Path]]:
    """Every step path of *sequence* (calls expanded) with its step and owning sequence."""
    for step in sequence.all_steps:
        path = f"{prefix}{step.name}"
        yield path, step, sequence, file
        if isinstance(step, SequenceStepConfig):
            callee, callee_file = load_called(step, file)
            yield from _walk(callee, callee_file, f"{path}/", load_called)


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
        for step in owner.all_steps:
            path = f"{prefix}{step.name}"
            own = step_skip(path, step, owner.id, profile, name)
            effective = inherited if inherited is not None else own
            if effective is not None:
                choices[path] = effective
            if isinstance(step, SequenceStepConfig):
                callee, callee_file = load_called(step, owner_file)
                below = effective if effective is not None and effective.skips else None
                visit(callee, callee_file, f"{path}/", below)

    visit(sequence, file, "", None)
    return choices


class Laid(NamedTuple):
    """A sequence with a profile's entries over it; ``replaced`` is :func:`profile_replaced`'s."""

    sequence: SequenceConfig
    replaced: dict[str, set[str]]


#: What the top of a profile says about a sequence's run, which a run without one can't apply.
_SEQUENCE_SETTINGS = ("on_fail", "on_error", "timeout_seconds")


def settings_needing_sequence(profile: ProfileConfig) -> list[str]:
    """The settings at the top of *profile* that only a run with a sequence applies (Y333)."""
    return [key for key in _SEQUENCE_SETTINGS if getattr(profile, key) is not None]


def settings_in_words(keys: list[str]) -> tuple[str, str]:
    """*keys* as a message names them, and the verb that goes with their number."""
    quoted = [f"`{key}`" for key in keys]
    if len(quoted) == 1:
        return quoted[0], "needs"
    return f"{', '.join(quoted[:-1])} and {quoted[-1]}", "need"


def check_needs_no_sequence(name: str, profile: ProfileConfig) -> None:
    """Refuse a run without a sequence whose profile sets what only a sequence has (Y333).

    Raises:
        ConfigError: naming the profile's file and every such setting.
    """
    keys = settings_needing_sequence(profile)
    if not keys:
        return
    named, need = settings_in_words(keys)
    pytest_way = " and run `pytest -x`" if "on_fail" in keys else ""
    raise ConfigError(
        file=Layer(profile, name)._file(),
        problem=f"{named} {need} a sequence, and this run has none",
        fix=f"add `sequence:` to the profile, or remove {named}{pytest_way}",
    )


class Layer:
    """One profile, laid over its sequence: the one place a run and a check do it."""

    def __init__(self, profile: ProfileConfig, name: str) -> None:
        self.profile = profile
        self.name = name

    def top(self, sequence: SequenceConfig) -> Laid:
        """The sequence that is run: the profile's ``params:`` and its ``steps:`` over it."""
        return self.called("", apply_profile_interface(self.name, self.profile, sequence))

    def called(self, prefix: str, sequence: SequenceConfig) -> Laid:
        """The steps of the sequence at the call path *prefix* (``""`` or ``call/``) laid over."""
        return Laid(
            apply_profile_steps(sequence, self.profile, prefix, self.name),
            profile_replaced(sequence, self.profile, prefix),
        )

    def blame(self, error: ConfigError, within: str = "") -> ConfigError:
        """*error* naming the profile's file and ``steps.<key>.<field>`` when the profile
        states what it is about, else *error* itself. *within* is the call path of the
        sequence whose step the error's field names.
        """
        if error.judged:
            return error
        error.judged = True
        if error.problem.startswith(f"profile {self.name!r}:"):
            field = error.field
        else:
            field = self._stated(error, within)
            if field is None:
                return error
        file = self._file()
        if file is None:
            return error
        blamed = type(error)(file=file, field=field, problem=error.problem, fix=error.fix)
        blamed.judged = True
        return blamed

    @contextmanager
    def blaming(self, within: str = "") -> Iterator[None]:
        """:meth:`blame` for every error raised inside."""
        try:
            yield
        except ConfigError as exc:
            blamed = self.blame(exc, within)
            if blamed is exc:
                raise
            raise blamed from exc

    def _stated(self, error: ConfigError, within: str) -> str | None:
        """The profile's key for the step field *error* names, when its entry states it."""
        parts = (error.field or "").split(".")
        if len(parts) == 2 and parts[0] == "roles" and parts[1] in self.profile.roles:
            return error.field
        if len(parts) < 2 or parts[0] not in _LIST_WORDS:
            return None
        key, rest = f"{within}{parts[1]}", parts[2:]
        entry = self.profile.steps.get(key)
        if entry is None:
            return None
        limit_stated = rest[:1] == ["limits"] and len(rest) > 1 and rest[1] in entry.limits
        if error.gap_names and not limit_stated:
            # The gap is the profile's when the vectors that fall in it are.
            swept = {"sweeps": swept_names(entry.sweeps), "params": entry.params}
            rest = [f for f, names in swept.items() if error.gap_names & set(names)][:1]
        if not rest and error.param_ref is not None:
            rest = [
                field
                for field in ("params", "sweeps", "limits", "auto_answers", "auto_answer")
                if field in entry.model_fields_set
                and error.param_ref in param_refs(getattr(entry, field))
            ][:1]
        if not rest or rest[0] not in entry.model_fields_set:
            return None
        if rest[0] in _BY_NAME and len(rest) > 1 and rest[1] not in getattr(entry, rest[0]):
            return None
        return ".".join(["steps", key, *rest])

    def _file(self) -> Path | None:
        if self.name == INLINE_NAME:
            return inline_profile_path()
        root = get_project_root() or project_folder() or Path.cwd()
        return find_definition_file(root / "profiles", self.name)


def check_profile_steps(
    name: str,
    profile: ProfileConfig,
    sequence: SequenceConfig,
    file: Path,
    load_called: Callable[..., Any],
) -> None:
    """Every key of ``profile.steps`` names a step of *sequence*, with fields its kind takes.

    A key that resolves to nothing is an error naming where it stopped. Skipping a step that
    another step requires is not an error: the requiring step is skipped at run time.
    """
    if not profile.steps:
        return
    walked = {
        path: (step, owner, owner_file)
        for path, step, owner, owner_file in _walk(sequence, file, "", load_called)
    }
    steps = {path: step for path, (step, _, _) in walked.items()}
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
        _, owner, owner_file = walked[key]
        if isinstance(step, SequenceStepConfig):
            # The call step the entry makes is held to what the file's own call step is.
            made = override_step(step, entry, name, key)
            with Layer(profile, name).blaming(key[: key.rfind("/") + 1]):
                check_calls(owner.model_copy(update={"main": [made]}), owner_file)
        if owner.section_of(step.name) == "cleanup":
            _check_cleanup_entry(name, key, entry)


def _check_cleanup_entry(profile: str, key: str, entry: ProfileStep) -> None:
    """A profile cannot make a cleanup step stop the run or wait for another step."""
    for key_name in ("on_fail", "on_error"):
        if getattr(entry, key_name) == "stop":
            raise _error(
                profile,
                key,
                f"`steps.{key}` is a cleanup step, and every cleanup step runs: "
                f"it cannot say `{key_name}: stop`",
                f"remove `{key_name}:` from the entry",
                field=f"steps.{key}.{key_name}",
            )
    if entry.requires:
        raise _error(
            profile,
            key,
            f"`steps.{key}` is a cleanup step, and every cleanup step runs: it cannot "
            "`requires:` another step",
            CLEANUP_REQUIRES_FIX,
            field=f"steps.{key}.requires",
        )


class KnockOn(NamedTuple):
    """Why a step is skipped at run time without stating a skip: the reason and its origin.

    *origin* is the layer of the choice that began the chain (``"profile"`` or ``"step"``).
    """

    why: str
    origin: Literal["profile", "step"]


class SkipEffects(NamedTuple):
    """What a sequence's skips do beyond the steps that state one, by step path.

    *knock_on*: a step that is skipped at run time because a step it requires (or a call it
    sits in requires) is skipped. *contained*: a step that states ``skip: false`` inside a
    call that is skipped; it does not run, and the reason says why.
    """

    knock_on: dict[str, KnockOn]
    contained: dict[str, str]


def skip_effects(
    name: str,
    profile: ProfileConfig | None,
    sequence: SequenceConfig,
    file: Path,
    load_called: Callable[..., Any],
    choices: dict[str, SkipChoice] | None = None,
) -> SkipEffects:
    """The knock-on skips and contained un-skips of *sequence* under *profile* (Y218 (76), (77)).

    Skipping a step that others require is not an error: each step that requires it is skipped
    at run time with ``requires 'x', which was skipped``. A call counts as skipped when it is
    skipped itself or every step beneath it is, the rule the run-time gate applies to the
    rolled-up outcome. The same walk feeds the profile detail view and ``testerkit validate``;
    *choices* is the already resolved :func:`skip_choices`, when the caller has it.
    """
    if choices is None:
        choices = skip_choices(name, profile, sequence, file, load_called)
    # The skipped step paths, each with the layer of the choice that began its chain.
    dead: dict[str, Literal["profile", "step"]] = {
        path: "profile" if choice.layer == "profile" else "step"
        for path, choice in choices.items()
        if choice.skips
    }
    leaves: dict[str, list[str]] = {}  # a call's path -> the steps beneath it
    knock_on: dict[str, KnockOn] = {}
    contained: dict[str, str] = {}

    def outcome_of(path: str) -> Outcome:
        """The effective outcome of a requirement: SKIPPED when it, or all beneath it, is."""
        under = leaves.get(path)
        if path in dead or (under and all(leaf in dead for leaf in under)):
            return Outcome.SKIPPED
        return Outcome.PASSED

    def origin_of(path: str) -> Literal["profile", "step"]:
        origin = dead.get(path)
        for leaf in leaves.get(path, []):
            origin = origin or dead.get(leaf)
        return origin or "step"

    def visit(
        owner: SequenceConfig, owner_file: Path, prefix: str, inherited: KnockOn | None
    ) -> list[str]:
        applied = Layer(profile, name).called(prefix, owner).sequence if profile else owner
        beneath: list[str] = []
        for original, step in zip(owner.all_steps, applied.all_steps, strict=True):
            path = f"{prefix}{step.name}"
            if path in dead:
                own = step_skip(path, original, owner.id, profile, name)
                if own is not None and not own.skips:
                    call = next(
                        (
                            c
                            for i in range(1, path.count("/") + 1)
                            if (c := "/".join(path.split("/")[:i])) in dead
                        ),
                        path,
                    )
                    contained[path] = f"{choices[path].text} (call {call})"
            else:
                asked: list[str] = []

                def lookup(requirement: str, prefix: str = prefix) -> Outcome:
                    asked.append(f"{prefix}{requirement}")
                    return outcome_of(asked[-1])

                why = unmet_requirement(step_requires(step), lookup)
                if inherited is not None:
                    knock_on[path] = inherited
                    dead[path] = inherited.origin
                elif why is not None:
                    knock_on[path] = KnockOn(why, origin_of(asked[-1]))
                    dead[path] = knock_on[path].origin
            if isinstance(step, SequenceStepConfig):
                callee, callee_file = load_called(step, owner_file)
                leaves[path] = visit(callee, callee_file, f"{path}/", knock_on.get(path))
                beneath.extend(leaves[path])
            else:
                beneath.append(path)
        return beneath

    visit(sequence, file, "", None)
    return SkipEffects(knock_on, contained)


def override_step(step: Step, entry: ProfileStep, profile: str = "", key: str = "") -> Step:
    """*step* with *entry*'s fields laid over it, validated as the step model it is.

    ``limits``, ``params``, ``prompts``, ``auto_answers`` and ``roles`` merge by key (an entry of
    the same name replaces the step's whole); every other field replaces whole. A ``null``
    takes the step's entry away: under ``limits``, ``params`` and ``prompts`` it stays, so the
    removal reaches the layers beneath, and where the step has nothing beneath it, it must
    name an entry of the step.

    A fixed value against a sweep of the same name (Y218 (193)): the entry's value takes its
    name out of the step's sweeps, the entry's sweep replaces the step's value, and within
    the step or the entry the sweep wins.
    """
    update: dict[str, Any] = {}
    taken: set[tuple[str, str]] = set()
    for field in entry.model_fields_set:
        # skip is resolved by step_skip, so the reason can name the file that wrote it.
        if field == "skip":
            continue
        value = getattr(entry, field)
        if field in _BY_NAME:
            own = getattr(step, field, {})
            value = {**own, **value}
            removed = [n for n, v in getattr(entry, field).items() if v is None]
            # A step's roles, and a call's or a prompt step's params, have nothing beneath.
            if field == "roles" or (field == "params" and not isinstance(step, CODE_STEPS)):
                for n in removed:
                    if n not in own:
                        raise _error(
                            profile,
                            key or step.name,
                            f"`{n}: null` removes an entry but the step has no {n!r}",
                            f"delete the `{n}: null` line, or name an entry the step has",
                            field=f"steps.{key or step.name}.{field}.{n}",
                        )
                    del value[n]
            elif field in ("params", "prompts"):
                taken.update((field, n) for n in removed if own.get(n) is not None)
        update[field] = value
    if not update:
        return step
    if entry.model_fields_set & {"params", "sweeps"}:
        names = resolve_names([step_level(step), step_level(entry)])
        if "params" in step.model_fields_set | entry.model_fields_set:
            params = update.get("params", getattr(step, "params", {}))
            update["params"] = {n: v for n, v in params.items() if n not in names.lost}
        if "sweeps" in entry.model_fields_set or names.replaced:
            update["sweeps"] = names.sweeps
    try:
        made = type(step).model_validate({**step.model_dump(exclude_unset=True), **update})
        made._list_word = step.list_word
        made._taken = frozenset(taken)
        under = (getattr(step, "limits", {}),) if "limits" in entry.model_fields_set else ()
        made._under_limits = step._under_limits + under
        return made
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
    lists: dict[str, list[Step]] = {}
    for phase in SECTIONS:
        steps = lists[phase] = []
        for step in getattr(sequence, phase):
            key = f"{prefix}{step.name}"
            entry = profile.steps.get(key)
            steps.append(override_step(step, entry, name, key) if entry is not None else step)
    return sequence.model_copy(update=lists)


def profile_replaced(
    sequence: SequenceConfig, profile: ProfileConfig, prefix: str = ""
) -> dict[str, set[str]]:
    """By step path, the names a profile's fixed value takes out of the sweeps of *sequence*'s
    steps. *sequence* is as written, before :func:`apply_profile_steps`."""
    replaced: dict[str, set[str]] = {}
    for step in sequence.all_steps:
        key = f"{prefix}{step.name}"
        entry = profile.steps.get(key)
        if entry is not None:
            replaced[key] = resolve_names([step_level(step), step_level(entry)]).replaced
    return replaced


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
                f"give `{param}` {kind_phrase(sequence.params[param])}",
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
                "`params`, `requires`, `roles`, `on_fail`, `on_error`, `timeout_seconds` and "
                "prompt steps need a sequence",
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


def _discovered_keys_in_order(
    profile: ProfileConfig, cls_name: str | None, func_name: str, node_id: str
) -> list[str]:
    """The profile keys that name one discovered test: a name key first, a node-id key over it."""
    return sorted(
        discovered_keys(profile, cls_name, func_name, node_id), key=lambda k: _is_node_id(k)
    )


def _discovered_fields(
    profile: ProfileConfig, cls_name: str | None, func_name: str, node_id: str
) -> dict[str, Any]:
    """The fields the profile's entries give one discovered test, merged.

    A name key applies first and a node-id key over it. ``limits`` and ``prompts`` merge by
    name (a ``null`` stays); every other field replaces whole.
    """
    fields: dict[str, Any] = {}
    for key in _discovered_keys_in_order(profile, cls_name, func_name, node_id):
        step = profile.steps[key]
        for field in step.model_fields_set & (_DISCOVERED_FIELDS - {"skip"}):
            value = getattr(step, field)
            if field in ("limits", "prompts"):
                value = {**fields.get(field, {}), **value}
            fields[field] = value
    return fields


# The fields a layer replaces whole (Y79): an entry that states one replaces what the test's
# code gives for it, ``[]`` included (Y218 (194)).
REPLACED_WHOLE = ("sweeps", "mocks", "retry", "characteristics", "connections")


def discovered_replaced(
    profile: ProfileConfig | None, cls_name: str | None, func_name: str, node_id: str
) -> list[str]:
    """The fields of one discovered test's code that the profile's entries replace."""
    if profile is None:
        return []
    fields = _discovered_fields(profile, cls_name, func_name, node_id)
    return [name for name in REPLACED_WHOLE if name in fields]


def discovered_skip(
    profile: ProfileConfig | None, cls_name: str | None, func_name: str, node_id: str, name: str
) -> SkipChoice | None:
    """The ``skip:`` the profile *name* states for one discovered test, or ``None``.

    A stated ``skip: false`` is a choice that does not skip (it lifts the test's own skip).
    """
    if profile is None:
        return None
    choice: SkipChoice | None = None
    for key in _discovered_keys_in_order(profile, cls_name, func_name, node_id):
        stated = profile.steps[key].skip
        if stated is not None:
            choice = SkipChoice("profile", name, stated)
    return choice


def discovered_removals(
    profile: ProfileConfig | None, cls_name: str | None, func_name: str, node_id: str
) -> tuple[list[str], list[str]]:
    """The limit and prompt names a profile removes (``name: null``) from one discovered test."""
    if profile is None:
        return [], []
    fields = _discovered_fields(profile, cls_name, func_name, node_id)
    return (
        sorted(n for n, v in fields.get("limits", {}).items() if v is None),
        sorted(n for n, v in fields.get("prompts", {}).items() if v is None),
    )


def discovered_limit_layers(
    profile: ProfileConfig | None, cls_name: str | None, func_name: str, node_id: str
) -> dict[str, list[MeasurementLimitConfig | None]]:
    """What each of the profile's entries for one discovered test states for a limit, in the
    order they apply; ``None`` for a ``null``."""
    layers: dict[str, list[MeasurementLimitConfig | None]] = {}
    if profile is None:
        return layers
    for key in _discovered_keys_in_order(profile, cls_name, func_name, node_id):
        for name, limit in (getattr(profile.steps[key], "limits", None) or {}).items():
            layers.setdefault(name, []).append(limit)
    return layers


def discovered_entry(
    profile: ProfileConfig | None,
    cls_name: str | None,
    func_name: str,
    node_id: str,
) -> TestEntry:
    """The marker fields a profile gives one discovered test.

    A name key applies first and a node-id key over it. Keyed fields merge by name; the
    rest replace whole.
    """
    entry = TestEntry()
    if profile is None:
        return entry
    fields = _discovered_fields(profile, cls_name, func_name, node_id)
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
    return entry.model_copy(update=fields)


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
    on_file: Callable[[Path, ast.Module | None], None] | None = None,
) -> list[tuple[str | None, str, str]]:
    """Every test the project's test files define, read without importing them.

    Each is ``(class path, function, node id)`` for a top-level test function or a method of a
    test class (``Outer/Inner`` for a class inside a class), with the node id written as pytest
    prints it (no ``[...]``). Parametrized and generated tests appear once under their base name.
    Used to tell a profile key naming a test the run did not collect (narrowed away by a path)
    from one naming no test at all. *on_file* is told every test file and its tree, ``None`` when
    it does not parse.
    """
    tests: list[tuple[str | None, str, str]] = []
    for path in test_files(root, scan=scan, files=files, skip_dirs=skip_dirs):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError, OSError):
            tree = None
        if on_file is not None:
            on_file(path, tree)
        if tree is None:
            continue
        rel = path.relative_to(root).as_posix() if path.is_relative_to(root) else str(path)
        scopes: list[tuple[tuple[str, ...], list[ast.stmt]]] = [((), tree.body)]
        for owners, body in scopes:  # a class inside a class is added as it is met
            for node in body:
                is_def = isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                if is_def and _name_matches(node.name, functions):
                    node_id = "::".join([rel, *owners, node.name])
                    tests.append(("/".join(owners) or None, node.name, node_id))
                elif isinstance(node, ast.ClassDef) and _name_matches(node.name, classes):
                    scopes.append(((*owners, node.name), node.body))
    return tests


def test_files(
    root: Path,
    *,
    scan: Sequence[Path] | None = None,
    files: Sequence[str] = ("test_*.py", "*_test.py"),
    skip_dirs: Sequence[str] = (".*", "build", "dist", "node_modules", "venv", "*.egg"),
) -> Iterator[Path]:
    """The files that :func:`static_tests` reads."""
    for base in scan or [root]:
        for folder, dirs, names in os.walk(base):
            dirs[:] = [d for d in dirs if not _name_matches_glob(d, skip_dirs)]
            for file_name in sorted(names):
                if _name_matches_glob(file_name, files):
                    yield Path(folder) / file_name


def _name_matches_glob(name: str, patterns: Sequence[str]) -> bool:
    return any(fnmatch.fnmatch(name, pat) for pat in patterns)


def ambiguous_key_error(name: str, key: str, nodes: Sequence[str]) -> ConfigError:
    """A key of a profile without a sequence that names several tests."""
    return ConfigError(
        field=f"steps.{key}",
        problem=f"profile {name!r}: `steps.{key}` matches {len(nodes)} tests",
        fix=f"use a node id instead: {', '.join(nodes)}",
    )


def no_test_error(name: str, key: str) -> ConfigError:
    """A key of a profile without a sequence that names no test."""
    return ConfigError(
        field=f"steps.{key}",
        problem=f"profile {name!r}: `steps.{key}` matches no test",
        fix="use a test name, `Class/method`, or a pytest node id; remove the entry "
        "if the test is gone",
    )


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
