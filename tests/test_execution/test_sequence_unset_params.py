"""A value that nothing gives stops the run only if a step that is going to run needs it.

Pytester runs write to the project data dir; runs are found by a unique
``--uut-serial-number``.
"""

from __future__ import annotations

import textwrap
import uuid

import pytest

from testerkit.analysis.runs_query import RunsQuery
from testerkit.cli.validate import FileResult, validate_project
from testerkit.ui.pages.sequences.editor_data import short_warnings
from tests.test_execution.inner_run import run_pytest
from tests.test_execution.test_sequence_run import INI

pytest_plugins = ["pytester"]

TESTS = textwrap.dedent(
    """
    from pathlib import Path


    def test_look(dmm):
        Path("looked.txt").write_text("x")


    def test_supply(supply):
        Path("supplied.txt").write_text(repr(supply))


    def test_needs(vin):
        pass


    def setup_supply(supply=1.0):
        pass
    """
)

DRIVERS = textwrap.dedent(
    """
    from pathlib import Path


    class Dmm:
        manufacturer = "Acme"
        model = "M1"
        serial = "SN-1"

        def __init__(self, resource_name=""):
            Path("connected.txt").write_text("x")

        def disconnect(self):
            pass
    """
)

# `supply` has no value; `look` does not use it, `power` does.
UNSET = """
params: {supply: }
steps:
  - name: look
    test: tests/test_x.py::test_look
  - name: power
    test: tests/test_x.py::test_supply
    params: {supply: {param: supply}}
"""


def _project(pytester: pytest.Pytester, **sequences: str) -> None:
    pytester.makeini(INI)
    files = {
        # Puts the project on the path, so the station can import its driver.
        "conftest.py": "",
        "drivers.py": DRIVERS,
        "testerkit.yaml": "name: demo\ndefault_station: bench\n",
        "instruments/acme_m1.yaml": "manufacturer: Acme\nmodel: M1\ntype: dmm\n",
        "stations/bench.yaml": "instruments:\n  dmm:\n    definition: acme_m1\n"
        "    driver: drivers.Dmm\n    resource_name: R1\n",
        "tests/test_x.py": TESTS,
        **{f"sequences/{name}.yaml": text for name, text in sequences.items()},
    }
    for relative, text in files.items():
        target = pytester.path / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)


def _run(pytester: pytest.Pytester, *args: str) -> tuple[int, str, str]:
    serial = uuid.uuid4().hex
    result = run_pytest(pytester, *args, f"--uut-serial-number={serial}")
    return int(result.ret), "\n".join(result.outlines + result.errlines), serial


def _refused(pytester: pytest.Pytester, *args: str) -> str:
    """The text of a run that stopped before anything connected, ran or was saved."""
    ret, out, serial = _run(pytester, *args)
    assert ret == pytest.ExitCode.USAGE_ERROR, out
    for name in ("connected.txt", "looked.txt", "supplied.txt"):
        assert not (pytester.path / name).exists(), name
    with RunsQuery() as rq:
        assert rq.list_recent(limit=1, uut_serial_number=serial, include_incomplete=True) == []
    return out


def _passes(pytester: pytest.Pytester, *args: str) -> str:
    ret, out, _ = _run(pytester, *args)
    assert ret == 0, out
    return out


@pytest.mark.parametrize("written", ["supply: ", "supply: null"])
def test_a_step_that_needs_the_value_stops_the_run(pytester: pytest.Pytester, written: str) -> None:
    _project(pytester, seq=UNSET.replace("supply: }", f"{written}}}", 1))
    out = _refused(pytester, "--sequence", "seq")
    assert "seq.yaml: params.supply: `supply` has no value; step `power` needs it" in out
    assert "Fix: give it a value here, or pass it from the sequence that calls this one" in out


@pytest.mark.parametrize(
    "selection",
    [["-k", "look"], ["sequences/seq.yaml::look"], ["--deselect", "sequences/seq.yaml::power"]],
)
def test_a_run_that_leaves_the_step_out_goes_on(
    pytester: pytest.Pytester, selection: list[str]
) -> None:
    _project(pytester, seq=UNSET)
    named = [] if "::" in selection[0] else ["--sequence", "seq"]
    _passes(pytester, *named, *selection)
    assert (pytester.path / "looked.txt").exists()
    assert not (pytester.path / "supplied.txt").exists()


