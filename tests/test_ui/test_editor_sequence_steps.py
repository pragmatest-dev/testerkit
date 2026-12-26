"""The sequence editor: what can be added, and adding, moving, copying, deleting and
renaming steps.

The projects here are temporary and hold no run history, so no daemon starts.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from nicegui import ui
from nicegui.events import GenericEventArguments, handle_event
from nicegui.testing.user_simulation import user_simulation

from testerkit.store import load_sequence
from testerkit.ui.editor import session
from testerkit.ui.editor.values import Refused
from testerkit.ui.pages.sequences import editor, library
from testerkit.ui.pages.sequences import editor_data as data
from tests.test_ui.test_editor_sequences import _editor, _file, _project, _sequence

_TESTS = '''\
import pytest


def test_rail(verify, load=1.0):
    """One output rail at one load."""
    verify("v_rail", 3.3, unit="V")


def test_current(measure, limit_a=1.0):
    measure("i_in", 1.0, unit="A")


def power_on(psu, volts=5.0):
    """Supply on."""


def wait_for(logger):
    pass


def volts_of(count):
    return count


def _hidden(logger):
    pass


@pytest.fixture
def jig(logger):
    pass


def helper_used(count):
    pass


class TestMore:
    def test_ripple(self, verify, load=1.0):
        verify("v_ripple", 0.01, unit="V")
'''

_STEPS = """\
# the run
steps:
  # power first
  - name: power
    action: tests/test_board.py::power_on
  - name: ask
    prompt: {message: "Fitted?", prompt_type: number}
  - name: rail  # the rail
    test: tests/test_board.py::test_rail
    params: {load: {output: ask}}
    requires: [power]
  - name: inner
    sequence: other
cleanup:
  - name: down
    action: tests/test_board.py::wait_for
"""
_OTHER = "steps: [{name: deep, test: tests/test_board.py::test_current}]\n"
_PROFILE = """\
sequence: seq
steps:
  # tighter
  rail: {limits: {v_rail: {high: 4, unit: V}}}
  power: {description: supply}
  inner/deep: {description: below, requires: []}
"""
_CALLER = "steps: [{name: whole, sequence: seq}]\n"
_CALLER_PROFILE = """\
sequence: caller
steps:
  whole/rail: {requires: [power]}
  whole/inner: {description: x}
