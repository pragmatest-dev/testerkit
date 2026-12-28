"""The sequence editor's Prompt tab: what a prompt shows, and what setting it writes.

The projects here are temporary and hold no run history, so no daemon starts.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from nicegui import ui
from nicegui.testing.user_simulation import user_simulation

from testerkit.cli.validate import validate_project
from testerkit.config_errors import ConfigError
from testerkit.editing import Workspace
from testerkit.execution.limits import limit_in_unit
from testerkit.models.sequence import PromptStep
from testerkit.models.test_config import Limit
from testerkit.store import load_sequence
from testerkit.ui.editor import session
from testerkit.ui.editor.values import Refused
from testerkit.ui.pages.sequences import editor, question
from tests.test_execution.test_sequence_run import write_project
from tests.test_ui.test_editor_sequences import _editor, _file, _project, _sequence

pytest_plugins = ["pytester"]

_SEQ = """\
steps:
  # the lamp
  - name: lamp
    prompt:
      message: "What colour is the lamp?"
      prompt_type: choice
      choices: [green, amber, red]
      limit: {nominal: green}
    auto_answer: green
  - name: temp
    prompt: {message: "Temperature?", prompt_type: number, unit: degC, limit: {low: 15, high: 30}}
    auto_answer: 20
  - name: lid
    prompt: "Close the lid."
  - name: code
    prompt: {message: "Scan it.", prompt_type: text, limit: {nominal: A1, comparator: EQ}}
    auto_answer: A1
