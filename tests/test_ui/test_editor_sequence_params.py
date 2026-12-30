"""The sequence editor's Params tab: what a line shows, and what typing in it writes.

The projects here are temporary and hold no run history, so no daemon starts.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from nicegui import ui
from nicegui.testing.user_simulation import user_simulation

from testerkit.editing import Workspace
from testerkit.execution.sequence import plan_step, resolve_step_params
from testerkit.execution.test_source import TestSource, source_loader
from testerkit.models.sequence import ActionStep, TestStepConfig
from testerkit.store import load_sequence
from testerkit.ui.editor import session
from testerkit.ui.editor.values import Refused, as_typed, typed
from testerkit.ui.pages.sequences import editor, params
from tests.test_ui.test_editor_sequences import _editor, _file, _project, _sequence

_TESTS = """\
def test_rail(verify, load, vin: float = 12.0, label="3V3", sense=False):
    verify("v_rail", 3.3, unit="V")


def test_usb(measure, ports, supply_v=5.0):
    pass
"""
T = "tests/test_params.py::"
_SEQ = f"""\
params: {{vin: 12.0}}
steps:
  - name: ask
    prompt: {{message: "Load?", prompt_type: number}}
    auto_answer: 1
  # the rail
  - name: rail
    test: {T}test_rail
  - name: usb
    test: {T}test_usb
"""


def _params(root: Path, sequence: str = _SEQ, **more: str) -> Workspace:
    files = {"tests/test_params.py": _TESTS, "sequences/seq.yaml": sequence}
    files.update({f"sequences/{name}.yaml": text for name, text in more.items()})
    return _project(root, files)


def _held(ws: Workspace, step: str) -> dict:
    steps = ws.content("sequence", "seq")["steps"]
    return next(s for s in steps if s["name"] == step).get("params", {})


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("12", 12),
        ("-3.5", -3.5),
        ("1e3", 1000.0),
        ("true", True),
        ("False", False),
        ("[1, 2]", [1, 2]),
        ('["a, b", c, [true]]', ["a, b", "c", [True]]),
        ("[]", []),
        ("ttyUSB0", "ttyUSB0"),
        ('"12"', "12"),
        ("'[1]'", "[1]"),
        ("hello, world", "hello, world"),
        ("nan", "nan"),
    ],
)
def test_what_typed_text_is(text: str, value: object) -> None:
    found = typed(text)
    assert found == value and type(found) is type(value)


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("1, 2", "“1, 2” is not one value. Write [1, 2] to send the whole list."),
        ("[1, 2", "“[1, 2” has no closing ]. Write a list as [1, 2]."),
        ("{a: 1}", "“{a: 1}” cannot be typed here. Put quotes around it to send it as text."),
    ],
)
def test_what_cannot_be_typed(text: str, said: str) -> None:
    with pytest.raises(Refused) as refused:
        typed(text)
    assert str(refused.value) == said


@pytest.mark.parametrize(
    "value", [12, 2.5, True, [1, "a, b", [False]], "plain", "12", "true", "[x]", "", " pad "]
)
def test_a_value_is_shown_as_it_can_be_typed_again(value: object) -> None:
    assert typed(as_typed(value)) == value


def test_text_that_is_a_param_name_is_shown_in_quotes() -> None:
    assert as_typed("vin", ["vin"]) == '"vin"'


def test_a_list_is_one_value_and_reaches_the_test(tmp_path: Path) -> None:
    ws = _params(tmp_path)
    _editor(ws).param("usb", "ports", "[1, 2]")
    ws.save()
    path = tmp_path / "sequences/seq.yaml"
    sequence = load_sequence(path)
    step = sequence.all_steps[2]
    assert isinstance(step, TestStepConfig | ActionStep)
    func, code = source_loader(tmp_path)(step)
    effective, rows, _ = plan_step(sequence, step, code, {}, path)
    assert func is not None and rows == [{}]  # one vector: a list is not a sweep
    given = resolve_step_params(step, sequence, func, effective.params, path)
    assert given == {"ports": [1, 2]}


def test_numbers_with_commas_change_nothing(tmp_path: Path) -> None:
    ws = _params(tmp_path)
    with pytest.raises(Refused, match=r"Write \[1, 2\] to send the whole list"):
        _editor(ws).param("usb", "ports", "1, 2")
    assert not ws.changed()


def test_a_bare_name_is_a_link_and_a_quoted_one_is_text(tmp_path: Path) -> None:
    ws = _params(tmp_path)
    _editor(ws).param("rail", "vin", "vin")
    _editor(ws).param("rail", "label", '"vin"')
    _editor(ws).param("rail", "load", "off")
    ws.save()
    reopened = Workspace(tmp_path)
    assert _held(reopened, "rail") == {"vin": {"param": "vin"}, "label": "vin", "load": "off"}
    loaded = load_sequence(tmp_path / "sequences/seq.yaml").all_steps[1]
    assert loaded.params["load"] == "off"
    assert "# the rail" in _file(reopened)


def test_an_empty_field_takes_the_key_out(tmp_path: Path) -> None:
    ws = _params(tmp_path)
    _editor(ws).param("rail", "vin", "5")
    _editor(ws).param("rail", "load", "1")
    _editor(ws).param("rail", "vin", " ")
    assert _held(ws, "rail") == {"load": 1}
    _editor(ws).param("rail", "load", "")
    assert "params" not in ws.content("sequence", "seq")["steps"][1]


def test_a_value_of_another_type_has_validate_s_message(tmp_path: Path) -> None:
    ws = _params(tmp_path)
    _editor(ws).param("rail", "load", "1")
    _editor(ws).param("rail", "vin", "high")
    [problem] = ws.check().problems
    assert problem.problem == (
        "'high' is text, but the test's default for `vin` (12.0) is a number"
    )


def test_an_answer_of_an_earlier_question(tmp_path: Path) -> None:
    ws = _params(tmp_path)
    _editor(ws).answer("rail", "load", "ask")
    assert _held(ws, "rail") == {"load": {"output": "ask"}}
    assert not ws.check().problems


def _lines(ws: Workspace, step: str) -> dict[str, params.ParamLine]:
    return {line.name: line for line in params.step_params(_sequence(ws), step).lines}


_KINDS = """\
import pytest