def test_a_listing_warns_and_lists_every_step(pytester: pytest.Pytester) -> None:
    _project(
        pytester,
        seq=UNSET
        + """  - name: swept
    test: tests/test_x.py::test_supply
    sweeps: [{supply: {param: supply}}]
  - name: argument
    test: tests/test_x.py::test_needs
""",
    )
    out = _passes(pytester, "--sequence", "seq", "--collect-only")
    for step in ("look", "power", "swept", "argument"):
        assert f"<SequenceStepItem {step}>" in out, out
    assert "params.supply: `supply` has no value; steps `power`, `swept` need it" in out
    assert "argument `vin` of `tests/test_x.py::test_needs` is not a fixture" in out


def test_a_skipped_step_needs_nothing(pytester: pytest.Pytester) -> None:
    _project(pytester, seq=UNSET + "    skip: true\n")
    _passes(pytester, "--sequence", "seq")


@pytest.mark.parametrize(
    "steps",
    [
        # A step that the selected one requires.
        """
steps:
  - name: power
    test: tests/test_x.py::test_supply
    params: {supply: {param: supply}}
  - name: look
    test: tests/test_x.py::test_look
    requires: [power]
""",
        """
setup:
  - name: power
    action: tests/test_x.py::setup_supply
    params: {supply: {param: supply}}
steps:
  - name: look
    test: tests/test_x.py::test_look
""",
        """
steps:
  - name: look
    test: tests/test_x.py::test_look
cleanup:
  - name: power
    action: tests/test_x.py::setup_supply
    params: {supply: {param: supply}}
""",
    ],
    ids=["required", "setup", "cleanup"],
)
def test_steps_that_come_with_a_selected_one_count(pytester: pytest.Pytester, steps: str) -> None:
    _project(pytester, seq="params: {supply: }" + steps)
    assert "step `power` needs it" in _refused(pytester, "--sequence", "seq", "-k", "look")


@pytest.mark.parametrize(
    "use",
    [
        "    sweeps: [{supply: {param: supply}}]\n",
        "    sweeps: [{supply: [{param: supply}, 2]}]\n",
        "    params: {supply: 1}\n    limits: {v: {low: {param: supply}, high: 4}}\n",
    ],
    ids=["whole sweep", "swept value", "limit bound"],
)
def test_every_kind_of_reference(pytester: pytest.Pytester, use: str) -> None:
    seq = UNSET.replace("    params: {supply: {param: supply}}\n", use)
    _project(pytester, seq=seq)
    assert "step `power` needs it" in _refused(pytester, "--sequence", "seq")
    _passes(pytester, "--sequence", "seq", "-k", "look")


def test_a_prompt_step_and_the_loop_of_the_sequence(pytester: pytest.Pytester) -> None:
    _project(
        pytester,
        seq=UNSET
        + """  - name: ask
    prompt: {message: Set the supply}
    params: {level: {param: supply}}
""",
        loop="""
params: {supply: , extra: 1}
sweeps: [{extra: [{param: supply}]}]
steps:
  - name: look
    test: tests/test_x.py::test_look
""",
    )
    assert "steps `power`, `ask` need it" in _refused(pytester, "--sequence", "seq")
    assert "step `look` needs it" in _refused(pytester, "--sequence", "loop")


CALLEE = UNSET
CALLER = "steps:\n  - name: s\n    sequence: seq\n"


def test_a_call_that_does_not_give_the_value(pytester: pytest.Pytester) -> None:
    _project(pytester, seq=CALLEE, caller=CALLER)
    out = _refused(pytester, "--sequence", "caller")
    assert (
        "caller.yaml: steps.s.params.supply: `supply` of `seq` has no value; "
        "step `s/power` needs it"
    ) in out
    _passes(pytester, "--sequence", "caller", "-k", "look")


def test_a_call_that_passes_its_own_param_without_a_value(pytester: pytest.Pytester) -> None:
    _project(
        pytester,
        seq=CALLEE.replace("supply: }", "supply: 5.0}", 1),
        caller="params: {volts: }\n" + CALLER + "    params: {supply: {param: volts}}\n",
    )
    out = _refused(pytester, "--sequence", "caller")
    assert "caller.yaml: params.volts: `volts` has no value; step `s/power` needs it" in out
    _passes(pytester, "--sequence", "caller", "-k", "look")