"""


def _ws(root: Path, sequence: str = _SEQ) -> Workspace:
    return _project(root, {"sequences/seq.yaml": sequence})


def _prompt(ws: Workspace, step: str) -> dict:
    steps = ws.content("sequence", "seq")["steps"]
    return next(s for s in steps if s["name"] == step)["prompt"]


def _view(ws: Workspace, step: str) -> question.Question:
    return question.question_of(_sequence(ws), step)


def _problems(ws: Workspace) -> list[str]:
    return [p.problem for p in ws.problems()]


@pytest.mark.parametrize(
    "prompt",
    ['""', '{message: ""}', '{message: "  ", prompt_type: number}', "{prompt_type: confirm}"],
)
def test_a_question_without_text_is_refused_with_one_message(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch, prompt: str
) -> None:
    write_project(pytester, f"steps:\n  - name: q\n    prompt: {prompt}\n")
    said = "the prompt has no text"
    with pytest.raises(ConfigError) as loaded:
        load_sequence(pytester.path / "sequences/buck.yaml")
    assert loaded.value.problem == said
    failed = [e for r in validate_project(pytester.path).files for e in r.errors]
    assert len(failed) == 1 and said in failed[0] and "steps.q.prompt.message" in failed[0]
    [shown] = Workspace(pytester.path).problems()
    assert shown.problem == said
    ran = pytester.runpytest("--sequence=buck", "--collect-only")
    assert ran.ret != 0 and said in ran.stdout.str() + ran.stderr.str()


@pytest.mark.parametrize(
    ("prompt", "said"),
    [
        ("prompt_type: choice", "a choice prompt has nothing to choose from"),
        (
            "prompt_type: choice, choices: [a], limit: {}",
            "the prompt is judged but has no right answer",
        ),
        ("prompt_type: number, limit: {}", "the prompt is judged but its limit is empty"),
        (
            "prompt_type: number, unit: V, limit: {}",
            "the prompt is judged but its limit is empty",
        ),
    ],
)
def test_what_a_question_is_missing_holds_save(tmp_path: Path, prompt: str, said: str) -> None:
    ws = _ws(tmp_path, f"steps:\n  - name: q\n    prompt: {{message: Q, {prompt}}}\n")
    assert _problems(ws) == [said]


def test_each_kind_survives_a_save_and_a_second_open(tmp_path: Path) -> None:
    ws = _ws(tmp_path)
    before = _file(ws)
    for step in ("lamp", "temp", "lid", "code"):
        view = _view(ws, step)
        editing = _editor(ws)
        editing.ask_text(step, view.message)
        editing.ask_kind(step, view.kind)
        if view.kind == "choice":
            editing.ask_choices(step, view.choices_text)
            editing.ask_right(step, view.right)
            editing.ask_judged(step, True)
        if view.kind == "number":
            editing.ask_unit(step, view.unit)
            editing.ask_judged(step, True)
            editing.ask_bound(step, "low", view.low)
            editing.ask_bound(step, "high", view.high)
    assert not ws.changed()
    _editor(ws).ask_text("lid", "Close the lid, please.")
    ws.save()
    again = Workspace(tmp_path)
    assert _file(again) == before.replace("Close the lid.", "Close the lid, please.")
    _editor(again).ask_text("lid", "Close the lid, please.")
    assert not again.changed()


def test_text_is_written_and_a_blank_one_holds_save(tmp_path: Path) -> None:
    ws = _ws(tmp_path)
    _editor(ws).ask_text("lid", "")
    assert _problems(ws) == ["the prompt has no text"]
    _editor(ws).ask_text("lid", "Close it.")
    assert _prompt(ws, "lid") == "Close it."


def test_a_new_kind_drops_what_it_cannot_have_and_undo_brings_it_back(tmp_path: Path) -> None:
    ws = _ws(tmp_path)
    before = ws.content("sequence", "seq")
    editing = _editor(ws)
    editing.ask_kind("lamp", "number")
    assert editing.said == "Answer: number. Dropped: choices, right answer"
    assert _prompt(ws, "lamp") == {"message": "What colour is the lamp?", "prompt_type": "number"}
    ws.undo()
    assert ws.content("sequence", "seq") == before
    editing = _editor(ws)
    editing.ask_kind("temp", "confirm")
    assert editing.said == "Answer: confirm. Dropped: unit, limit"
    editing.ask_kind("code", "number")
    assert editing.said == "Answer: number. Dropped: right answer"
    editing.ask_kind("lid", "text")
    assert editing.said == "Answer: text"
    assert _prompt(ws, "lid") == {"message": "Close the lid.", "prompt_type": "text"}


def test_a_right_answer_stays_with_a_kind_that_can_have_it(tmp_path: Path) -> None:
    ws = _ws(tmp_path)
    editing = _editor(ws)
    editing.ask_kind("lamp", "text")
    assert editing.said == "Answer: text. Dropped: choices"
    assert _view(ws, "lamp").judged_text == "Right answer: green. Set in the file."
    editing.ask_kind("code", "choice")
    assert _prompt(ws, "code")["limit"] == {"nominal": "A1", "comparator": "EQ"}


@pytest.mark.parametrize("word", ["yes", "no", "on", "off", "true", "5", "1e3", "007", "null"])
def test_a_choice_stays_text(tmp_path: Path, word: str) -> None:
    ws = _ws(tmp_path)
    _editor(ws).ask_choices("lamp", f"green, {word}")
    ws.save()
    # 1e3 is text to the loader as it stands, so the writer leaves it bare
    assert word == "1e3" or f'"{word}"' in _file(ws) or f"'{word}'" in _file(ws)
    step = load_sequence(tmp_path / "sequences/seq.yaml").all_steps[0]
    assert isinstance(step, PromptStep)
    assert step.prompt.choices == ["green", word]


def test_choices_are_added_ordered_and_never_double(tmp_path: Path) -> None:
    ws = _ws(tmp_path)
    editing = _editor(ws)
    editing.ask_choices("lamp", 'red, green, "off, dark", green, ,')
    assert _prompt(ws, "lamp")["choices"] == ["red", "green", "off, dark"]
    assert editing.said == "Choices changed. The same choice is kept once"
    assert _view(ws, "lamp").choices_text == 'red, green, "off, dark"'


def test_a_right_answer_goes_with_its_choice(tmp_path: Path) -> None:
    ws = _ws(tmp_path)
    editing = _editor(ws)
    editing.ask_choices("lamp", "amber, red")
    assert editing.said == "Choices changed. Dropped: right answer"
    assert _prompt(ws, "lamp")["limit"] == {}  # still judged: it asks for the answer
    assert _problems(ws) == ["the prompt is judged but has no right answer"]
    editing.ask_right("lamp", "red")
    assert _prompt(ws, "lamp")["limit"] == {"nominal": "red"}


_AUTO_ANSWER = "'lamp': the auto answer 'green' is not one of the prompt's choices"


def test_an_auto_answer_that_no_longer_fits_is_reported(tmp_path: Path) -> None:
    ws = _ws(tmp_path)
    editing = _editor(ws)
    editing.ask_judged("lamp", False)
    editing.ask_choices("lamp", "amber, red")
    assert _problems(ws) == [_AUTO_ANSWER]


def test_judge_it_and_the_bounds(tmp_path: Path) -> None:
    ws = _ws(tmp_path)
    editing = _editor(ws)
    editing.ask_judged("temp", False)
    assert "limit" not in _prompt(ws, "temp")
    editing.ask_judged("temp", True)
    assert _prompt(ws, "temp")["limit"] == {}
    editing.ask_bound("temp", "high", 40)
    assert _prompt(ws, "temp")["limit"] == {"high": 40}
    editing.ask_bound("temp", "high", None)
    assert _prompt(ws, "temp")["limit"] == {}
    editing.ask_unit("temp", "V")
    assert _prompt(ws, "temp")["unit"] == "V"


def test_low_above_high_holds_save_at_the_limit(tmp_path: Path) -> None:
    ws = _ws(tmp_path)
    _editor(ws).ask_bound("temp", "low", 50)
    [problem] = ws.problems()
    assert problem.field == "steps.temp.prompt.limit.low"
    assert problem.problem == "`low` (50) is above `high` (30)"


def test_a_limit_the_tab_cannot_edit_is_shown_not_typed(tmp_path: Path) -> None:
    ws = _ws(
        tmp_path,
        "steps:\n  - name: t\n    prompt: {message: T, prompt_type: number, "
        "limit: {nominal: 5, tolerance_pct: 2}}\n",
    )
    view = _view(ws, "t")
    assert not view.editable
    assert view.judged_text == "Judged by the limit in the file."
    assert "limit: {nominal: 5, tolerance_pct: 2}" in _sequence(ws).also("t")


def test_an_unknown_placeholder_is_said_at_the_text(tmp_path: Path) -> None:
    ws = _ws(tmp_path)
    _editor(ws).ask_text("lid", "Set {vin} V")
    [problem] = ws.problems()
    assert problem.field == "steps.lid.prompt.message"
    assert problem.problem == "step 'lid': `{vin}` in the message is not a param of this step"


def _root() -> None:
    ui.label("root")


async def test_the_prompt_tab(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from tests.test_ui.test_editor_part_page import _press, _spec_row, _type

    ws = _ws(tmp_path)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(session, "workspace", lambda _root: ws)
    async with user_simulation(root=_root) as user:
        ui.page("/sequences/{sequence_id}/edit")(editor.sequence_editor_page)
        await user.open("/sequences/seq/edit?select=s|lid")
        await user.should_see("Recorded, not judged.", retries=100)
        _type(user, "Prompt", "")
        await user.should_see("the prompt has no text", retries=100)
        assert "tk-need" in _spec_row(user, "Prompt").classes
        _type(user, "Prompt", "Lamp?")
        _press(user, "Choose")
        await user.should_see("Judge it?", retries=50)
        _type(user, "Choices", "on, off")
        await user.should_see("Choices changed", retries=50)
        _press(user, "Yes")
        await user.should_see("Right answer", retries=50)
        _press(user, "Number")
        await user.should_see("Dropped: choices, limit", retries=50)
        _press(user, "Yes")
        _type(user, "Low", "1")
        _type(user, "High", "0")
        await user.should_see("is above", retries=100)
        assert "tk-need" in _spec_row(user, "Low").classes


@pytest.mark.parametrize(
    "prompt",
    ["unit: V, limit: {low: 3.2, high: 3.4, unit: V}", "limit: {low: 3.2, high: 3.4, unit: V}"],
)
def test_another_prompt_unit_leaves_the_limit_in_its_own(tmp_path: Path, prompt: str) -> None:
    text = f"steps:\n  - name: q\n    prompt: {{message: Q, prompt_type: number, {prompt}}}\n"
    ws = _ws(tmp_path, text)
    _editor(ws).ask_unit("q", "mV")
    assert _prompt(ws, "q")["unit"] == "mV"
    assert _prompt(ws, "q")["limit"] == {"low": 3.2, "high": 3.4, "unit": "V"}
    assert _problems(ws) == []
    ws.save()
    loaded = load_sequence(tmp_path / "sequences/seq.yaml").all_steps[0]
    assert isinstance(loaded, PromptStep) and loaded.prompt.limit is not None
    own = Limit.model_validate(loaded.prompt.limit.model_dump(include={"low", "high", "unit"}))
    judged = limit_in_unit(own, loaded.prompt.unit)  # as a run does
    assert (judged.low, judged.high, judged.unit) == (3200, 3400, "mV")


@pytest.mark.parametrize(
    "prompt",
    ["limit: {low: 3.2, high: 3.4, unit: V}", "unit: mV, limit: {low: 3.2, high: 3.4, unit: V}"],
)
def test_no_unit_is_refused_where_the_limit_states_one(tmp_path: Path, prompt: str) -> None:
    text = f"steps:\n  - name: q\n    prompt: {{message: Q, prompt_type: number, {prompt}}}\n"
    ws = _ws(tmp_path, text)
    with pytest.raises(Refused, match="The limit is in V, so the answer is too."):
        _editor(ws).ask_unit("q", "")
    assert not ws.changed()


@pytest.mark.parametrize(
    ("limit", "said"),
    [
        ("{low: 3.2, high: 3.4, unit: V}", "3.2 to 3.4 V"),
        ("{low: 3.2, unit: V}", "from 3.2 V"),
        ("{high: 3.4, unit: V}", "up to 3.4 V"),
    ],
)
def test_a_limit_in_another_unit_than_the_answer_is_said(
    tmp_path: Path, limit: str, said: str
) -> None:
    text = "steps:\n  - name: q\n    prompt: {message: Q, prompt_type: number, unit: mV, "
    ws = _ws(tmp_path, text + f"limit: {limit}}}\n")
    assert _view(ws, "q").judged_text == f"Judged by the limit in the file, {said}."


async def test_a_refused_unit_goes_back_on_the_page(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    text = "steps:\n  - name: q\n    prompt: {message: Q, prompt_type: number, unit: mV, "
    ws = _ws(tmp_path, text + "limit: {low: 3.2, high: 3.4, unit: V}}\n")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(session, "workspace", lambda _root: ws)

    def units(user) -> ui.select:
        found = user.find(kind=ui.select).elements
        [select] = [e for e in found if e.props.get("aria-label") == "Unit"]
        return select

    async with user_simulation(root=_root) as user:
        ui.page("/sequences/{sequence_id}/edit")(editor.sequence_editor_page)
        await user.open("/sequences/seq/edit?select=s|q")
        await user.should_see("Judged by the limit in the file, 3.2 to 3.4 V.", retries=100)
        units(user).value = ""
        await user.should_see("The limit is in V, so the answer is too.", retries=50)
        assert units(user).value == "mV"
        assert not ws.changed()