@pytest.fixture
def jig():
    pass


@pytest.mark.parametrize("temp", [25, 85])
@pytest.mark.testerkit_params(gain=2)
def test_all(verify, jig, request, temp, gain, load, ripple=1 / 3, vin=12.0, name="a"):
    pass


def test_walk(vectors, load=1.0):
    pass
"""


def test_the_lines_of_a_step_follow_the_code(tmp_path: Path) -> None:
    ws = _params(
        tmp_path,
        "params: {vin: 12.0}\n"
        "steps:\n"
        "  - name: ask\n    prompt: {message: m, prompt_type: number}\n"
        "  - name: all\n    test: tests/test_kinds.py::test_all\n"
        "    params: {vin: {param: vin}, name: vin, nope: 1}\n",
    )
    (tmp_path / "tests/test_kinds.py").write_text(_KINDS, encoding="utf-8")
    lines = _lines(ws, "all")
    assert list(lines) == ["temp", "gain", "load", "ripple", "vin", "name", "nope"]
    assert lines["temp"].swept and not lines["temp"].needs
    assert (lines["gain"].text, lines["gain"].default, lines["gain"].needs) == ("", "2", False)
    assert lines["load"].needs and not lines["load"].default and not lines["load"].reset
    assert (lines["ripple"].default, lines["ripple"].needs) == ("1 / 3", False)
    assert (lines["vin"].text, lines["vin"].linked, lines["vin"].default) == ("vin", True, "12")
    assert (lines["name"].text, lines["name"].linked, lines["name"].reset) == ('"vin"', False, True)
    assert lines["nope"].note == "The test has no argument `nope`."
    assert ("answer of ask", "") in lines["load"].offers


def test_a_swept_argument_has_no_value_and_a_role_is_said(tmp_path: Path) -> None:
    station = "name: s\ninstruments:\n  psu2: {type: psu, driver: d.P, mock: true}\n"
    ws = _params(
        tmp_path,
        "steps:\n"
        "  - name: rail\n    test: tests/test_params.py::test_rail\n"
        "    sweeps: [{load: [1, 2]}]\n    roles: {sense: psu2}\n"
        "    params: {load: 3}\n",
    )
    (tmp_path / "stations").mkdir()
    (tmp_path / "stations/s.yaml").write_text(station, encoding="utf-8")
    lines = _lines(ws, "rail")
    assert lines["load"].swept and lines["load"].text == "" and not lines["load"].needs
    assert lines["sense"].said == "set by `roles:` to psu2"


def test_the_params_of_a_call_are_those_of_the_called_file(tmp_path: Path) -> None:
    ws = _params(
        tmp_path,
        "params: {baud: 9600}\nsteps:\n  - name: comms\n    sequence: comms\n"
        "    params: {port: {param: baud}}\n",
        comms="params: {baud: 115200, port: a, retries: null}\n"
        "steps: [{name: one, test: tests/test_params.py::test_usb, params: {ports: 1}}]\n",
    )
    lines = _lines(ws, "comms")
    assert list(lines) == ["baud", "port", "retries"]
    assert (lines["baud"].default, lines["baud"].needs) == ("115200", False)
    assert (lines["port"].text, lines["port"].default, lines["port"].linked) == ("baud", "a", True)
    assert lines["retries"].needs
    assert not any(text.startswith("answer of") for li in lines.values() for text, _ in li.offers)


def test_the_default_profile_gives_a_value(tmp_path: Path) -> None:
    ws = _params(tmp_path)
    (tmp_path / "testerkit.yaml").write_text("name: x\ndefault_profile: bench\n", "utf-8")
    (tmp_path / "profiles").mkdir()
    (tmp_path / "profiles/bench.yaml").write_text(
        "sequence: seq\nsteps: {rail: {params: {load: 1}}}\n", "utf-8"
    )
    load = _lines(ws, "rail")["load"]
    assert not load.needs and load.default == "set by profile bench"


# what every argument of the examples' tests is, when no sequence gives it anything
_EXAMPLE_ARGUMENTS = {
    "01-vanilla": {"test_rail_holds_across_input": {"vin": "swept"}},
    "02-verify": {"test_rail_holds_across_input": {"vin": "swept"}},
    "03-inline-limits": {
        # its sweep is `linear(...)`, which only running the file would tell
        "test_rail_holds_across_input": {"vin": "value"},
        "test_warmup": {"voltage": "swept"},
        "test_load_regulation": {"voltage": "swept", "current": "swept"},
        "test_cooldown": {"voltage": "swept"},
        "test_load_sweep": {"voltage": "swept"},
    },
    "04-sequence": {"test_rail_holds_across_input": {"vin": "needs"}},
    "05-part-spec": {"test_rail_holds_across_input": {"vin": "needs"}},
    "06-station-instruments": {"test_rail_holds_across_input": {"vin": "needs"}},
    "07-profiles": {"test_rail_holds_across_input": {"vin": "needs"}},
}
_EXAMPLES = Path(__file__).parents[2] / "examples"


@pytest.mark.parametrize(
    "example", sorted(p.name for p in _EXAMPLES.iterdir() if (p / "tests").is_dir())
)
def test_every_argument_of_every_example_is_shown_as_what_it_is(example: str) -> None:
    root = _EXAMPLES / example
    refs = []
    for path in sorted((root / "tests").glob("test_*.py")):
        for found in TestSource(path).functions:
            if found.name.startswith("test_"):
                owner = f"{found.class_name}::" if found.class_name else ""
                refs.append(f"{path.relative_to(root).as_posix()}::{owner}{found.name}")
    steps = [{"name": f"s{n}", "test": ref} for n, ref in enumerate(refs)]
    ws = Workspace(root)  # never saved
    ws.new("sequence", "every_argument", {"steps": steps})
    sequence = _sequence(ws, "every_argument")
    found = {}
    for step, ref in zip(steps, refs, strict=True):
        shown = params.step_params(sequence, step["name"])
        assert not shown.note or ref.endswith("::test_rail_holds_across_input")
        if lines := shown.lines:
            found[ref.rpartition("::")[2]] = {
                line.name: "swept" if line.swept else "needs" if line.needs else "value"
                for line in lines
            }
    assert found == _EXAMPLE_ARGUMENTS.get(example, {})


_SHARED = f"""\
params: {{vin: 12.0}}
limits:
  v_rail: {{low: {{param: low}}, unit: V}}
