"""What the sequence editor shows and what each of its actions changes. No UI code here.

A sequence being edited may not load, so this works on what the file states. Whether the
result is a sequence is for the loader and ``validate`` to say.
"""

from __future__ import annotations

import copy
import inspect
from collections import Counter
from collections.abc import Callable, Collection
from collections.abc import Sequence as Listed
from functools import cached_property, partial
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from testerkit import store
from testerkit.analysis.measured_names import names_in_code
from testerkit.cli.validate_profiles import NOT_COUNTED
from testerkit.config_errors import ConfigError
from testerkit.editing import Edit, RenameKey, Workspace
from testerkit.execution.profile_steps import skip_effects
from testerkit.execution.sequence import (
    CodeLayers,
    InCode,
    StepVectors,
    StepWarning,
    is_output_ref,
    load_called,
    without_names,
)
from testerkit.execution.test_source import (
    TestFunction,
    TestSource,
    module_file,
    read_source,
    source_loader,
)
from testerkit.models.part import PartDefinition
from testerkit.models.project import ProfileConfig
from testerkit.models.sequence import TestStepConfig
from testerkit.models.test_config import is_param_ref
from testerkit.ui.editor.project import folder_contents
from testerkit.ui.editor.sweeps import value_text
from testerkit.ui.editor.values import (
    Refused,
    as_list,
    as_map,
    count_text,
    fitted_name,
    typed,
    typed_words,
    unit_text,
)
from testerkit.ui.pages.sequences import params, profile_layer, question, sweeps
from testerkit.ui.pages.sequences.library import Offer
from testerkit.ui.pages.sequences.limits import (
    IN_TEST,
    UNJUDGED,
    LimitEdits,
    Measure,
    Unwritten,
    entry_measure,
    flow,
    layers_said,
    measures,
)
from testerkit.ui.pages.sequences.limits import (
    said as limit_words,
)
from testerkit.ui.pages.sequences.references import (
    Fits,
    Profiles,
    answers_of,
    keys_in_step,
    needs_of,
)
from testerkit.ui.pages.sequences.sweeps import SequenceSweepEdits

_SECTIONS = {"setup": "Setup", "main": "Main", "cleanup": "Cleanup"}
_NO_EFFECT = "no effect: the sequence sweeps it"
_SAME = "same as the sequence"
_OWN = {"limits": "limit", "sweeps": "sweep", "params": "param"}
_SHOWN_KINDS: dict[str, Literal["test", "action", "call", "prompt"]] = {
    "test": "test",
    "action": "action",
    "sequence": "call",
    "prompt": "prompt",
}
# what a key is called on the page, where it is not the key itself
_SAID = {
    "requires": "needs",
    "reserve": "reserved",
    "timeout_seconds": "timeout",
    "skip": "skip reason",
    "test_phase": "phase",
    "use_auto_answers": "auto answers",
}
TEST_CODE = "test code"
"""The source of a value that a marker of the test gives."""
SKIPPED = "Skipped for now"
"""The reason a skip of the bar of picked steps writes."""
# what a call step may hold, besides its name
_CALL_KEYS = frozenset(
    {"sequence", "params", "sweeps", "requires", "roles", "description", "on_fail",
     "on_error", "skip"}
)  # fmt: skip
# the fields of a step with no control of their own
_ALSO = ("mocks", "marks", "prompts", "characteristics", "auto_answers", "roles")
_ALSO_LIMIT = (
    "bands",
    "callable",
    "guardband_pct",
    "guardband_abs",
    "comparator",
    "spec_ref",
    "tolerance_abs",
)
_ALSO_SEQUENCE = ("limits", "mocks", "marks", "prompts", "auto_answers")


class Chip(BaseModel):
    """A short mark of what a step is set to."""

    model_config = ConfigDict(frozen=True)

    key: str = ""
    """The field it is of, empty for what the check says."""
    text: str
    title: str = ""
    """The whole of it, where the text is not."""
    tone: str = ""
    was: str = ""
    """On a profile's tab, what the sequence has in its place."""


class Row(BaseModel):
    """One step, as a line of the list."""

    model_config = ConfigDict(frozen=True)

    name: str
    section: str
    kind: Literal["test", "action", "call", "prompt"]
    runs: str
    """The test, or the sequence, the step runs."""
    measures: list[Measure] = []
    no_limits: str = ""
    """What stands in place of measurements and limits, for a step that has none."""
    chips: list[Chip] = []
    skipped: bool = False
    loops: bool = False
    """Whether a sweep runs the step more than once."""


class Change(BaseModel):
    """One thing a profile's file states."""

    model_config = ConfigDict(frozen=True)

    step: str = ""
    """The row it is in; empty for the whole run."""
    key: str = ""
    """The key of the profile's entry under ``steps:``, such as ``call/step``."""
    field: str
    name: str = ""
    """The entry of the field, for one that is changed name by name."""
    label: str
    was: str = ""
    now: str
    note: str = ""
    """Why it changes nothing."""


class Section(BaseModel):
    model_config = ConfigDict(frozen=True)

    key: str
    title: str
    names: list[str]


class Project:
    """What the sequence editor needs of the project's other files, unsaved changes
    included."""

    def __init__(
        self,
        workspace: Workspace,
        sequence_id: str = "",
        source: Callable[[Path], TestSource] = read_source,
    ) -> None:
        self.workspace = workspace
        self.root = workspace.root
        self.sequence_id = sequence_id
        self.source = source
        """How a test file is read."""
        with workspace.reading():
            self.parts: list[PartDefinition] = sorted(
                store.scan_parts(project_root=self.root).items, key=lambda p: p.id or ""
            )
            fixtures = store.scan_fixtures(project_root=self.root).items
            stations = store.scan_stations(project_root=self.root).items
        self.fixtures = sorted(f.id for f in fixtures if f.id)
        self.stations = sorted(s.id for s in stations if s.id)
        self.specs: dict[str, str] = {}
        """The specs of the project's parts, each with its unit."""
        for part in self.parts:
            for name, spec in part.characteristics.items():
                self.specs.setdefault(name, str(spec.unit or ""))
        self.connections = sorted(
            {
                name
                for fixture in fixtures
                for site in range(len(fixture.sites) or 1)
                for name in _wires(fixture, site)
            }
        )
        self.roles = sorted({role for station in stations for role in station.instruments})

    @cached_property
    def sequences(self) -> tuple[dict[str, dict[str, Any]], set[str]]:
        """What the project's other sequences state, and the names of those that load."""
        with self.workspace.reading():
            stated = folder_contents(self.workspace, "sequences", but=self.sequence_id)
            loaded = {s.id for s in store.scan_sequences(project_root=self.root).items if s.id}
        return stated, loaded

    def named_by(self, id: str) -> list[str]:
        """The places that name the sequence, which a rename would break."""
        ws = self.workspace
        found = [
            f"sequences/{name}"
            for name, content in folder_contents(ws, "sequences").items()
            if name != id and id in _called(content)
        ]
        found += [
            f"profiles/{name}"
            for name, content in folder_contents(ws, "profiles").items()
            if content.get("sequence") == id
        ]
        with ws.reading():
            try:
                project = store.load_project_config(self.root)
            except ConfigError:
                return found
        if project.default_sequence == id:
            found.append("testerkit.yaml")
        return found