@pytest.mark.parametrize(
    "caller",
    [
        CALLER + "    params: {supply: 2}\n",
        CALLER + "    sweeps: [{supply: [2]}]\n",
        "params: {volts: 2}\n" + CALLER + "    params: {supply: {param: volts}}\n",
        "params: {volts: }\nsweeps: [{volts: [2]}]\n"
        + CALLER
        + "    params: {supply: {param: volts}}\n",
    ],
    ids=["params", "sweeps", "reference", "swept param of the caller"],
)
def test_a_call_that_gives_the_value(pytester: pytest.Pytester, caller: str) -> None:
    _project(pytester, seq=CALLEE, caller=caller)
    _passes(pytester, "--sequence", "caller")
    assert (pytester.path / "supplied.txt").read_text() == "2"


def test_the_loop_and_the_profile_give_the_value(pytester: pytest.Pytester) -> None:
    _project(pytester, seq=UNSET, loop="sweeps: [{supply: [2]}]\n" + UNSET.lstrip())
    _passes(pytester, "--sequence", "loop")
    (pytester.path / "profiles").mkdir()
    (pytester.path / "profiles" / "p.yaml").write_text("sequence: seq\nparams: {supply: 2}\n")
    _passes(pytester, "--sequence", "seq", "--test-profile", "p")
    assert (pytester.path / "supplied.txt").read_text() == "2"


ARGUMENT = """
steps:
  - name: look
    test: tests/test_x.py::test_look
  - name: power
    test: tests/test_x.py::test_needs
"""


def test_an_argument_with_no_value_has_the_same_rule(pytester: pytest.Pytester) -> None:
    _project(pytester, seq=ARGUMENT)
    out = _refused(pytester, "--sequence", "seq")
    assert "argument `vin` of `tests/test_x.py::test_needs` is not a fixture" in out
    _passes(pytester, "--sequence", "seq", "-k", "look")


def _validated(pytester: pytest.Pytester, name: str) -> FileResult:
    report = validate_project(pytester.path, [pytester.path / "sequences" / f"{name}.yaml"])
    (result,) = report.files
    return result


def test_validate_passes_with_a_note(pytester: pytest.Pytester) -> None:
    _project(pytester, seq=UNSET, caller=CALLER)
    own = _validated(pytester, "seq")
    assert own.status == "passed", own.errors
    assert (
        "note: params.supply: `supply` has no value, so step `power` can't run until it has one; "
        "give it a value here, or pass it from the sequence that calls this one"
    ) in own.previews
    assert own.warnings == []  # a note is no `warning:`
    assert short_warnings("power", own.step_warnings) == [
        "`supply` has no value, so this step can't run until it has one. Give it a value here, "
        "or pass it from the sequence that calls this one."
    ]
    caller = _validated(pytester, "caller")
    assert caller.status == "passed", caller.errors
    assert any(
        line.startswith("note: steps.s.params.supply: `supply` of `seq` has no value, so step `s/")
        for line in caller.previews
    )


def test_validate_says_nothing_of_a_value_that_is_given(pytester: pytest.Pytester) -> None:
    _project(pytester, seq=UNSET, caller=CALLER + "    params: {supply: 2}\n")
    result = _validated(pytester, "caller")
    assert result.status == "passed", result.errors
    assert not [line for line in result.previews if line.startswith("note:")]


def test_an_empty_value_on_a_call_does_not_take_the_default(pytester: pytest.Pytester) -> None:
    _project(
        pytester,
        seq=UNSET.replace("supply: }", "supply: 5.0}", 1),
        caller=CALLER + "    params: {supply: }\n",
    )
    out = _refused(pytester, "--sequence", "caller")
    assert "steps.s.params.supply: `supply` of `seq` has no value; step `s/power` needs it" in out
    _passes(pytester, "--sequence", "caller", "-k", "look")
    assert _validated(pytester, "caller").status == "passed"