"""

T = "tests/test_board.py::"


def _named(root: Path, steps: str = _STEPS, **more: str):
    files = {
        "tests/test_board.py": _TESTS,
        "sequences/other.yaml": _OTHER,
        "sequences/seq.yaml": "auto_answers: {ask: 3}\n" + steps,
        "sequences/caller.yaml": _CALLER,
        "profiles/bench.yaml": _PROFILE,
        "profiles/outer.yaml": _CALLER_PROFILE,
    }
    files.update({f"sequences/{name}.yaml": text for name, text in more.items()})
    return _project(root, files)


def _content(ws, id: str = "seq", kind: str = "sequence") -> dict:
    return ws.content(kind, id)


def _order(ws, id: str = "seq") -> list[str]:
    return list(_sequence(ws, id).rows)


@pytest.mark.parametrize(
    ("name", "section", "index", "reason"),
    [
        ("rail", "main", 0, "rail needs power, so it must come after it."),
        ("rail", "main", 1, "rail takes the answer of ask, so it must come after it."),
        ("power", "main", 3, "rail needs power, so it must stay before it."),
        ("ask", "main", 3, "rail takes the answer of ask, so it must stay before it."),
        ("rail", "cleanup", 0, "A cleanup step always runs, so it cannot need power."),
        ("stopper", "cleanup", 0, "A cleanup step cannot stop the run."),
    ],
)
def test_a_move_that_would_break_the_sequence_is_refused(
    tmp_path: Path, name: str, section: str, index: int, reason: str
) -> None:
    steps = _STEPS.replace(
        "  - name: inner\n",
        f"  - {{name: stopper, test: {T}test_rail, on_fail: stop}}\n  - name: inner\n",
    )
    ws = _named(tmp_path, steps)
    before = ws.text("sequence", "seq")
    with pytest.raises(Refused) as refused:
        _editor(ws).move(name, section, index)
    assert str(refused.value) == reason
    assert _editor(ws).refusal(name, section, index) == reason
    assert ws.text("sequence", "seq") == before


def test_comments_stay_on_a_move_inside_a_list(tmp_path: Path) -> None:
    ws = _named(tmp_path)
    _editor(ws).move("inner", "main", 0)
    assert _order(ws) == ["inner", "power", "ask", "rail", "down"]
    text = ws.text("sequence", "seq")
    assert "# power first\n  - name: power" in text and "name: rail  # the rail" in text
    _editor(ws).step("inner", 1)
    assert _order(ws) == ["power", "inner", "ask", "rail", "down"]


def test_a_move_between_lists_keeps_every_value(tmp_path: Path) -> None:
    ws = _named(tmp_path)
    before = _content(ws)["steps"][2]
    _editor(ws).move("power", "setup", 0)
    assert _content(ws)["setup"] == [{"name": "power", "action": f"{T}power_on"}]
    assert _content(ws)["steps"][1] == before
    assert "steps:" in ws.text("sequence", "seq") and "main:" not in ws.text("sequence", "seq")
    # by one, over the end of a section: into the next, and back
    _editor(ws).step("power", 1)
    assert "setup" not in _content(ws)
    assert _order(ws)[0] == "power"
    _editor(ws).step("inner", 1)
    assert [s["name"] for s in _content(ws)["cleanup"]] == ["inner", "down"]
    _editor(ws).step("inner", -1)
    assert _order(ws)[-2:] == ["inner", "down"]
    assert [s["name"] for s in _content(ws)["cleanup"]] == ["down"]


def test_a_rename_follows_every_reference_in_one_undo(tmp_path: Path) -> None:
    ws = _named(tmp_path)
    assert _editor(ws).rename("power", "power on!") == "power_on"
    assert _editor(ws).rename("ask", "count") == "count"
    assert _editor(ws).rename("inner", "below") == "below"
    seq = _content(ws)
    assert seq["steps"][2]["requires"] == ["power_on"]
    assert seq["steps"][2]["params"] == {"load": {"output": "count"}}
    assert seq["auto_answers"] == {"count": 3}
    assert list(_content(ws, "bench", "profile")["steps"]) == ["rail", "power_on", "below/deep"]
    assert "# tighter\n" in ws.text("profile", "bench")
    outer = _content(ws, "outer", "profile")["steps"]
    assert list(outer) == ["whole/rail", "whole/below"]
    assert outer["whole/rail"] == {"requires": ["power_on"]}
    assert "name: rail  # the rail" in ws.text("sequence", "seq")
    assert not ws.check().problems

    assert _editor(ws, "other").rename("deep", "deeper") == "deeper"
    assert "below/deeper" in _content(ws, "bench", "profile")["steps"]
    for _ in range(4):
        ws.undo()
    assert not ws.changed()


def test_a_name_is_made_to_fit_and_is_the_only_one(tmp_path: Path) -> None:
    ws = _named(tmp_path)
    assert _editor(ws).rename("rail", "3v3 rail") == "_3v3_rail"
    editing = _editor(ws)
    assert editing.rename("_3v3_rail", "power") == "power_2"
    said = "power is taken, so this is power_2"
    assert editing.said == f"{said}. Profile bench changed too. Profile outer changed too"
    with pytest.raises(Refused, match="A step needs a name."):
        _editor(ws).rename("power_2", " - ")


def test_a_delete_drops_the_references(tmp_path: Path) -> None:
    ws = _named(tmp_path)
    editing = _editor(ws)
    editing.delete(["power"])
    said = "Deleted power. rail no longer needs it. The comment “# power first” is lost with it"
    assert editing.said == f"{said}. Profile bench changed too. Profile outer changed too"
    assert "requires" not in _content(ws)["steps"][1]
    assert list(_content(ws, "bench", "profile")["steps"]) == ["rail", "inner/deep"]
    assert _content(ws, "outer", "profile")["steps"]["whole/rail"] == {}
    _editor(ws).delete(["inner", "down"])
    assert "cleanup" not in _content(ws)
    assert list(_content(ws, "bench", "profile")["steps"]) == ["rail"]
    assert list(_content(ws, "outer", "profile")["steps"]) == ["whole/rail"]
    ws.undo()
    ws.undo()
    assert not ws.changed()


def test_a_step_whose_answer_is_used_is_not_deleted(tmp_path: Path) -> None:
    ws = _named(tmp_path)
    with pytest.raises(Refused) as refused:
        _editor(ws).delete(["ask", "power"])
    assert str(refused.value) == "rail takes the answer of ask. Change rail, or delete it too."
    assert not ws.changed()
    _editor(ws).delete(["ask", "rail"])
    assert "auto_answers" not in _content(ws)
    assert not ws.check().problems


def test_the_last_step_of_the_main_list_leaves_its_word(tmp_path: Path) -> None:
    ws = _project(
        tmp_path,
        {"sequences/seq.yaml": "main: [{name: a, test: tests/test_board.py::test_rail}]\n"},
    )
    _editor(ws).delete(["a"])
    assert _content(ws) == {"main": []}


def test_a_copy_has_its_own_name_and_leaves_the_original(tmp_path: Path) -> None:
    ws = _named(tmp_path)
    before = _content(ws)["steps"]
    editing = _editor(ws)
    assert editing.duplicate(["rail", "ask"]) == ["ask_2", "rail_2"]
    steps = _content(ws)["steps"]
    assert [s["name"] for s in steps] == ["power", "ask", "ask_2", "rail", "rail_2", "inner"]
    assert [s for s in steps if not s["name"].endswith("_2")] == before
    assert steps[4] == before[2] | {"name": "rail_2"}
    assert _content(ws)["auto_answers"] == {"ask": 3, "ask_2": 3}
    assert "name: rail  # the rail" in ws.text("sequence", "seq")
    assert not ws.check().problems


def test_skip_and_retry_of_several_steps(tmp_path: Path) -> None:
    ws = _named(tmp_path)
    _editor(ws).skip(["rail", "ask"])
    assert [s.get("skip") for s in _content(ws)["steps"]] == [
        None,
        "Skipped for now",
        "Skipped for now",
        None,
    ]
    editing = _editor(ws)
    editing.retry_all(["rail", "power", "ask"], "2")
    assert editing.said == "Retry 2 on 2 steps, 1 cannot be retried"
    assert _content(ws)["steps"][2]["retry"] == {"max_retries": 2}
    _editor(ws).retry_all(["rail", "power"], "0")
    assert "retry" not in _content(ws)["steps"][2]
    with pytest.raises(Refused, match="Only tests and actions can be retried."):
        _editor(ws).retry_all(["ask"], "1")
    assert ws.undo() and ws.undo() and ws.undo()
    assert not ws.changed()


def _offered(ws, id: str = "seq") -> dict[str, library.Offer]:
    return {o.name: o for o in library.offers(_sequence(ws, id))}


def test_what_can_be_added(tmp_path: Path) -> None:
    steps = _STEPS + f"  - {{name: h, action: {T}helper_used}}\n"
    ws = _named(tmp_path, steps)
    found = _offered(ws)
    assert [n for n, o in found.items() if o.kind == "test"] == ["rail", "current", "ripple"]
    assert found["ripple"].ref == f"{T}TestMore::test_ripple"
    assert (found["rail"].doc, found["rail"].used) == ("One output rail at one load.", 1)
    actions = {n: o.listed for n, o in found.items() if o.kind == "action"}
    assert actions == {"power_on": True, "wait_for": True, "volts_of": False, "helper_used": True}
    # itself, and one that leads back, are not offered
    assert [n for n, o in found.items() if o.kind == "call"] == ["other"]
    assert found["question"].kind == "prompt"
    shown = [o.name for o in library.matching(library.offers(_sequence(ws)), "")]
    assert "volts_of" not in shown
    assert [o.name for o in library.matching(library.offers(_sequence(ws)), "volts")] == [
        "volts_of"
    ]


def test_an_empty_sequence_becomes_one_that_validates(tmp_path: Path) -> None:
    files = {
        "tests/test_board.py": _TESTS,
        "sequences/other.yaml": _OTHER,
        "sequences/seq.yaml": "",
    }
    ws = _project(tmp_path, files)
    found = _offered(ws)
    assert _editor(ws).add(found["rail"]) == "rail"
    assert _editor(ws).add(found["rail"], after="rail") == "rail_2"
    assert _editor(ws).add(found["question"], after="rail") == "question"
    assert _editor(ws).add(found["other"]) == "other"
    assert _order(ws) == ["rail", "question", "rail_2", "other"]
    assert _editor(ws).add(found["power_on"], section="setup", after="rail") == "power_on"
    assert _editor(ws).add(found["wait_for"], section="cleanup", index=0) == "wait_for"
    content = _content(ws)
    assert list(content) == ["steps", "setup", "cleanup"]
    assert content["steps"][1]["prompt"] == {"message": "", "prompt_type": "confirm"}
    assert [p.problem for p in ws.check().problems] == ["the question has no text"]
    _editor(ws).ask_text("question", "Ready?")
    assert not ws.check().problems
    ws.save()
    assert load_sequence(tmp_path / "sequences/seq.yaml").main_word == "steps"


@pytest.mark.parametrize("word", ["steps", "main"])
def test_adding_the_first_setup_step_keeps_the_word(tmp_path: Path, word: str) -> None:
    text = f"{word}:\n  # first\n  - {{name: a, test: {T}test_rail}}\n"
    ws = _project(tmp_path, {"tests/test_board.py": _TESTS, "sequences/seq.yaml": text})
    _editor(ws).add(_offered(ws)["power_on"], section="setup")
    assert ws.text("sequence", "seq").startswith(text)
    assert list(_content(ws)) == [word, "setup"]


def test_another_test_keeps_what_fits_and_says_what_it_dropped(tmp_path: Path) -> None:
    steps = f"""\