def _wires(fixture: Any, site: int) -> list[str]:
    try:
        return list(fixture.site_connections(site))
    except ConfigError:
        return []


def _called(content: dict[str, Any]) -> set[str]:
    steps = [s for k in ("setup", "steps", "main", "cleanup") for s in as_list(content.get(k))]
    return {str(as_map(s).get("sequence")) for s in steps if "sequence" in as_map(s)}


class Sequence:
    """One sequence file as it stands, with its unsaved changes; with ``layer``, what that
    profile makes of it, and ``base`` the sequence itself."""

    def __init__(
        self,
        workspace: Workspace,
        id: str,
        project: Project,
        *,
        layer: str = "",
        unwritten: Unwritten | None = None,
        recorded: dict[str, set[str]] | None = None,
        content: dict[str, Any] | None = None,
        files: dict[str, dict[str, Any]] | None = None,
        base: Sequence | None = None,
        alone: bool = False,
    ) -> None:
        """``base`` is the sequence itself where the caller has read it, for one of several
        profiles. ``alone`` is the sequence as what a profile lies on: no other profile, the
        default one included, gives it a value."""
        self.ws, self.id, self.project = workspace, id, project
        self.alone = alone
        self.layer = layer
        self.base: Sequence | None = None
        self.laid = profile_layer.Laid()
        self._files = files
        """What the profiles state, when the caller has read them."""
        if layer:
            self.base = base or Sequence(
                workspace, id, project, recorded=recorded, content=content, alone=True
            )
            self.laid = profile_layer.lay(workspace, id, layer, self.base.all, files)
        self.error = self.laid.error
        self._default_problem = ""
        self.unwritten = unwritten or Unwritten()
        self.recorded = recorded or {}
        """Past results' names, by step."""
        self.layers_of: dict[str, dict[str, list[tuple[str, Any]]]] = {}
        if layer:
            content = self.laid.content
        elif content is None:
            content = workspace.content("sequence", id)
        self.knock_on = self.laid.knock_on if layer else self._knock_on(content)
        self.all: dict[str, Any] = content
        self.word = "main" if "main" in self.all else "steps"
        self._load = source_loader(workspace.root, read=project.source)
        self._code: dict[str, CodeLayers] = {}
        self.steps: dict[str, dict[str, Any]] = {}
        self.paths: dict[str, tuple[str, int]] = {}
        self.rows: dict[str, Row] = {}
        self.names: dict[str, list[str]] = {}
        for key in _SECTIONS:
            word = self.word_of(key)
            names = self.names[key] = []
            for index, step in enumerate(as_list(self.all.get(word))):
                step = as_map(step)
                name = str(step.get("name") or f"{word} {index + 1}")
                self.steps[name] = step
                self.paths[name] = (word, index)
                names.append(name)
                self.rows[name] = self._row(name, key, step)
        beside = any(self.names[key] for key in _SECTIONS if key != "main")
        self.sections = [
            Section(
                key=k,
                title="Steps" if k == "main" and not beside else _SECTIONS[k],
                names=self.names[k],
            )
            for k in _SECTIONS
        ]

    def word_of(self, section: str) -> str:
        """The key of the file that holds the list of a section."""
        return self.word if section == "main" else section

    def earlier(self, name: str) -> list[str]:
        """The steps one can need: those before it, but none for a cleanup step."""
        if self.rows[name].section == "cleanup":
            return []
        names = list(self.rows)
        return names[: names.index(name)]

    @cached_property
    def given_by(self) -> tuple[str, ProfileConfig | None]:
        """The profile whose values a run of what is shown gets."""
        if self.layer:
            return self.layer, self.laid.profile
        return ("", None) if self.alone else self.default_profile

    @property
    def default_problem(self) -> str:
        """Why the default profile cannot be read; empty when it can, or there is none."""
        _ = self.default_profile  # reading it finds the problem
        return self._default_problem

    @cached_property
    def default_profile(self) -> tuple[str, ProfileConfig | None]:
        """The default profile's name, and the profile when it loads and runs this sequence."""
        name = profile_layer.default_name(self.ws)
        if not name:
            return "", None
        with self.ws.reading():
            try:
                path, _ = store.definition_path("profile", name, self.ws.root)
                profile = store.load_profile(path)
            except (OSError, ConfigError) as exc:
                how = "does not exist" if isinstance(exc, OSError) else "does not load"
                self._default_problem = (
                    f"The default profile `{name}` {how}. It is set in testerkit.yaml "
                    "as `default_profile`."
                )
                return name, None
        return name, profile if profile.sequence == self.id else None

    def _knock_on(self, content: dict[str, Any]) -> dict[str, str]:
        """By step path, why a run skips a step that states no skip."""
        steps = [s for key in (*_SECTIONS, "steps") for s in as_list(content.get(key))]
        if not any(as_map(s).get("requires") for s in steps):
            return {}  # only `requires` passes a skip on: no need to load the file again
        with self.ws.reading():
            try:
                path, _ = store.definition_path("sequence", self.id, self.ws.root)
                sequence = store.load_sequence(path)
                effects = skip_effects("", None, sequence, path, load_called)
            except (OSError, ConfigError, ValueError):
                return {}  # the check says what is wrong
        return {step: knock.why for step, knock in effects.knock_on.items()}

    def at(self, field: str) -> str:
        """The step a problem is in, from its field; empty for the file."""
        parts = field.split(".")
        for i, part in enumerate(parts):
            if part not in ("setup", "steps", "main", "cleanup") or i + 1 == len(parts):
                continue
            following = parts[i + 1]
            if following in self.steps:
                return following
            if following.isdigit():
                word = self.word if part in ("steps", "main") else part
                for name, path in self.paths.items():
                    if path == (word, int(following)) and i + 3 >= len(parts):
                        return name
        return ""

    # -- one step

    def _row(self, name: str, section: str, step: dict[str, Any]) -> Row:
        kind = next((k for k in _SHOWN_KINDS if k in step), "test")
        runs = "" if kind == "prompt" else str(step.get(kind) or "")
        code = self.layers(step) if kind in ("test", "action") else CodeLayers()
        prompt = as_map(step.get("prompt"))
        found: list[Measure] = []
        nothing = {
            "action": "does something, judges nothing",
            "call": f"runs {runs}, which has its own limits",
            "prompt": "judged by its answer" if "limit" in prompt else "asks the operator",
        }.get(_SHOWN_KINDS[kind], "")
        if kind == "test":
            found, self.layers_of[name] = measures(self, name, step, runs, code)
        loops = bool(
            step.get("sweeps") or self.all.get("sweeps") or code.sweeps or code.parametrize
        )
        return Row(
            name=name,
            section=section,
            kind=_SHOWN_KINDS[kind],
            runs=runs,
            measures=found,
            no_limits=nothing,
            chips=self._chips(name, step, code),
            skipped=bool(step.get("skip"))
            or name in self.knock_on
            or self._skipped_in_code(name, step, code),
            loops=loops,
        )

    def retry_of(self, step: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        """The retry a run gives the step, and whether the test's code is where it is from."""
        for place in (step, self.all):
            if "retry" in place:
                return as_map(place["retry"]), False
        found = self.layers(step).in_code("retry")
        return as_map(found.value), found != InCode()

    def connections_of(self, step: dict[str, Any]) -> tuple[Any, bool]:
        """The connections a run gives the step, and whether the test's code is where they are
        from."""
        if "connections" in step:
            return step["connections"], False
        found = self.layers(step).in_code("connections")
        return found.value, found != InCode()

    def unread(self, step: dict[str, Any], field: str) -> str | None:
        """Where the test's code sets the field of the step in a way that cannot be read, empty
        where that is not known; ``None`` when what a run has of it is known."""
        # mocks, prompts and params are added to name by name, so a stated one leaves the rest
        if field in ("retry", "connections", "sweeps") and field in step:
            return None
        if field == "retry" and field in self.all:
            return None
        return self.layers(step).in_code(field).unread

    def function(self, ref: str) -> TestFunction | None:
        """The function a step's ``test:`` or ``action:`` names, when its file shows it."""
        target, _, rest = ref.partition("::")
        try:
            file = module_file(target, self.ws.root)
            if file is None:
                return None
            function, certain = self.project.source(file).find(target, rest)
        except (LookupError, OSError, SyntaxError, ValueError):
            return None  # the check says what is wrong
        return function if certain else None

    def layers(self, step: dict[str, Any]) -> CodeLayers:
        """What the markers of the step's test carry."""
        target = str(step.get("test") or step.get("action") or "")
        if target not in self._code:
            self._code[target] = profile_layer.code_of(self._load, step)
        return self._code[target]

    @cached_property
    def below(self) -> profile_layer.Below:
        """What a profile lies on, when this is the sequence itself."""
        calls = partial(names_in_code, self.ws.root, read=self.project.source)
        return profile_layer.Below(self.all, self.layers, calls)

    def _skipped_in_code(self, name: str, step: dict[str, Any], code: CodeLayers) -> bool:
        """Whether the test's code skips the step: a stated ``skip`` replaces it, also ``false``."""
        over = as_map(as_map(self.laid.written.get("steps")).get(name)) if self.layer else {}
        return code.skipped and "skip" not in {**step, **over}

    def _chips(self, name: str, step: dict[str, Any], code: CodeLayers) -> list[Chip]:
        """The marks of a step, the most important first."""
        found = []
        skip = step.get("skip")
        if why := self.knock_on.get(name):
            needed = why.split("'")[1]
            found.append(Chip(key="skip", text=f"skipped with {needed}", title=why))
        elif skip and str(skip).strip():
            found.append(Chip(key="skip", text="skipped" if skip is True else f"skipped: {skip}"))
        elif self._skipped_in_code(name, step, code):
            found.append(Chip(key="skip", text="skipped", title=TEST_CODE))
        if "prompt" in step:
            kind = str(as_map(step.get("prompt")).get("prompt_type") or "confirm")
            found.append(Chip(key="prompt", text=kind))
        swept = {n for layer in as_list(step.get("sweeps")) for n in as_map(layer)}
        given = []
        for param, value in as_map(step.get("params")).items():
            if param in swept:
                continue
            ref = as_map(value)
            if "param" in ref:
                given.append(f"{param} = {ref['param']}")
            elif "output" in ref:
                given.append(f"{param} from {ref['output']}")
            else:
                given.append(f"{param} {flow(value)}")
        if len(given) > 1:
            found.append(Chip(key="params", text=f"{len(given)} params", title=", ".join(given)))
        else:
            found += [Chip(key="params", text=text) for text in given]
        retry, from_code = self.retry_of(step)
        if (where := self.unread(step, "retry")) is not None:
            found.append(Chip(key="retry", text=f"retry {IN_TEST}", title=where))
        elif retries := retry.get("max_retries"):
            title = TEST_CODE if from_code else ""
            found.append(Chip(key="retry", text=f"retry {retries}×", title=title))
        if step.get("on_fail") == "stop":
            found.append(Chip(key="on_fail", text="on fail stop"))
        if step.get("on_error") == "continue":
            found.append(Chip(key="on_error", text="on error continue"))
        return found

    # -- what a profile changes

    @cached_property
    def changes(self) -> list[Change]:
        """What the file of the profile states, one for each field or named entry, each with
        what it was and what it is now."""
        base, profile = self.base, self.laid.profile
        if base is None or profile is None:
            return []
        found = []
        for key, field, name, stated in profile_layer.entries(self.laid.written):
            step, _, inner = key.partition("/")
            same = profile_layer.is_same(base.below, self.laid.written, key, field, name, stated)
            if not key:
                found.append(self._top_change(field, name, stated, same))
            elif inner:  # a step inside a called sequence, which has no row here
                label = f"{inner}: {name or _said(field)}"
                found.append(
                    Change(
                        step=step,
                        key=key,
                        field=field,
                        name=name,
                        label=label,
                        now=self._stated_words(field, name, stated),
                    )
                )
            elif step in base.steps:
                found.append(self._step_change(step, field, name, same))
        return found

    def _stated_words(self, field: str, name: str, stated: Any) -> str:
        """What the profile writes for a step inside a call, which has no row to read."""
        if field != "limits":
            return _emptied(field, stated) or flow(stated)
        return limit_words(entry_measure(self, name, stated))

    def _top_change(self, field: str, name: str, stated: Any, same: bool) -> Change:
        assert self.base is not None
        note = ""
        if field == "params":
            was = _words(as_map(self.base.all.get("params")).get(name))
            if name in params.swept_keys(self.base.all.get("sweeps")):
                note = _NO_EFFECT
        elif field in profile_layer.DEFAULTS:
            was = str(self.base.all.get(field) or profile_layer.DEFAULTS[field])
        else:
            was = _words(self.base.all.get(field))
        now = _words(stated)
        if not note and same:
            note = _SAME
        return Change(
            field=field, name=name, label=name or _said(field), was=was, now=now, note=note
        )

    def _step_change(self, step: str, field: str, name: str, same: bool) -> Change:
        assert self.base is not None
        was = self.base.value(step, field, name)
        now = self.value(step, field, name)
        note = ""
        if field == "params" and name in self._swept(step):
            note = _NO_EFFECT
        elif same:
            note = _SAME
        if field == "limits" and (dead := self._dead(step, name)):
            was, note = "", f"no effect: {dead}"
            said = layers_said(self, step, name)
            now = next(s.words for s in said if s.who == self.layer)
        label = name or _said(field)
        return Change(
            step=step, key=step, field=field, name=name, label=label, was=was, now=now, note=note
        )

    def _dead(self, step: str, name: str) -> str:
        """Why the profile's limit of a measurement has no effect, if it has none."""
        return next((m.dead for m in self.rows[step].measures if m.name == name), "")

    def _swept(self, step: str) -> set[str]:
        held = self.steps[step]
        own = params.swept_keys(held.get("sweeps"))
        return own | params.swept_keys(self.all.get("sweeps"))

    def loops_said(self, step: str | None) -> str:
        """The swept names of a step, or of the whole sequence, with their values."""
        held = None if step is None else self.steps[step]
        if held is not None and self.unread(held, "sweeps") is not None:
            return IN_TEST
        said = [
            " with ".join(
                f"{s.name}: {s.text if s.values is None else ', '.join(map(value_text, s.values))}"
                for s in loop
            )
            for loop in sweeps.loops(self, step)
        ]
        if held is not None and "sequence" not in held:
            # the test's parametrize sweeps too, whatever sweeps the step states
            said += self._parametrized(held)
        return "; ".join(said)

    def _parametrized(self, held: dict[str, Any]) -> list[str]:
        """The loops a ``parametrize`` of the test adds to a step's, in words."""
        code = self.layers(held)
        if "parametrize" in code.unread:
            return [IN_TEST]
        taken = {n for n, v in as_map(held.get("params")).items() if v is not None}
        taken |= params.swept_keys(held.get("sweeps"))
        return [
            " with ".join(
                f"{name}: {', '.join(map(value_text, values))}"
                for name, values in layer.root.items()
            )
            for layer in without_names(code.parametrize, taken)
        ]

    def value(self, step: str, field: str, name: str) -> str:
        """What a step has for one field, or for one name of a field, in words."""
        held = self.steps[step]
        fields = ("retry", "connections", "sweeps", "mocks", "prompts")
        if field in fields and self.unread(held, field) is not None:
            return IN_TEST
        if field == "connections":
            connections = self.connections_of(held)[0]
            return _emptied(field, connections) or _words(connections)
        if field == "params" and name not in as_map(held.get("params")):
            # a sweep of the code gives it, which no line of the params shows
            if self.unread(held, "sweeps") is not None:
                return IN_TEST
            for loop in sweeps.loops(self, step):
                for swept in loop:
                    if swept.name == name and swept.values is not None:
                        return ", ".join(map(value_text, swept.values))
        if field == "sweeps":
            return self.loops_said(step) or "none"
        if field == "limits":
            found = next((m for m in self.rows[step].measures if m.name == name), None)
            return "" if found is None else limit_words(found)
        if field == "params":
            line = next((p for p in params.step_params(self, step).lines if p.name == name), None)
            if line is None:
                return ""
            # one that stands for a param of the sequence, as the list of steps writes it
            return f"= {line.text}" if line.linked else line.said or line.text or line.default
        if field == "retry":
            return str(self.retry_of(held)[0].get("max_retries") or "no")
        if field in profile_layer.DEFAULTS:
            return str(held.get(field) or self.all.get(field) or profile_layer.DEFAULTS[field])
        if field == "skip":
            skip = held.get("skip")
            return "yes" if skip is True else str(skip or "no")
        if name:
            return _words(as_map(held.get(field)).get(name))
        return _words(held.get(field))

    def own_line(self, step: str) -> str:
        """The line of a step that the default profile changes, so that nobody takes the
        file's value for the one a run uses. Empty for a step it leaves as it is."""
        name, written = self._default_written
        if not written or step not in self.steps:
            return ""
        held = self.steps[step]
        inner = f"{step}/"
        fields = set()
        for where, field, entry, stated in profile_layer.entries(written):
            if where.startswith(inner):
                fields.add(field)
            elif where not in (step, ""):
                continue
            elif profile_layer.is_same(self.below, written, where, field, entry, stated):
                continue
            elif where:
                fields.add(field)
                if field == "params" and entry in params.swept_keys(held.get("sweeps")):
                    fields.add("sweeps")  # the value ends the sweep
            elif field == "params" and refers(held, entry):
                fields.add("params")
        if not fields:
            return ""
        order = ["limits", "sweeps", "params"]
        ordered = sorted(fields, key=lambda f: (order.index(f) if f in order else 9, f))
        words = ", ".join(_OWN.get(f) or _said(f) for f in ordered)
        return f"Own {words}: {name}"

    @cached_property
    def _default_written(self) -> tuple[str, dict[str, Any]]:
        """The default profile's name and what it states, when it runs this sequence."""
        name, profile = self.default_profile
        if profile is None:
            return name, {}
        files = self._files
        if files is None:
            files = profile_layer.written_profiles(self.ws)
        return name, files.get(name, {})

    # -- another test

    def fits(self, offer: Offer) -> Fits:
        """What of a step's settings the test or sequence of ``offer`` can take."""
        if offer.kind == "call":
            with self.ws.reading():
                called = folder_contents(self.ws, "sequences").get(offer.ref, {})
            return Fits(
                fields=_CALL_KEYS,
                arguments=set(as_map(called.get("params"))),
                sweeps=set(as_map(called.get("params"))),
                roles=set(as_list(called.get("roles"))) or None,
            )
        try:
            loaded = TestStepConfig.model_validate({"name": "step", "test": offer.ref})
            func, code = self._load(loaded)
        except (ConfigError, LookupError, ValueError):
            func, code = None, CodeLayers(partial=True)
        arguments = None if func is None else set(inspect.signature(func).parameters)
        sweeps = None if arguments is None or "vectors" in arguments else arguments
        found = names_in_code(self.ws.root, offer.ref, read=self.project.source)
        measured = {n.name for n in found.names} | set(code.limits)
        known = bool(measured) and not (found.has_built_names or found.problem or code.partial)
        return Fits(
            fields=None,
            arguments=arguments,
            sweeps=sweeps,
            roles=arguments,
            limits=set() if offer.kind == "action" else measured if known else None,
            prompts=None if code.partial else set(code.prompts),
        )

    # -- what has no control

    def also(self, name: str | None) -> list[str]:
        """What the file states that the panel has no control for."""
        if name is None:
            return [f"{k}: {flow(self.all[k])}" for k in _ALSO_SEQUENCE if k in self.all]
        step, row = self.steps[name], self.rows[name]
        lines = [f"{k}: {flow(step[k])}" for k in _ALSO if k in step]
        retry = as_map(step.get("retry"))
        lines += [f"retry {k}: {flow(retry[k])}" for k in ("delay_seconds", "when") if k in retry]
        if row.kind == "prompt":
            prompt = as_map(step.get("prompt"))
            asked = question.question_of(self, name)
            shown = asked.editable or asked.judged_text.endswith("Set in the file.")
            keys = ("timeout_seconds",) if shown else ("timeout_seconds", "limit")
            lines += [f"{k}: {flow(prompt[k])}" for k in keys if k in prompt]
            lines += [f"{k}: {flow(step[k])}" for k in ("level", "auto_answer") if k in step]
        if row.section == "cleanup":
            hidden = ("on_fail", "on_error", "requires")
            lines += [f"{k}: {flow(step[k])}" for k in hidden if k in step]
        if isinstance(step.get("connections"), dict):
            lines.append(f"connections: {flow(step['connections'])}")
        for measure, limit in as_map(step.get("limits")).items():
            entry = as_map(limit)
            lines += [f"limits {measure} {k}: {flow(entry[k])}" for k in _ALSO_LIMIT if k in entry]
        return lines


def _same(one: Any, other: Any) -> bool:
    """Equal and written alike: ``1``, ``1.0`` and ``true`` are three values."""
    return repr(one) == repr(other)


def param_value(sequence: Sequence, step: str | None, text: str) -> Any:
    """What typed text gives a param. In a step, a bare name of a sequence param links to it,
    and the words of an earlier answer take that answer."""
    if step is not None:
        if text in as_map(sequence.all.get("params")):
            return {"param": text}
        for asked in params.questions(sequence, step):
            if text == params.answer_text(asked):
                return {"output": asked}
    return typed(text)


def unique_name(name: str, taken: Collection[str]) -> str:
    found, number = name, 2
    while found in taken:
        found, number = f"{name}_{number}", number + 1
    return found


def refers(value: Any, param: str) -> bool:
    """Whether ``{param: <param>}`` stands anywhere in what a file holds."""
    if is_param_ref(value):
        return value["param"] == param
    if isinstance(value, dict):
        value = list(value.values())
    return isinstance(value, list) and any(refers(item, param) for item in value)


def summary(row: Row) -> str:
    """A step's limits in a few words, for a narrow screen."""
    if row.no_limits or not row.measures:
        return ""
    if len(row.measures) > 1:
        said = count_text(len(row.measures), "measurement")
        shown = row.measures
        bare = sum(m.text.startswith(UNJUDGED) or not (m.low or m.high or m.text) for m in shown)
        return f"{said}, {bare} without limit" if bare else said
    return limit_words(row.measures[0])


def short_warnings(step: str, found: Listed[StepWarning]) -> list[str]:
    """What the panel and the row of ``step`` say of its warnings. The step is known there, so
    it is named only for a step inside a call."""
    unfilled: dict[str, list[str]] = {}
    lines = []
    for warning in found:
        inner = warning.step.removeprefix(step).removeprefix("/")
        lead = f"{inner}: " if inner else ""
        if warning.argument:
            unfilled.setdefault(lead, []).append(f"`{warning.argument}`")
        else:
            if warning.problem.startswith("action "):
                said = f"takes `verify`, so it judges; the verdict counts. {warning.fix}."
            else:
                fix = warning.fix[:1].upper() + warning.fix[1:]
                said = f"{warning.problem}. {fix}."
            lines.append(lead + (said if inner else said[:1].upper() + said[1:]))
    for lead, names in unfilled.items():
        if len(names) == 1:
            said = f"{names[0]} gets no value: no fixture with that name was found."
        else:
            listed = f"{', '.join(names[:-1])} and {names[-1]}"
            said = f"{listed} get no value: no fixtures with those names were found."
        lines.append(f"{lead}{said}")
    return lines


def short_chip(text: str) -> str:
    """What a chip that is wider than its column says instead; empty when it has no shorter
    words."""
    if text.startswith("skipped:"):
        return "skipped"
    return "not counted" if text.startswith("counted once") else ""


def layer_chips(was: Row, now: Row) -> list[Chip]:
    """The chips of a step on a profile's tab: one that differs from the sequence's says what
    was there."""
    before = {key: ", ".join(c.text for c in was.chips if c.key == key) for key in
              dict.fromkeys(c.key for c in was.chips)}  # fmt: skip
    found = []
    for chip in now.chips:
        old = before.pop(chip.key, "")
        changed = chip.text != old
        found.append(chip.model_copy(update={"was": old, "tone": "act"}) if changed else chip)
    found += [Chip(key=key, text="none", was=old, tone="act") for key, old in before.items()]
    return found


def retry_entry(below: Sequence, step: str | None, value: str) -> dict[str, Any]:
    """A ``retry:`` to write where none is stated yet. It replaces the whole of what holds
    beneath, the test code's included, so the delay and the condition of that come along."""
    held = below.retry_of(below.steps[step])[0] if step else as_map(below.all.get("retry"))
    kept = {k: v for k, v in held.items() if k in ("delay_seconds", "when")}
    return {"max_retries": int(value), **kept}


def count_chip(
    count: StepVectors | None, *, loops: bool, pending: bool, broken: bool
) -> tuple[str, str] | None:
    """The vector count of a step and its tone, from what ``Workspace.check`` counted."""
    if count is not None and count.total is not None and not (loops or count.levels):
        return None
    if count is None and not loops:
        return None
    if broken and not (pending and count is not None):
        return "counted once the problem is corrected", ""
    if count is None and pending:
        return "counting vectors", "stale"
    if count is None or count.total is None:
        return "not counted", "stale" if pending else ""
    return count_text(count.total, "vector"), "stale" if pending else "act"


def layer_count(
    row: Row,
    before: Row | None,
    count: StepVectors | None,
    base_count: StepVectors | None,
    *,
    pending: bool,
    broken: bool,
    base_broken: bool,
) -> Chip | None:
    """The vector count of a step under a profile, and what the sequence has where it is
    another. ``before`` is the sequence's row."""
    said = count_chip(count, loops=row.loops, pending=pending, broken=broken)
    if base_broken and row.loops:
        return Chip(key="count", text=NOT_COUNTED)
    was = before and count_chip(base_count, loops=before.loops, pending=pending, broken=False)
    if said is None and was and count is not None:
        # a profile that takes the last loop away still changes the number
        said = count_chip(count, loops=True, pending=pending, broken=broken)
    if said is None:
        return None
    changed = was is not None and was[0] != said[0]
    return Chip(
        key="count",
        text=said[0],
        tone="act" if changed else said[1],
        was=was[0] if changed and was else "",
    )


def unread_words(where: str) -> str:
    """What stands where a field's value would, when the code's cannot be read."""
    return f"{IN_TEST}, {where}" if where else IN_TEST


def options(sequence: Sequence, name: str | None, key: str) -> tuple[str, dict[str, str]]:
    """What a dropdown of the panel holds and offers; ``""`` leaves the key out and names
    the value then in force. ``name`` is ``None`` for the whole sequence."""
    own = sequence.all if name is None else sequence.steps[name]
    above: dict[str, Any] = {} if name is None else sequence.all
    if key == "retry":
        from_code = False
        if name is not None:
            above = {"retry": above.get("retry")}
            if "retry" not in sequence.all:
                stated, from_code = sequence.retry_of(
                    {k: v for k, v in own.items() if k != "retry"}
                )
                above = {"retry": stated}
        default = str(as_map(above.get("retry")).get("max_retries") or 0)
        written = as_map(own.get("retry"))
        value = str(written.get("max_retries", 0)) if "retry" in own and written else ""
        offered = {"0": "no", "1": "1", "2": "2", "3": "3"}
        if value and value not in offered:
            offered[value] = value
        said = TEST_CODE if from_code else "default"
        absent = f"{offered.get(default, default)} ({said})"
        if name is not None:
            without = {k: v for k, v in own.items() if k != "retry"}
            if sequence.unread(without, "retry") is not None:
                absent = IN_TEST
        return value, {"": absent, **offered}
    in_force = above.get(key) or profile_layer.DEFAULTS[key]
    offered = {"": f"{in_force} (default)", "continue": "continue", "stop": "stop"}
    if key not in own:
        return "", offered
    if own[key] is None:
        return "null", {**offered, "null": "none"}
    return str(own[key]), offered


def _said(field: str) -> str:
    return _SAID.get(field, field.replace("_", " "))


def _emptied(field: str, value: Any) -> str:
    """``none`` for connections or sweeps of which nothing is left."""
    return "none" if value == [] and field in ("connections", "sweeps") else ""


def retry_note(sequence: Sequence, step: str) -> str:
    """What a chosen retry does not keep of a marker that cannot be read."""
    held = sequence.steps[step]
    retry, from_code = sequence.retry_of(held)
    if from_code or not retry.get("max_retries") or "retry" not in sequence.layers(held).unread:
        return ""
    return "The marker’s delay and condition are not kept."


def _words(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "yes" if value else "no"
    return value if isinstance(value, str) else flow(value)


class Editor(SequenceSweepEdits, LimitEdits):
    """The changes to one sequence, each as one undo step through the workspace."""

    def __init__(self, sequence: Sequence) -> None:
        super().__init__(sequence.ws, "sequence", sequence.id)
        self.sequence = sequence

    def _at(self, step: str | None) -> tuple[tuple[str | int, ...], dict[str, Any]]:
        if step is None:
            return (), self.own
        word, index = self.sequence.paths[step]
        return (word, index), as_map(self.own[word][index])

    def set(self, step: str | None, key: str, value: Any) -> None:
        """Set a key of a step, or of the sequence when ``step`` is ``None``. Nothing, or
        an empty text, takes the key out. A skip reason of ``true`` is written as the value
        ``true``, and a blank one takes the key out."""
        if key == "skip" and isinstance(value, str):
            value = True if value.strip() == "true" else value if value.strip() else None
        path, own = self._at(step)
        said = _SAID.get(key, key.replace("_", " "))
        label = f"{step}: {said} changed" if step else f"{said.capitalize()} changed"
        stated = value == [] and step and key == "connections" and not self._same_without(step, key)
        if not stated and (value is None or value == "" or value == []):
            if key in own:
                self.commit(label, [self._remove((*path, key))])
        elif value != "null" and (key not in own or own[key] != value):
            self.commit(label, [self._set((*path, key), value)])

    def _same_without(self, step: str, key: str) -> bool:
        """Whether a run does the same with the step's ``key`` left out as with it empty: the
        question a profile's tab asks of an entry, asked of the sequence over the test's code."""
        calls = partial(names_in_code, self.ws.root, read=self.sequence.project.source)
        below = profile_layer.Below(self.sequence.all, self.sequence.layers, calls)
        below.steps[step] = {k: v for k, v in self.sequence.steps[step].items() if k != key}
        return profile_layer.is_same(below, {}, step, key, "", [])

    def retry(self, step: str | None, value: str) -> None:
        path, own = self._at(step)
        written = own.get("retry")
        if not value:
            self.set(step, "retry", None)
        elif not isinstance(written, dict):
            self.set(step, "retry", retry_entry(self.sequence, step, value))
        elif written.get("max_retries", 0) != int(value):
            label = f"{step}: retry changed" if step else "Retry changed"
            self.commit(label, [self._set((*path, "retry", "max_retries"), int(value))])

    def listed(self, step: str | None, key: str, names: list[str]) -> None:
        """Set a list of names; none takes the key out."""
        self.set(step, key, names)

    # -- params

    def param(self, step: str | None, name: str, text: str) -> None:
        """Set the value typed for an argument of a step, or for a param of the whole
        sequence when ``step`` is ``None``. In a step a bare name of a sequence param is a
        link to it. An empty text takes the step's value out."""
        text = text.strip()
        if not text:
            if step is None:
                raise Refused(f"{name} needs a value. Remove the param to take it away.")
            self._drop_param(step, name)
            return
        self._put_param(step, name, param_value(self.sequence, step, text))

    def answer(self, step: str, name: str, question: str) -> None:
        """Hand the answer of an earlier question to an argument of a step."""
        self._put_param(step, name, {"output": question})

    def _put_param(self, step: str | None, name: str, value: Any) -> None:
        path, own = self._at(step)
        held = own.get("params")
        if name in as_map(held) and _same(as_map(held)[name], value):
            return
        label = f"{step}: {name} changed" if step else f"{name} changed"
        if isinstance(held, dict):
            self.commit(label, [self._set((*path, "params", name), value)])
        else:
            self.commit(label, [self._set((*path, "params"), {name: value})])

    def _drop_param(self, step: str, name: str) -> None:
        path, own = self._at(step)
        held = as_map(own.get("params"))
        if name not in held:
            return
        place = (*path, "params") if len(held) == 1 else (*path, "params", name)
        self.commit(f"{step}: {name} set back", [self._remove(place)])

    def add_param(self, text: str) -> bool:
        """Declare a param of the whole sequence with the default a step's code has for it.
        ``False`` when none has one: a param is written only with a value."""
        name = fitted_name(text)
        if not name:
            raise Refused("A param needs a name.")
        if name in as_map(self.own.get("params")):
            raise Refused(f"{name} is already a param.")
        value = params.known_default(self.sequence, name)
        if value is None:
            return False
        self._put_param(None, name, value)
        return True

    def remove_param(self, name: str) -> None:
        if found := params.users(self.sequence, name):
            raise Refused(f"{name} is used by {', '.join(found)}. Take it out there first.")
        held = as_map(self.own.get("params"))
        place = ("params",) if len(held) == 1 else ("params", name)
        self.commit(f"Removed {name}", [self._remove(place)])

    # -- questions

    def _ask(self, step: str, label: str, change: Callable[[dict[str, Any]], None]) -> None:
        """Change a step's prompt. The one-line form stays while only the text changes."""
        path, own = self._at(step)
        held = own.get("prompt")
        was = question.written(own)
        now = copy.deepcopy(was)
        change(now)
        if now == was:
            return
        place = (*path, "prompt")
        edits: list[Edit]
        if not isinstance(held, str):
            edits = self.merge(place, was, now)
        else:
            edits = [self._set(place, now["message"] if set(now) == {"message"} else now)]
        self.commit(label, edits)

    def ask_text(self, step: str, text: str) -> None:
        self._ask(step, f"{step}: prompt changed", lambda q: q.update(message=text))

    def ask_kind(self, step: str, kind: str) -> None:
        """Make the prompt one of another kind, and say what that kind cannot keep."""
        found = question.written(self._at(step)[1])
        if kind == str(found.get("prompt_type") or "confirm"):
            return
        now, dropped = question.kind_change(found, kind)
        label = f"Answer: {question.KINDS[kind].lower()}"
        if dropped:
            label += f". Dropped: {', '.join(dropped)}"

        def change(asked: dict[str, Any]) -> None:
            asked.clear()
            asked.update(now)

        self._ask(step, label, change)

    def ask_choices(self, step: str, text: str) -> None:
        """Set the choices, each once; a right answer that is none of them goes."""
        typed_in = typed_words(text)
        choices = list(dict.fromkeys(typed_in))
        said = ["Choices changed"]
        limit = as_map(question.written(self._at(step)[1]).get("limit"))
        gone = "nominal" in limit and limit["nominal"] not in choices
        if gone:
            said.append("Dropped: right answer")
        if len(choices) < len(typed_in):
            said.append("The same choice is kept once")

        def change(asked: dict[str, Any]) -> None:
            if choices:
                asked["choices"] = choices
            else:
                asked.pop("choices", None)
            if gone:
                del asked["limit"]["nominal"]

        self._ask(step, ". ".join(said), change)

    def ask_unit(self, step: str, unit: str) -> bool:
        def change(asked: dict[str, Any]) -> None:
            limit = as_map(asked.get("limit"))
            # without a unit of its own, the answer takes the limit's (Y306)
            if not unit and (stated := limit.get("unit")):
                said = unit_text(stated)
                raise Refused(f"The limit is in {said}, so the answer is too.")
            if unit == str(asked.get("unit") or limit.get("unit") or ""):
                return
            # A limit with a unit of its own keeps it: its numbers are in it (Y306).
            if unit:
                asked["unit"] = unit
            else:
                asked.pop("unit", None)

        self._ask(step, f"{step}: unit changed", change)
        return True

    def ask_judged(self, step: str, judged: bool) -> None:
        """A limit, empty until it is filled in, or none."""

        def change(asked: dict[str, Any]) -> None:
            if not judged:
                asked.pop("limit", None)
            elif "limit" not in asked:
                asked["limit"] = {}

        said = "judged" if judged else UNJUDGED
        self._ask(step, f"{step}: the answer is {said}", change)

    def ask_bound(self, step: str, side: str, value: float | None) -> None:
        def change(asked: dict[str, Any]) -> None:
            limit = dict(as_map(asked.get("limit")))
            if value is None:
                limit.pop(side, None)
            else:
                limit[side] = int(value) if float(value).is_integer() else value
            if "limit" in asked or limit:
                asked["limit"] = limit

        self._ask(step, f"{step}: limit changed", change)

    def ask_right(self, step: str, answer: str) -> None:
        def change(asked: dict[str, Any]) -> None:
            limit = dict(as_map(asked.get("limit")))
            if answer:
                limit["nominal"] = answer
            else:
                limit.pop("nominal", None)
            asked["limit"] = limit

        self._ask(step, f"{step}: right answer changed", change)

    # -- the steps themselves

    def _lists(self) -> dict[str, list[dict[str, Any]]]:
        """A copy of the steps of each section, to change and write back."""
        own = self.own
        return {
            key: copy.deepcopy(as_list(own.get(self.sequence.word_of(key)))) for key in _SECTIONS
        }

    def _in_order(self, edits: list[Edit], lists: dict[str, list[dict[str, Any]]]) -> list[Edit]:
        """For a new file that gets a list it did not have: the lists written again in the
        order they run."""
        words = [self.sequence.word_of(key) for key in _SECTIONS]
        own = self.own
        added = [k for k, v in lists.items() if v and self.sequence.word_of(k) not in own]
        if not added or not self.ws.is_new("sequence", self.id):
            return edits
        again: list[Edit] = [self._remove((word,)) for word in words if word in own]
        for key, word in zip(lists, words, strict=True):
            if lists[key] or key == "main":
                again.append(self._set((word,), lists[key]))
        return again

    def _written(self, lists: dict[str, list[dict[str, Any]]]) -> list[Edit]:
        """The edits that give the file these lists. A list left empty is taken out, but
        not the main one, whose word the file chose."""
        own, edits = self.own, []
        for key, steps in lists.items():
            word = self.sequence.word_of(key)
            if steps == as_list(own.get(word)):
                continue
            if steps or key == "main":
                edits.append(self._set((word,), steps))
            elif word in own:
                edits.append(self._remove((word,)))
        return self._in_order(edits, lists)

    def _section(self, name: str) -> str:
        return self.sequence.rows[name].section

    def add(
        self,
        offer: Offer,
        *,
        section: str | None = None,
        after: str | None = None,
        index: int | None = None,
    ) -> str:
        """Add a step that runs what ``offer`` names, and return its name. It goes to
        ``index`` of ``section``; without one, after the step ``after`` when that is in the
        section (or no section is named), else at the section's end."""
        if after in self.sequence.rows and section in (None, self._section(after)):
            section = self._section(after)
            if index is None:
                index = self.sequence.names[section].index(after) + 1
        section = section or "main"
        lists = self._lists()
        wanted = offer.name
        if offer.kind == "test" and wanted[:1].isdigit():
            wanted = f"test_{wanted}"
        name = unique_name(fitted_name(wanted) or "step", self.sequence.steps)
        step: dict[str, Any] = {"name": name}
        if offer.kind == "prompt":
            step["prompt"] = {"message": "", "prompt_type": "confirm"}
        else:
            step[_KEY_OF_KIND[offer.kind]] = offer.ref
        lists[section].insert(len(lists[section]) if index is None else index, step)
        self.commit(f"Added {name}", self._written(lists))
        return name

    def refusal(self, name: str, section: str, index: int) -> str:
        """Why the step cannot go before the step now at ``index`` of ``section``; empty
        when it can."""
        step = self.sequence.steps[name]
        if section == "cleanup":
            if requires := [str(n) for n in as_list(step.get("requires"))]:
                return f"A cleanup step always runs, so it cannot need {', '.join(requires)}."
            if answers := answers_of(step):
                return (
                    "A cleanup step always runs, so it cannot take the answer of "
                    f"{', '.join(answers)}."
                )
            if "stop" in (step.get("on_fail"), step.get("on_error")):
                return "A cleanup step cannot stop the run."
        names = {key: list(found) for key, found in self.sequence.names.items()}
        from_section = self._section(name)
        if from_section == section and names[section].index(name) < index:
            index -= 1
        names[from_section].remove(name)
        names[section].insert(index, name)
        order = [n for found in names.values() for n in found]
        was = list(self.sequence.rows)

        def broken(first: str, later: str) -> bool:
            """Whether the move puts ``first`` after ``later``, which needs it."""
            if first not in order or order.index(first) < order.index(later):
                return False
            return was.index(first) < was.index(later)

        for needed, how in needs_of(step):
            if broken(needed, name):
                return f"{name} {how} {needed}, so it must come after it."
        for other, held in self.sequence.steps.items():
            for needed, how in needs_of(held):
                if needed == name and other != name and broken(name, other):
                    return f"{other} {how} {name}, so it must stay before it."
        return ""

    def move(self, name: str, section: str, index: int) -> None:
        """Put the step before the step now at ``index`` of ``section`` (at its end for the
        length of it)."""
        if reason := self.refusal(name, section, index):
            raise Refused(reason)
        lists = self._lists()
        from_section = self._section(name)
        at = self.sequence.names[from_section].index(name)
        if from_section == section and at < index:
            index -= 1
        item = lists[from_section].pop(at)
        lists[section].insert(index, item)
        self.commit(f"Moved {name}", self._written(lists))

    def step(self, name: str, by: int) -> None:
        """Move the step one place up (``-1``) or down (``1``): inside its section, and over
        the end of it into the one beside."""
        section = self._section(name)
        names = self.sequence.names[section]
        at = names.index(name) + by
        if 0 <= at < len(names):
            self.move(name, section, at if by < 0 else at + 1)
            return
        keys = list(_SECTIONS)
        beside = keys.index(section) + by
        if 0 <= beside < len(keys):
            other = keys[beside]
            self.move(name, other, len(self.sequence.names[other]) if by < 0 else 0)

    def rename(self, name: str, text: str) -> str:
        """Give the step another name, everywhere it is named; returns it."""
        wanted = fitted_name(text)
        if not wanted:
            raise Refused("A step needs a name.")
        new = unique_name(wanted, [n for n in self.sequence.steps if n != name])
        if new == name:
            return name
        path, _ = self._at(name)
        edits: list[Edit] = [self._set((*path, "name"), new)]
        for other, held in self.sequence.steps.items():
            where = self._at(other)[0]
            if name in (requires := as_list(held.get("requires"))):
                edits.append(
                    self._set((*where, "requires"), [new if n == name else n for n in requires])
                )
            for key, value in as_map(held.get("params")).items():
                if is_output_ref(value) and value["output"] == name:
                    edits.append(self._set((*where, "params", key, "output"), new))
        if self._answers(name):
            edits.append(
                RenameKey(kind="sequence", id=self.id, path=("auto_answers", name), name=new)
            )
        edits += Profiles(self.ws, self.id).renamed(name, new)
        profiles_too = self._commit_with_profiles(f"Renamed to {new}", edits)
        if new != wanted:
            self.said = f"{wanted} is taken, so this is {new}{profiles_too}"
        elif new != text.strip():
            self.said = f"Renamed to {new}. A name uses letters, digits and _{profiles_too}"
        return new

    def _commit_with_profiles(self, label: str, edits: list[Edit]) -> str:
        """Commit, and add to what is said each profile that changed too, with every comment
        it loses; returns that addition."""
        ids = sorted({edit.id for edit in edits if edit.kind == "profile"})
        before = {id: self.ws.text("profile", id) for id in ids}
        self.commit(label, edits)
        too = ""
        for id, text in before.items():
            after = self.ws.text("profile", id)
            if after == text:
                continue
            too += f". Profile {id} changed too"
            lost = Counter(store.definition_comments(text))
            lost -= Counter(store.definition_comments(after))
            if lost:
                shown = ", ".join(f"“{c}”" for c in lost.elements())
                too += f", and lost {shown}"
        if self.said:
            self.said += too
        return too

    def _answers(self, name: str) -> bool:
        """Whether the sequence's ``auto_answers:`` holds an auto answer for the prompt
        ``name``."""
        return "prompt" in self.sequence.steps[name] and name in as_map(
            self.own.get("auto_answers")
        )

    def delete(self, names: list[str]) -> None:
        """Take the steps out, and every reference to them; one whose answer another takes
        is refused."""
        going = set(names)
        for other, held in self.sequence.steps.items():
            if other not in going and (used := [n for n in answers_of(held) if n in going]):
                raise Refused(
                    f"{other} takes the answer of {used[0]}. Change {other}, or delete it too."
                )
        profiles = Profiles(self.ws, self.id)
        if found := profiles.takes_answer(going):
            profile, key, used = found
            raise Refused(
                f"Profile {profile}, step {key}, takes the answer of {used}. Change the "
                "profile first."
            )
        lists = self._lists()
        freed = []
        for key, steps in lists.items():
            kept = []
            for step in steps:
                if str(step.get("name")) in going:
                    continue
                requires = as_list(step.get("requires"))
                if going.intersection(requires):
                    freed.append(str(step.get("name")))
                    step["requires"] = [n for n in requires if n not in going]
                    if not step["requires"]:
                        del step["requires"]
                kept.append(step)
            lists[key] = kept
        answered = [n for n in names if self._answers(n)]
        edits = self._written(lists)
        if answered:
            left = [n for n in as_map(self.own.get("auto_answers")) if n not in answered]
            paths = [("auto_answers", n) for n in answered] if left else [("auto_answers",)]
            edits += [self._remove(path) for path in paths]
        edits += profiles.deleted(going)
        said = ", ".join(names) if len(names) < 3 else count_text(len(names), "step")
        label = f"Deleted {said}"
        if freed:
            them = "them" if len(names) > 1 else "it"
            needs = "needs" if len(freed) == 1 else "need"
            label += f". {', '.join(freed)} no longer {needs} {them}"
        self._commit_with_profiles(label, edits)

    def duplicate(self, names: list[str]) -> list[str]:
        """Copy each step to just after itself; the copies' names, in running order."""
        lists = self._lists()
        taken = set(self.sequence.steps)
        answers = as_map(self.own.get("auto_answers"))
        copies, edits = [], []
        for key, steps in lists.items():
            made = []
            for step in steps:
                made.append(step)
                name = str(step.get("name"))
                if name not in names:
                    continue
                new = unique_name(name, taken)
                taken.add(new)
                copies.append(new)
                made.append(copy.deepcopy(step) | {"name": new})
                if "prompt" in step and name in answers:  # the copy runs unattended too
                    edits.append(self._set(("auto_answers", new), answers[name]))
            lists[key] = made
        said = count_text(len(copies), "step")
        self.commit(f"Duplicated {said}", self._written(lists) + edits)
        return copies

    def skip(self, names: list[str]) -> None:
        edits: list[Edit] = [self._set((*self._at(n)[0], "skip"), SKIPPED) for n in names]
        self.commit(f"Skipped {count_text(len(names), 'step')}", edits)

    def retry_all(self, names: list[str], value: str) -> None:
        """Set the retries of the tests and actions among the steps; ``"0"`` for none."""
        code = [n for n in names if self.sequence.rows[n].kind in ("test", "action")]
        if not code:
            raise Refused("Only tests and actions can be retried.")
        inherited = as_map(self.own.get("retry")).get("max_retries")
        edits: list[Edit] = []
        for name in code:
            path, own = self._at(name)
            written = own.get("retry")
            found = self.sequence.layers(own).in_code("retry")
            coded = found.unread is not None or as_map(found.value).get("max_retries")
            if value == "0" and not (inherited or coded):
                if "retry" in own:
                    edits.append(self._remove((*path, "retry")))
            elif isinstance(written, dict):
                edits.append(self._set((*path, "retry", "max_retries"), int(value)))
            else:
                edits.append(self._set((*path, "retry"), retry_entry(self.sequence, name, value)))
        said = f"Retry {'none' if value == '0' else value} on {count_text(len(code), 'step')}"
        if others := len(names) - len(code):
            said += f", {others} cannot be retried"
        self.commit(said, edits)

    def swap(self, name: str, offer: Offer) -> None:
        """Make the step run what ``offer`` names: keep the settings that fit it, drop the
        others and say which."""
        step, path = self.sequence.steps[name], self._at(name)[0]
        old = next(k for k in ("test", "action", "sequence") if k in step)
        new = _KEY_OF_KIND[offer.kind]
        if (old, str(step.get(old))) == (new, offer.ref):
            return
        fits = self.sequence.fits(offer)
        dropped: list[str] = []
        edits: list[Edit] = []
        if old != new:
            edits.append(RenameKey(kind="sequence", id=self.id, path=(*path, old), name=new))
        edits.append(self._set((*path, new), offer.ref))
        for key, value in keys_in_step(step, fits, dropped):
            if value is None:
                edits.append(self._remove((*path, key)))
            else:
                edits.append(self._set((*path, key), value))
        edits += Profiles(self.ws, self.id).swapped(name, fits)
        said = f"{name} runs {offer.name} now"
        if dropped:
            said += f". Dropped: {', '.join(dropped)}"
        self.commit(said, edits)


_KEY_OF_KIND = {"test": "test", "action": "action", "call": "sequence"}
