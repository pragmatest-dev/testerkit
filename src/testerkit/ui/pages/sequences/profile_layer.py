"""A profile over a sequence, as the sequence editor shows it. No UI code here.

The values come from the run's own :class:`~testerkit.execution.profile_steps.Layer`. This
module only turns its answer back into what a sequence file states, so that the editor reads
both alike.
"""

from __future__ import annotations

import copy
from collections.abc import Callable
from dataclasses import replace
from functools import cached_property, partial
from typing import Any

from pydantic import BaseModel, ConfigDict, TypeAdapter

from testerkit import store
from testerkit.analysis.measured_names import CodeNames, names_in_code
from testerkit.config_errors import ConfigError
from testerkit.editing import Workspace
from testerkit.execution.profile_steps import Layer, override_step, skip_choices, skip_effects
from testerkit.execution.sequence import CodeLayers, in_force, load_called
from testerkit.execution.test_source import source_loader
from testerkit.models.project import ProfileConfig, ProfileStep
from testerkit.models.sequence import SequenceConfig, Step, TestStepConfig
from testerkit.models.test_config import MeasurementLimitConfig
from testerkit.ui.editor.project import folder_contents
from testerkit.ui.editor.values import as_list, as_map

# the fields of an entry that a profile changes name by name
BY_NAME = ("limits", "params", "prompts", "auto_answers", "roles")
SECTIONS = ("setup", "steps", "main", "cleanup")
DEFAULTS = {"on_fail": "continue", "on_error": "stop"}
_CASCADE = ("on_fail", "on_error", "timeout_seconds")
# the fields of an entry that are judged by what a run gets of them
_RUN_FIELDS = (*BY_NAME, "sweeps", "mocks", "retry", "characteristics", "connections", "marks")
_STEP: TypeAdapter[Step] = TypeAdapter(Step)


class ProfileTab(BaseModel):
    """A profile that names the sequence."""

    model_config = ConfigDict(frozen=True)

    name: str
    count: int = 0
    """Its changes: one for each field or named entry of a step, and of the whole run."""
    default: bool = False


class Laid(BaseModel):
    """What a profile makes of a sequence."""

    content: dict[str, Any] = {}
    """What a sequence file would state; empty with an ``error``."""
    profile: ProfileConfig | None = None
    sequence: SequenceConfig | None = None
    """The sequence as it stands."""
    written: dict[str, Any] = {}
    """What the profile's file states."""
    knock_on: dict[str, str] = {}
    """By step path, why a step is skipped that states no skip."""
    error: str = ""


def written_profiles(ws: Workspace) -> dict[str, dict[str, Any]]:
    with ws.reading():
        return folder_contents(ws, "profiles")


def default_name(ws: Workspace) -> str:
    """The profile ``testerkit.yaml`` names as the default. It is read as the file states it,
    so that another profile that does not load hides nothing."""
    try:
        return str(ws.content("project", "testerkit").get("default_profile") or "")
    except ConfigError:
        return ""


