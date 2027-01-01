"""The lists of values the pages offer come from their source; each test fails when a page's
list falls behind it."""

from __future__ import annotations

import re
from pathlib import Path
from typing import get_args

import testerkit.ui
from testerkit.data.events import EventBase
from testerkit.data.models import Outcome
from testerkit.models.enums import Direction
from testerkit.models.part import PinRole
from testerkit.models.project import PhasePolicy, ProjectConfig
from testerkit.models.test_config import PromptConfig
from testerkit.ui.components.event_timeline import _CATEGORIES, _category_for
from testerkit.ui.pages import explore_model, metrics_page
from testerkit.ui.pages.events.list import _EVENT_TYPE_OPTIONS
from testerkit.ui.pages.instruments.editor import _DIRECTION_CHOICES
from testerkit.ui.pages.parts.editor import _PIN_TYPES
from testerkit.ui.pages.results.detail import _STEP_COUNTS
from testerkit.ui.pages.sequences.question import KINDS
from testerkit.ui.shared.services import phase_options


def _event_types(cls: type[EventBase] = EventBase) -> set[str]:
    """The ``event_type`` of every event class, found from the classes themselves."""
    found: set[str] = set()
    for sub in cls.__subclasses__():
        default = sub.model_fields["event_type"].default
        if isinstance(default, str) and sub.__module__ == "testerkit.data.events":
            found.add(default)
        found |= _event_types(sub)
    return found


def test_the_events_page_offers_every_event_type() -> None:
    assert set(_EVENT_TYPE_OPTIONS) == {"(any)", *_event_types()}


def test_every_event_type_has_a_chip_on_the_timeline() -> None:
    """An event of a category without a chip is never shown."""
    assert {_category_for(t) for t in _event_types()} <= set(_CATEGORIES)


def test_the_pages_name_no_event_that_does_not_exist() -> None:
    known = _event_types()
    things = "|".join(sorted({t.split(".")[0] for t in known}))
    named = re.compile(rf"""["']((?:{things})\.[a-z_]+)["']""")
    unknown = {
        f"{path.name}: {name}"
        for path in Path(testerkit.ui.__file__).parent.rglob("*.py")
        for name in named.findall(path.read_text(encoding="utf-8"))
        if name not in known and name != "session.idle_lease_seconds"  # a setting
    }
    assert not unknown


def test_phases_are_the_projects_and_the_saved_ones() -> None:
    project = ProjectConfig(name="t", phases={"burn_in": PhasePolicy()})
    offered = phase_options(["old_phase", "burn_in"], ["from_url", ""], project)
    assert offered == ["development", "burn_in", "old_phase", "from_url"]


def test_labelled_choices_cover_their_source() -> None:
    assert set(_DIRECTION_CHOICES) == {d.value for d in Direction}
    assert set(_PIN_TYPES) == {r.value for r in PinRole}
    assert set(KINDS) == set(get_args(PromptConfig.model_fields["prompt_type"].annotation))
    assert {o.value for o in Outcome} <= {outcome for outcome, _ in _STEP_COUNTS}


def test_the_development_rule_has_one_type() -> None:
    assert metrics_page.DevelopmentView is explore_model.DevelopmentView