steps:
  - name: a  # kept
    test: {T}test_rail
    params: {{load: 2}}
    sweeps: [{{load: [1, 2]}}]
    limits: {{v_rail: {{high: 4, unit: V}}}}
    retry: {{max_retries: 1}}
"""
    ws = _named(tmp_path, steps)
    profile = "sequence: seq\nsteps:\n  a: {{params: {{load: 3}}, description: d}}\n"
    (tmp_path / "profiles/bench.yaml").write_text(profile.replace("{{", "{").replace("}}", "}"))
    (tmp_path / "profiles/outer.yaml").write_text("sequence: caller\n")
    found = _offered(ws)
    editing = _editor(ws)
    editing.swap("a", found["ripple"])
    assert editing.said == "a runs ripple now. Dropped: limits v_rail"
    assert _content(ws)["steps"][0]["params"] == {"load": 2}
    assert _content(ws)["steps"][0]["sweeps"] == [{"load": [1, 2]}]
    assert "name: a  # kept" in ws.text("sequence", "seq")

    editing = _editor(ws)
    editing.swap("a", found["power_on"])
    assert editing.said == "a runs power_on now. Dropped: params load, sweep load"
    step = _content(ws)["steps"][0]
    assert step == {"name": "a", "action": f"{T}power_on", "retry": {"max_retries": 1}}
    assert _content(ws, "bench", "profile")["steps"]["a"] == {"description": "d"}

    editing = _editor(ws)
    editing.swap("a", found["other"])
    assert editing.said == "a runs other now. Dropped: retry"
    assert _content(ws)["steps"][0] == {"name": "a", "sequence": "other"}
    ws.undo()
    ws.undo()
    ws.undo()
    assert not ws.changed()


def test_the_step_a_problem_is_in_after_a_change(tmp_path: Path) -> None:
    ws = _named(tmp_path)
    assert not ws.check().problems
    assert _file(ws).startswith("auto_answers")
    assert data.fitted_name("  a b  ") == "a_b"


def _root() -> None:
    ui.label("root")


def _tap(user, label: str, by: str = "aria-label") -> None:
    """A click on the plain element of that name."""
    [found] = [e for e in list(user.client.elements.values()) if e.props.get(by) == label]
    # ``UserInteraction.trigger`` cannot: the click rebuilds what was clicked
    for listener in list(found._event_listeners.values()):
        arguments = GenericEventArguments(sender=found, client=user.client, args={})
        with user.client:
            handle_event(listener.handler, arguments)


async def test_the_page_adds_ticks_and_deletes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    conftest = "import pytest\n\n\n@pytest.fixture\ndef psu():\n    pass\n"
    files = {"tests/test_board.py": _TESTS, "tests/conftest.py": conftest}
    ws = _project(tmp_path, files | {"sequences/other.yaml": _OTHER})
    ws.new("sequence", "seq", {"steps": []})
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(session, "workspace", lambda _root: ws)
    async with user_simulation(root=_root) as user:
        ui.page("/sequences/{sequence_id}/edit")(editor.sequence_editor_page)
        await user.open("/sequences/seq/edit")
        await user.should_see("Start with what you want to check", retries=100)
        _tap(user, "power_on. Supply on.", "title")  # the column
        await user.should_see("Added power_on", retries=100)
        assert _content(ws)["steps"] == [{"name": "power_on", "action": f"{T}power_on"}]

        _tap(user, "rail. One output rail at one load.", "title")
        await user.should_see("Added rail", retries=100)
        _tap(user, "Select power_on")
        _tap(user, "Select rail")
        await user.should_see("2 selected", retries=50)
        _tap(user, "Duplicate", "label")
        await user.should_see("Duplicated 2 steps", retries=100)
        assert _order(ws) == ["power_on", "power_on_2", "rail", "rail_2"]

        _tap(user, "Undo")
        await user.should_not_see("rail_2", retries=50)
        _tap(user, "Select rail")
        _tap(user, "Delete", "label")
        await user.should_see("Deleted rail", retries=50)
        assert _order(ws) == ["power_on"]


def test_a_new_file_is_written_in_the_order_it_runs(tmp_path: Path) -> None:
    ws = _project(tmp_path, {"tests/test_board.py": _TESTS})
    ws.new("sequence", "fresh", {"steps": []})
    found = _offered(ws, "fresh")
    _editor(ws, "fresh").add(found["rail"])
    _editor(ws, "fresh").add(found["wait_for"], section="cleanup")
    _editor(ws, "fresh").add(found["power_on"], section="setup")
    assert list(ws.content("sequence", "fresh")) == ["setup", "steps", "cleanup"]
    assert not [p for p in ws.check().problems if p.id == "fresh"]


def test_a_test_that_starts_with_a_digit_keeps_its_whole_name(tmp_path: Path) -> None:
    ws = _project(
        tmp_path,
        {
            "tests/test_board.py": "def test_3v3_rail(load=1.0):\n    pass\n",
            "sequences/seq.yaml": "steps: []\n",
        },
    )
    assert _editor(ws).add(_offered(ws)["3v3_rail"]) == "test_3v3_rail"