def steps_by_name(content: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """The steps of a sequence file's content, by name."""
    return {
        str(as_map(step).get("name")): as_map(step)
        for word in SECTIONS
        for step in as_list(content.get(word))
    }


def entries(written: dict[str, Any]) -> list[tuple[str, str, str, Any]]:
    """What a profile's file states, one for each field or named entry: the step (empty for
    the whole run), the field, the name and the value. The sequence it names and its
    description are not among them."""
    found = []
    for field, value in written.items():
        if field in ("sequence", "description", "steps") or field not in ProfileConfig.model_fields:
            continue
        for name, stated in as_map(value).items() if field in BY_NAME else [("", value)]:
            found.append(("", field, str(name), stated))
    for step, entry in as_map(written.get("steps")).items():
        for field, value in as_map(entry).items():
            for name, stated in as_map(value).items() if field in BY_NAME else [("", value)]:
                found.append((str(step), field, str(name), stated))
    return found


def _nothing(value: Any) -> Any:
    return None if value in ("", [], {}) else value


def alike(one: Any, other: Any) -> bool:
    """Equal and written alike: ``1``, ``1.0`` and ``true`` are three values."""
    return _canon(one) == _canon(other)


def _canon(value: Any) -> str:
    def plain(value: Any) -> Any:
        if isinstance(value, BaseModel):
            value = value.model_dump(mode="json", exclude_defaults=True, exclude_none=True)
        if isinstance(value, dict):
            return sorted((str(k), plain(v)) for k, v in value.items())
        return [plain(v) for v in value] if isinstance(value, list | tuple) else value

    return repr(plain(value))


def code_of(load: Callable[..., Any], step: dict[str, Any]) -> CodeLayers:
    """What the markers of the step's test carry."""
    target = str(step.get("test") or step.get("action") or "")
    if not target:
        return CodeLayers()
    try:
        _, code = load(TestStepConfig.model_validate({"name": "step", "test": target}))
    except (ConfigError, LookupError, ValueError):
        return CodeLayers()  # the check says what is wrong
    return code


class Below:
    """What a profile lies on: a sequence file's content, and the code of its tests."""

    def __init__(
        self,
        content: dict[str, Any],
        code: Callable[[dict[str, Any]], CodeLayers],
        calls: Callable[[str], CodeNames],
    ) -> None:
        """``code`` reads the markers of a step's test, ``calls`` the ``verify`` calls of the
        test a step names."""
        self.content = content
        self.steps = steps_by_name(content)
        self._code = code
        self._calls = calls
        self._read: dict[str, CodeNames] = {}
        self._made: dict[str, tuple[Step, CodeLayers] | None] = {}

    @cached_property
    def top(self) -> SequenceConfig | None:
        """The sequence's defaults, without its steps."""
        held = {k: v for k, v in self.content.items() if k not in SECTIONS}
        try:
            return SequenceConfig.model_validate({**held, "id": "below"})
        except (ConfigError, ValueError):
            return None

    def with_call(self, step: str, code: CodeLayers, name: str) -> CodeLayers | None:
        """``code`` with the limit the test's own call gives for ``name``, which a run takes over
        the marker's when no file states one; ``None`` when the code does not tell."""
        held = self.steps[step]
        target = str(held.get("test") or held.get("action") or "")
        if not target:
            return code
        if target not in self._read:
            self._read[target] = self._calls(target)
        found = self._read[target]
        call = next((n for n in found.names if n.name == name), None)
        if found.problem or (call is None and found.has_built_names):
            return None
        if call is None or not call.own_limit:
            return code
        # ``nominal`` alone judges nothing the same way in a call as in a file
        if call.limit is None or not {"low", "high"} & call.limit.keys():
            return None
        try:
            limit = MeasurementLimitConfig.model_validate(call.limit)
        except (ConfigError, ValueError):
            return None
        return replace(code, limits={**code.limits, name: limit})

    def step(self, name: str) -> tuple[Step, CodeLayers] | None:
        """The step as a run reads it, and its test's markers; ``None`` when it does not read."""
        if name not in self._made:
            held = self.steps[name]
            try:
                self._made[name] = _STEP.validate_python(held), self._code(held)
            except (ConfigError, ValueError):
                self._made[name] = None
        return self._made[name]


def is_same(
    below: Below,
    written: dict[str, Any],
    step: str,
    field: str,
    name: str,
    stated: Any,
) -> bool:
    """Whether a run does the same without the entry ``stated`` of the profile ``written``. A
    step inside a called sequence is never the same, as its file is not looked at."""
    content = below.content
    held = content if not step else below.steps.get(step)
    if held is None or field == "roles" and not step:
        return False
    if step and field in _RUN_FIELDS:
        return _runs_alike(below, written, step, field, name, stated)
    if name:
        found = as_map(held.get(field))
        return name in found and alike(found[name], stated)
    if step and field in DEFAULTS:
        # the step's own setting, else the profile's for the whole run, else the sequence's
        above = written.get(field, content.get(field, DEFAULTS.get(field)))
        return stated == held.get(field, above)
    if not step and field in _CASCADE:
        return stated == content.get(field, DEFAULTS.get(field))
    if field == "skip":
        found = below.step(step)
        lifts = stated is False and (found is None or found[1].skipped)
        return not lifts and (stated or None) == (held.get(field) or None)
    return _nothing(stated) == _nothing(held.get(field))


def _runs_alike(
    below: Below, written: dict[str, Any], step: str, field: str, name: str, stated: Any
) -> bool:
    """:func:`is_same` for what the test's code can give too."""
    found = below.step(step)
    if found is None or below.top is None:
        return False
    model, code = found
    stated_below = name in below.top.limits or name in getattr(model, "limits", {})
    if field == "limits" and not stated_below:
        if (called := below.with_call(step, code, name)) is None:
            return False
        code = called
    entry = dict(as_map(as_map(written.get("steps")).get(step)))
    without = dict(entry)
    if name:
        rest = {n: v for n, v in as_map(entry.get(field)).items() if n != name}
        entry[field] = {**rest, name: stated}
        without[field] = rest
        if not rest:
            del without[field]
    else:
        entry[field] = stated
        without.pop(field, None)
    try:
        runs = [
            in_force(
                below.top,
                override_step(model, ProfileStep.model_validate(layer), key=step),
                code,
            )
            for layer in (entry, without)
        ]
    except (ConfigError, ValueError):
        return False
    if not alike(*runs):
        return False
    if not code.partial and field not in code.unread:
        return True
    # a marker that was not read may give another value, unless the sequence states one
    above = [below.steps[step], below.content]
    return any(name in as_map(p.get(field)) if name else field in p for p in above)


def count(written: dict[str, Any], below: Below) -> int:
    """The changes a profile makes to the sequence of ``below``."""
    return sum(not is_same(below, written, *entry) for entry in entries(written))


def profile_tabs(
    ws: Workspace,
    sequence_id: str,
    files: dict[str, dict[str, Any]] | None = None,
    below: Below | None = None,
) -> list[ProfileTab]:
    """The profiles whose file names the sequence, by name. A file that cannot be parsed
    names nothing. ``files`` and ``below`` are what the profiles and the sequence state, for a
    caller that has read them."""
    default = default_name(ws)
    files = written_profiles(ws) if files is None else files
    if below is None:
        load = source_loader(ws.root)
        below = Below(
            ws.content("sequence", sequence_id),
            partial(code_of, load),
            partial(names_in_code, ws.root),
        )
    return [
        ProfileTab(name=name, count=count(written, below), default=name == default)
        for name, written in sorted(files.items())
        if written.get("sequence") == sequence_id
    ]


def _over(raw: Any, was: Any, now: Any) -> Any:
    """``raw``, what a file states, with what differs between ``was`` and ``now``, the same
    two read as models. What does not differ stays as the file writes it."""
    if alike(was, now):
        return raw
    if not (isinstance(raw, dict) and isinstance(was, dict) and isinstance(now, dict)):
        return now
    made = {}
    for key, value in raw.items():
        if key in now:
            made[key] = _over(value, was.get(key), now[key]) if key in was else now[key]
        elif key not in was:  # the models write it another way
            made[key] = value
    made |= {key: v for key, v in now.items() if key not in raw and not alike(was.get(key, ...), v)}
    return made


def _dump(model: BaseModel) -> dict[str, Any]:
    return model.model_dump(mode="json", exclude_unset=True, by_alias=True)


def lay(
    ws: Workspace,
    sequence_id: str,
    name: str,
    content: dict[str, Any],
    files: dict[str, dict[str, Any]] | None = None,
) -> Laid:
    """The sequence, of which ``content`` is what its file states, with the profile ``name``
    over it, unsaved changes included."""
    written = (written_profiles(ws) if files is None else files).get(name, {})
    with ws.reading():
        try:
            path, _ = store.definition_path("profile", name, ws.root)
            file, _ = store.definition_path("sequence", sequence_id, ws.root)
            profile = store.load_profile(path)
            sequence = store.load_sequence(file)
            layer = Layer(profile, name)
            with layer.blaming():
                top = layer.top(sequence).sequence
                choices = skip_choices(name, profile, sequence, file, load_called)
                effects = skip_effects(name, profile, sequence, file, load_called, choices)
        except ConfigError as exc:
            where = f"{exc.field}: " if exc.field else ""
            said = f"{where}{exc.problem.rstrip('.')}. {exc.fix or ''}".strip()
            return Laid(written=written, error=said)
    made = copy.copy(content)
    if not alike(top.params, sequence.params):
        was, now = _dump(sequence).get("params"), _dump(top).get("params")
        made["params"] = _over(content.get("params") or {}, was or {}, now)
    for word in SECTIONS:
        if word not in content:
            continue
        section = "main" if word == "steps" else word
        steps = []
        for raw, before, after in zip(
            as_list(content[word]),
            getattr(sequence, section),
            getattr(top, section),
            strict=True,
        ):
            if before.name in profile.steps:
                raw = _over(raw, _dump(before), _dump(after))
            choice = choices.get(before.name)
            if choice is not None and choice.layer == "profile":
                raw = {k: v for k, v in as_map(raw).items() if k != "skip"}
                if choice.skips:
                    raw["skip"] = choice.value
            steps.append(raw)
        made[word] = steps
    return Laid(
        content=made,
        profile=profile,
        sequence=sequence,
        written=written,
        knock_on={path: knock.why for path, knock in effects.knock_on.items()},
    )