steps:
  - name: rail
    test: {T}test_rail
    params: {{vin: {{param: vin}}, load: 1}}
  - name: other
    test: {T}test_rail
    params: {{load: 2}}
"""


def test_a_param_of_the_sequence_says_who_uses_it(tmp_path: Path) -> None:
    ws = _params(tmp_path, _SHARED.replace("{vin: 12.0}", "{vin: 12.0, low: 3, spare: a}"))
    lines = {line.name: line for line in params.sequence_params(_sequence(ws))}
    assert (lines["vin"].text, lines["vin"].used_by) == ("12", ["rail"])
    assert lines["low"].used_by == ["the whole sequence's limits"]
    assert (lines["spare"].text, lines["spare"].used_by) == ("a", [])


def test_a_used_param_is_not_removed(tmp_path: Path) -> None:
    ws = _params(tmp_path, _SHARED.replace("{vin: 12.0}", "{vin: 12.0, low: 3, spare: a}"))
    with pytest.raises(Refused) as refused:
        _editor(ws).remove_param("vin")
    assert str(refused.value) == "vin is used by rail. Take it out there first."
    assert not ws.changed()
    _editor(ws).remove_param("spare")
    assert ws.content("sequence", "seq")["params"] == {"vin": 12.0, "low": 3}


def test_the_last_param_takes_the_key_with_it(tmp_path: Path) -> None:
    ws = _params(tmp_path, _SEQ)
    _editor(ws).remove_param("vin")
    assert "params" not in ws.content("sequence", "seq")


def test_a_new_param_takes_the_default_a_test_has(tmp_path: Path) -> None:
    ws = _params(tmp_path)
    assert params.suggested(_sequence(ws)) == ["label", "load", "ports", "sense", "supply_v"]
    assert _editor(ws).add_param("supply v") is True
    assert ws.content("sequence", "seq")["params"] == {"vin": 12.0, "supply_v": 5.0}
    assert _held(ws, "usb") == {}  # no step is changed
    with pytest.raises(Refused, match="vin is already a param."):
        _editor(ws).add_param("vin")


def test_a_param_is_not_written_without_a_value(tmp_path: Path) -> None:
    ws = _params(tmp_path)
    assert _editor(ws).add_param("ports") is False
    assert not ws.changed()
    _editor(ws).param(None, "ports", "[1, 2]")
    assert ws.content("sequence", "seq")["params"] == {"vin": 12.0, "ports": [1, 2]}
    with pytest.raises(Refused, match="ports needs a value."):
        _editor(ws).param(None, "ports", "")
    _editor(ws).param(None, "ports", "vin")  # in the sequence's own params this is text
    assert ws.content("sequence", "seq")["params"]["ports"] == "vin"


def test_the_first_param_of_a_new_file(tmp_path: Path) -> None:
    ws = _params(tmp_path)
    ws.new("sequence", "fresh", {"steps": []})
    _editor(ws, "fresh").param(None, "vin", "5")
    assert ws.content("sequence", "fresh")["params"] == {"vin": 5}


@pytest.mark.parametrize("text", ["007", "0123", "-007", "00.5"])
def test_a_code_with_a_leading_zero_is_text(tmp_path: Path, text: str) -> None:
    assert typed(text) == text
    ws = _params(tmp_path)
    _editor(ws).param("rail", "label", text)
    ws.save()
    assert f"'{text}'" in _file(ws) or f'"{text}"' in _file(ws)
    assert load_sequence(tmp_path / "sequences/seq.yaml").all_steps[1].params["label"] == text


@pytest.mark.parametrize(("text", "value"), [("0", 0), ("0.5", 0.5), ("-0.5", -0.5), ("1e3", 1e3)])
def test_a_number_that_starts_with_zero_is_a_number(text: str, value: float) -> None:
    assert typed(text) == value and type(typed(text)) is type(value)


def test_typing_an_answer_takes_it(tmp_path: Path) -> None:
    ws = _params(tmp_path)
    _editor(ws).param("rail", "load", "answer of ask")
    assert _held(ws, "rail") == {"load": {"output": "ask"}}
    _editor(ws).param("rail", "load", "answer of nobody")
    assert _held(ws, "rail") == {"load": "answer of nobody"}
    _editor(ws).param("rail", "load", "5")
    assert _held(ws, "rail") == {"load": 5}


def test_text_that_reads_as_an_answer_is_shown_in_quotes(tmp_path: Path) -> None:
    ws = _params(tmp_path)
    _editor(ws).param("rail", "label", '"answer of ask"')
    lines = {line.name: line for line in params.step_params(_sequence(ws), "rail").lines}
    assert lines["label"].text == '"answer of ask"' and not lines["label"].answered


def test_a_line_offers_what_exists(tmp_path: Path) -> None:
    ws = _params(tmp_path)
    lines = {line.name: line for line in params.step_params(_sequence(ws), "rail").lines}
    assert lines["vin"].offers == [("vin", "whole sequence"), ("answer of ask", "")]
    assert params.offering(list(lines.values())) == (
        "A field offers the sequence’s params and earlier answers."
    )
    first = {line.name: line for line in params.step_params(_sequence(ws), "usb").lines}
    assert first["ports"].offers == lines["vin"].offers
    alone = f"steps:\n  - name: rail\n    test: {T}test_rail\n"
    ws = _params(tmp_path / "none", alone)
    found = params.step_params(_sequence(ws), "rail").lines
    assert all(not line.offers for line in found) and params.offering(found) == ""


def test_one_param_is_a_chip_and_more_are_one(tmp_path: Path) -> None:
    ws = _params(tmp_path)
    _editor(ws).param("rail", "load", "0.5")
    assert [c.text for c in _sequence(ws).rows["rail"].chips] == ["load 0.5"]
    _editor(ws).param("rail", "label", "5V0")
    _editor(ws).param("rail", "vin", "vin")
    _editor(ws).set("rail", "skip", True)
    skipped, many = _sequence(ws).rows["rail"].chips
    assert (skipped.text, many.text) == ("skipped", "3 params")
    assert many.title == "load 0.5, label 5V0, vin = vin"


def _root() -> None:
    ui.label("root")


async def test_the_params_tab(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from tests.test_ui.test_editor_part_page import _press, _type

    ws = _params(tmp_path)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(session, "workspace", lambda _root: ws)
    async with user_simulation(root=_root) as user:
        ui.page("/sequences/{sequence_id}/edit")(editor.sequence_editor_page)
        await user.open("/sequences/seq/edit?select=s|usb")
        said = "A field offers the sequence’s params and earlier answers."
        await user.should_see(said, retries=100)
        await user.should_see("whole sequence")
        await user.should_see("answer of ask")
        _type(user, "ports", "1, 2")
        await user.should_see("Write [1, 2] to send the whole list.", retries=50)
        assert not ws.changed()
        _type(user, "ports", "[1, 2]")
        await user.should_see("usb: ports changed", retries=50)
        assert _held(ws, "usb") == {"ports": [1, 2]}
        _press(user, "↺ default")
        await user.should_see("usb: ports set back", retries=50)

        await user.open("/sequences/seq/edit?select=settings")
        await user.should_see("vin is not used by any step yet", retries=100)
        _type(user, "Add a param", "ports")
        await user.should_see("ports is not used by any step yet", retries=50)
        assert "ports" not in ws.content("sequence", "seq")["params"]
        _type(user, "ports", "[3]")
        await user.should_see("ports changed", retries=50)
        assert ws.content("sequence", "seq")["params"]["ports"] == [3]