@pytest.mark.parametrize(
    "caller",
    [CALLER, CALLER + "    params: {supply: }\n"],
    ids=["left out", "empty"],
)
def test_no_note_for_a_value_the_default_profile_gives(
    pytester: pytest.Pytester, caller: str
) -> None:
    _project(pytester, seq=UNSET, caller=caller)
    (pytester.path / "profiles").mkdir()
    (pytester.path / "profiles" / "p.yaml").write_text("sequence: seq\nparams: {supply: 2}\n")
    (pytester.path / "profiles" / "c.yaml").write_text(
        "sequence: caller\nsteps: {s: {params: {supply: 2}}}\n"
    )
    for profile, name in (("p", "seq"), ("c", "caller")):
        (pytester.path / "testerkit.yaml").write_text(f"name: demo\ndefault_profile: {profile}\n")
        result = _validated(pytester, name)
        assert result.status == "passed", result.errors
        assert not [line for line in result.previews if line.startswith("note:")]


def test_a_limit_at_the_top_is_said_to_apply_to_the_step(pytester: pytest.Pytester) -> None:
    """Whether the test uses the limit is not known before the run, so it is not "needed"."""
    seq = "limits: {v: {low: {param: supply}, high: 4}}\n" + UNSET.replace(
        "    params: {supply: {param: supply}}\n", "    params: {supply: 1}\n"
    )
    _project(pytester, seq=seq)
    said = "`supply` has no value; the limit `v` at the top of the sequence uses it and applies to"
    out = _refused(pytester, "--sequence", "seq")
    assert f"{said} steps `look`, `power`" in out
    assert "need" not in out
    result = _validated(pytester, "seq")
    assert result.status == "passed", result.errors
    assert result.notes[0].problem == f"{said} steps `look`, `power`"
    assert "`supply` has no value; the limit" in short_warnings("power", result.step_warnings)[-1]


ASKS = """
params: {supply: }
auto_answers: {level: {param: supply}}
steps:
  - name: ask
    prompt: {message: Read the meter, prompt_type: text}
    auto_answer: {param: supply}
  - name: look
    test: tests/test_x.py::test_look
    prompts: {level: {message: Level, prompt_type: text}}
"""


def test_an_auto_answer_counts_only_with_auto_answers_on(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("TESTERKIT_USE_AUTO_ANSWERS", raising=False)  # the suite sets it
    _project(pytester, seq=ASKS)
    assert "has no value" not in _passes(pytester, "--sequence", "seq", "--collect-only")
    out = _passes(pytester, "--sequence", "seq", "--collect-only", "--use-auto-answers")
    assert "steps `ask`, `look` need it" in out
    assert _validated(pytester, "seq").notes == []
    (pytester.path / "profiles").mkdir()
    (pytester.path / "profiles" / "p.yaml").write_text("sequence: seq\nuse_auto_answers: true\n")
    (pytester.path / "testerkit.yaml").write_text("name: demo\ndefault_profile: p\n")
    assert "steps `ask`, `look`" in _validated(pytester, "seq").notes[0].problem


MIDDLE = "steps:\n  - name: inn\n    sequence: seq\n"


@pytest.mark.parametrize(
    ("name", "entry"),
    [
        ("seq", "power: {params: {supply: 2}}"),
        ("seq", "power: {sweeps: [{supply: [2]}]}"),
        ("seq", "power: {skip: true}"),
        ("mid", "inn: {params: {supply: 2}}"),
        ("mid", "inn/power: {params: {supply: 2}}"),
        ("outer", "m/inn: {params: {supply: 2}}"),
        ("outer", "m/inn/power: {params: {supply: 2}}"),
        ("outer", "m/inn/power: {skip: true}"),
    ],
)
def test_no_note_when_the_default_profile_covers_the_step(
    pytester: pytest.Pytester, name: str, entry: str
) -> None:
    _project(pytester, seq=UNSET, mid=MIDDLE, outer="steps:\n  - name: m\n    sequence: mid\n")
    assert _validated(pytester, name).notes, "without the profile there is a note"
    (pytester.path / "profiles").mkdir()
    (pytester.path / "profiles" / "p.yaml").write_text(f"sequence: {name}\nsteps: {{{entry}}}\n")
    (pytester.path / "testerkit.yaml").write_text("name: demo\ndefault_profile: p\n")
    result = _validated(pytester, name)
    assert result.status == "passed", result.errors
    assert result.notes == []
    assert not [line for line in result.previews if line.startswith("note:")]


def test_the_notes_are_data_too(pytester: pytest.Pytester) -> None:
    _project(pytester, seq=UNSET)
    result = _validated(pytester, "seq")
    (note,) = result.notes
    assert (note.file, note.field) == ("sequences/seq.yaml", "params.supply")
    assert note.line(with_field=True) in result.previews
