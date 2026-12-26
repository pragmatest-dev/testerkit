"""A profile over a sequence, as the sequence editor shows it. No UI code here.

The values come from the run's own :class:`~testerkit.execution.profile_steps.Layer`. This
module only turns its answer back into what a sequence file states, so that the editor reads
both alike.
"""

from __future__ import annotations

import copy
from typing import Any

from pydantic import BaseModel, ConfigDict

from testerkit import store
from testerkit.config_errors import ConfigError
from testerkit.editing import Workspace
from testerkit.execution.profile_steps import Layer, skip_choices, skip_effects
from testerkit.execution.sequence import load_called
from testerkit.models.project import ProfileConfig
from testerkit.models.sequence import SequenceConfig
from testerkit.ui.editor.project import folder_contents
from testerkit.ui.editor.values import as_list, as_map

# the fields of an entry that a profile changes name by name
BY_NAME = ("limits", "params", "prompts", "auto_answers", "roles")
_SECTIONS = ("setup", "steps", "main", "cleanup")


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


def _written(ws: Workspace) -> dict[str, dict[str, Any]]:
    with ws.reading():
        return folder_contents(ws, "profiles")


def default_name(ws: Workspace) -> str:
    """The profile ``testerkit.yaml`` names as the default. It is read as the file states it,
    so that another profile that does not load hides nothing."""
    try:
        return str(ws.content("project", "testerkit").get("default_profile") or "")
    except ConfigError:
        return ""


def count(written: dict[str, Any]) -> int:
    def of(entry: dict[str, Any], skipped: tuple[str, ...] = ()) -> int:
        return sum(
            len(as_map(value)) if key in BY_NAME else 1
            for key, value in entry.items()
            if key not in skipped
        )

    steps = as_map(written.get("steps"))
    stated = {k: v for k, v in written.items() if k in ProfileConfig.model_fields}
    top = of(stated, ("sequence", "description", "steps"))
    return top + sum(of(as_map(entry)) for entry in steps.values())


def profile_tabs(ws: Workspace, sequence_id: str) -> list[ProfileTab]:
    """The profiles whose file names the sequence, by name. A file that cannot be parsed
    names nothing."""
    default = default_name(ws)
    return [
        ProfileTab(name=name, count=count(written), default=name == default)
        for name, written in sorted(_written(ws).items())
        if written.get("sequence") == sequence_id
    ]


def _over(raw: Any, was: Any, now: Any) -> Any:
    """``raw``, what a file states, with what differs between ``was`` and ``now``, the same
    two read as models. What does not differ stays as the file writes it."""
    if was == now:
        return raw
    if not (isinstance(raw, dict) and isinstance(was, dict) and isinstance(now, dict)):
        return now
    made = {}
    for key, value in raw.items():
        if key in now:
            made[key] = _over(value, was.get(key), now[key]) if key in was else now[key]
        elif key not in was:  # the models write it another way
            made[key] = value
    made |= {key: v for key, v in now.items() if key not in raw and was.get(key, ...) != v}
    return made


def _dump(model: BaseModel) -> dict[str, Any]:
    return model.model_dump(mode="json", exclude_unset=True, by_alias=True)


def lay(ws: Workspace, sequence_id: str, name: str, content: dict[str, Any]) -> Laid:
    """The sequence, of which ``content`` is what its file states, with the profile ``name``
    over it, unsaved changes included."""
    written = _written(ws).get(name, {})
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
    if top.params != sequence.params:
        was, now = _dump(sequence).get("params"), _dump(top).get("params")
        made["params"] = _over(content.get("params") or {}, was or {}, now)
    for word in _SECTIONS:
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
