"""One layer lays a profile over its sequence: a run and ``check_sequence`` say the same.

Real runs write to the project data dir; runs are found by a unique ``--uut-serial-number``.
"""

from __future__ import annotations

import textwrap
from collections import Counter
from pathlib import Path

import pytest

from testerkit.cli.validate import validate_project
from testerkit.config_errors import ConfigError
from testerkit.execution.profile_steps import Layer
from testerkit.execution.sequence import StepVectors, check_sequence
from testerkit.execution.test_source import source_loader
from testerkit.models.names_and_units import project_root_for
from testerkit.store import load_profile, load_sequence
from tests.test_execution.inner_run import run_pytest
from tests.test_execution.test_sequence_run import run_sequence, write_project

pytest_plugins = ["pytester"]

STATION = """\
name: Bench
instruments:
  dmm_a: {type: dmm, driver: builtins.object, resource_name: "FAKE::A"}
  dmm_b: {type: dmm, driver: builtins.object, resource_name: "FAKE::B"}
"""

TESTS = textwrap.dedent(
    """
    def test_vin(vin=12, load=1):
        pass

    def test_need(measure, load=1, vin=12):
        assert vin == 12
        measure("v", vin)

    def test_roles(instruments, dmm_a, dmm_b, want_a="dmm_a", want_b="dmm_b"):
        assert dmm_a is instruments[want_a]
        assert dmm_b is instruments[want_b]
    """
)

_T = "tests/test_rail.py::"


def _project(pytester: pytest.Pytester, profile: str, **sequences: str) -> Path:
    """The project with ``sequences`` and the profile ``p``; ``buck`` is the one that is run."""
    write_project(pytester, textwrap.dedent(sequences.pop("buck")), test_src=TESTS)
    for name, text in sequences.items():
        (pytester.path / "sequences" / f"{name}.yaml").write_text(textwrap.dedent(text))
    (pytester.path / "testerkit.yaml").write_text("name: demo\n")
    (pytester.path / "stations").mkdir(exist_ok=True)
    (pytester.path / "stations" / "bench.yaml").write_text(STATION)
    (pytester.path / "profiles").mkdir(exist_ok=True)
    path = pytester.path / "profiles" / "p.yaml"
    path.write_text(f"sequence: buck\n{textwrap.dedent(profile)}")
    return path


ARGS = ("--test-profile=p", "--station-definition=bench", "--mock-instruments")


def _collect(pytester: pytest.Pytester) -> str:
    result = run_pytest(pytester, *ARGS, "--collect-only")
    return result.stdout.str() + result.stderr.str()


def _check(pytester: pytest.Pytester, counted: list[StepVectors] | None = None) -> None:
    path = pytester.path / "profiles" / "p.yaml"
    file = pytester.path / "sequences" / "buck.yaml"
    with project_root_for(path):
        check_sequence(
            load_sequence(file),
            file,
            source_loader(pytester.path),
            {"dmm_a", "dmm_b"},
            "bench",
            counted=counted,
            layer=Layer(load_profile(path), "p"),
        )


def _fault(pytester: pytest.Pytester) -> ConfigError:
    """The fault ``check_sequence`` gives, which the run gives word for word."""
    with pytest.raises(ConfigError) as raised:
        _check(pytester)
    assert str(raised.value) in _collect(pytester)
    return raised.value


CALLS_WARMUP = """
steps:
  - {name: warmup, sequence: warm}
"""
WARM = f"""
steps:
  - {{name: soak, test: "{_T}test_vin"}}
"""


def test_a_fault_inside_a_call_names_the_profile_and_its_key(pytester: pytest.Pytester) -> None:
    profile = _project(
        pytester, "steps:\n  warmup/soak: {sweeps: [{zz: [1, 2]}]}\n", buck=CALLS_WARMUP, warm=WARM
    )
    error = _fault(pytester)
    assert error.file == profile
    assert error.field == "steps.warmup/soak.sweeps.zz"


def test_a_fault_of_the_sequence_stays_with_the_sequence(pytester: pytest.Pytester) -> None:
    warm = f'steps:\n  - {{name: soak, test: "{_T}test_vin", sweeps: [{{zz: [1]}}]}}\n'
    _project(pytester, "steps:\n  warmup/soak: {params: {load: 2}}\n", buck=CALLS_WARMUP, warm=warm)
    error = _fault(pytester)
    assert error.file == pytester.path / "sequences" / "buck.yaml"
    assert error.field == "steps.soak.sweeps.zz"


SWAP = f"""
steps:
  - name: swap
    test: {_T}test_roles
    roles: {{dmm_a: dmm_b, dmm_b: dmm_a}}
"""


@pytest.mark.parametrize(
    "entry",
    [
        "{roles: {dmm_a: dmm_b}, params: {want_a: dmm_b, want_b: dmm_a}}",
        "{roles: {dmm_a: null}, params: {want_a: dmm_a, want_b: dmm_a}}",
        "{roles: {}, params: {want_a: dmm_b, want_b: dmm_a}}",
    ],
    ids=["one of two", "null takes one out", "empty changes nothing"],
)
def test_a_profile_merges_the_roles_of_a_step_by_name(
    pytester: pytest.Pytester, entry: str
) -> None:
    _project(pytester, f"steps:\n  swap: {entry}\n", buck=SWAP)
    result, _, _ = run_sequence(pytester, *ARGS, want=1)
    result.assert_outcomes(passed=1)


CALL_SWAP = """
roles: [dmm_a, dmm_b]
steps:
  - {name: both, sequence: inner, roles: {dmm_a: dmm_b, dmm_b: dmm_a}}
"""
INNER = f"""
roles: [dmm_a, dmm_b]
steps:
  - {{name: swap, test: "{_T}test_roles", params: {{want_a: dmm_b, want_b: dmm_a}}}}
"""


@pytest.mark.parametrize(
    ("entry", "want"),
    [("{dmm_a: dmm_b}", ("dmm_b", "dmm_a")), ("{dmm_a: null}", ("dmm_a", "dmm_a"))],
    ids=["one of two", "null takes one out"],
)
def test_a_profile_merges_the_roles_a_call_translates(
    pytester: pytest.Pytester, entry: str, want: tuple[str, str]
) -> None:
    profile = (
        f"steps:\n  both: {{roles: {entry}}}\n"
        f"  both/swap: {{params: {{want_a: {want[0]}, want_b: {want[1]}}}}}\n"
    )
    _project(pytester, profile, buck=CALL_SWAP, inner=INNER)
    result, _, _ = run_sequence(pytester, *ARGS, want=2)
    result.assert_outcomes(passed=1)


NEEDS = f"""
steps:
  - {{name: rail, test: "{_T}test_need", params: {{vin: 9}}}}
"""


def test_null_over_a_param_only_the_step_sets_falls_back_to_the_test(
    pytester: pytest.Pytester,
) -> None:
    _project(pytester, "steps:\n  rail: {params: {vin: null}}\n", buck=NEEDS)
    result, _, _ = run_sequence(pytester, *ARGS, want=1)
    result.assert_outcomes(passed=1)


ASKS = """
steps:
  - name: ask
    prompt: {message: go}
    params: {tag: 1}
  - name: rail
    test: tests/test_rail.py::test_vin
    prompts: {fit: {message: fit it}}
  - {name: warmup, sequence: warm, params: {temp: 30}}
"""
ASKS_WARM = f"""
params: {{temp: 25}}
steps:
  - {{name: soak, test: "{_T}test_vin"}}
"""


@pytest.mark.parametrize(
    "steps",
    [
        "ask: {params: {tag: null}}",
        "rail: {prompts: {fit: null}}",
        "warmup: {params: {temp: null}}",
    ],
    ids=["prompt step param", "prompt", "call param"],
)
def test_null_over_what_only_the_step_sets_takes_it_away(
    pytester: pytest.Pytester, steps: str
) -> None:
    _project(pytester, f"steps:\n  {steps}\n", buck=ASKS, warm=ASKS_WARM)
    _check(pytester)
    result = run_pytest(pytester, *ARGS, "--collect-only")
    assert result.ret == 0, result.stdout.str() + result.stderr.str()


@pytest.mark.parametrize(
    ("steps", "field"),
    [
        ("rail: {params: {load: null}}", "steps.rail.params.load"),
        ("rail: {prompts: {zz: null}}", "steps.rail.prompts.zz"),
        ("rail: {roles: {dmm_a: null}}", "steps.rail.roles.dmm_a"),
        ("ask: {params: {zz: null}}", "steps.ask.params.zz"),
        ("warmup: {params: {zz: null}}", "steps.warmup.params.zz"),
        ("warmup/soak: {params: {load: null}}", "steps.warmup/soak.params.load"),
    ],
)
def test_null_for_what_nothing_sets_names_the_profile(
    pytester: pytest.Pytester, steps: str, field: str
) -> None:
    profile = _project(pytester, f"steps:\n  {steps}\n", buck=ASKS, warm=ASKS_WARM)
    error = _fault(pytester)
    assert (error.file, error.field) == (profile, field)


TWICE = """
steps:
  - {name: first, sequence: mid}
  - {name: second, sequence: mid}
"""
MID = """
steps:
  - {name: deep, sequence: warm}
"""


def test_a_step_two_calls_deep_is_changed_for_one_call_only(pytester: pytest.Pytester) -> None:
    profile = "steps:\n  first/deep/soak: {sweeps: [{load: [1, 2, 3]}]}\n"
    _project(pytester, profile, buck=TWICE, mid=MID, warm=WARM)
    counted: list[StepVectors] = []
    _check(pytester, counted)
    totals = {c.step: c.total for c in counted if c.step.endswith("soak")}
    assert totals == {"first/deep/soak": 3, "second/deep/soak": 1}
    out = _collect(pytester)
    assert "4 tests collected" in out, out


GAP = f"""
steps:
  - name: gap
    test: {_T}test_need
    params: {{vin: 25}}
    limits:
      t: {{bands: [{{when: {{vin: 25}}, high: 3}}]}}
  - {{name: warmup, sequence: warm}}
"""


@pytest.mark.parametrize(
    ("entry", "field"),
    [
        ("gap: {sweeps: [{vin: [25, 55]}]}", "steps.gap.sweeps"),
        ("gap: {params: {vin: 55}}", "steps.gap.params"),
        ("warmup/soak: {sweeps: [{vin: [25, 55]}]}", "steps.warmup/soak.sweeps"),
    ],
    ids=["sweep", "param", "inside a call"],
)
def test_a_band_gap_the_profile_makes_is_the_profiles(
    pytester: pytest.Pytester, entry: str, field: str
) -> None:
    warm = (
        f'steps:\n  - {{name: soak, test: "{_T}test_need", params: {{vin: 25}}, '
        "limits: {t: {bands: [{when: {vin: 25}, high: 3}]}}}\n"
    )
    profile = _project(pytester, f"steps:\n  {entry}\n", buck=GAP, warm=warm)
    error = _fault(pytester)
    assert (error.file, error.field) == (profile, field)


# -- the table: ``check_sequence`` with a layer and pytest's collection -----------------------

TABLE_TESTS = TESTS + textwrap.dedent(
    """
    def test_temp(temp=25, verify=None):
        pass

    def test_walk(vectors):
        pass
    """
)

TABLE_BUCK = f"""
params: {{temp: 25}}
roles: [dmm_a, dmm_b]
steps:
  - name: rail
    test: {_T}test_vin
    params: {{vin: 9}}
    sweeps: [{{load: [1, 2]}}]
    limits: {{v: {{high: 3}}}}
  - name: swap
    test: {_T}test_roles
    roles: {{dmm_a: dmm_b, dmm_b: dmm_a}}
  - name: gap
    test: {_T}test_temp
    params: {{temp: 25}}
    limits:
      t: {{bands: [{{when: {{temp: 25}}, high: 3}}]}}
  - {{name: ask, prompt: {{message: go}}, params: {{tag: 1}}}}
  - {{name: walk, test: "{_T}test_walk", sweeps: [{{n: [1]}}]}}
  - {{name: first, sequence: mid}}
  - {{name: second, sequence: mid, requires: [rail]}}
"""
TABLE_MID = """
steps:
  - {name: deep, sequence: warm}
"""
TABLE_WARM = f"""
params: {{temp: 25}}
steps:
  - {{name: soak, test: "{_T}test_vin", sweeps: [{{load: [1, 2, 3]}}]}}
  - {{name: need, test: "{_T}test_need", params: {{vin: 12}}}}
  - {{name: walk, test: "{_T}test_walk", sweeps: [{{n: [1]}}]}}
"""

# Each is the body of a profile of ``buck``: what a run applies, and what it refuses.
PROFILES = [
    "steps: {rail: {params: {vin: 5}}}",
    "steps: {rail: {params: {load: 7}}}",
    "steps: {rail: {params: {vin: null}}}",
    "steps: {rail: {sweeps: [{load: [1, 2, 3, 4]}, {vin: [5, 9]}]}}",
    "steps: {rail: {sweeps: []}}",
    "steps: {rail: {limits: {v: {high: 9}, w: {low: 0}}}}",
    "steps: {rail: {limits: {v: null}}}",
    "steps: {rail: {retry: {max_retries: 2}}}",
    "steps: {rail: {on_fail: stop, on_error: continue, timeout_seconds: 5}}",
    "steps: {rail: {skip: true}}",
    "steps: {swap: {requires: [rail], description: other}}",
    "steps: {rail: {prompts: {fit: {message: fit it}}, auto_answers: {fit: true}}}",
    "steps: {rail: {mocks: [], marks: [], characteristics: [], connections: []}}",
    "steps: {swap: {roles: {dmm_a: dmm_a}}}",
    "steps: {swap: {roles: {dmm_b: null}}}",
    "steps: {ask: {prompt: {message: again}, auto_answer: true, sweeps: [{n: [1, 2]}]}}",
    "steps: {ask: {params: {tag: null}}}",
    "params: {temp: 30}",
    "roles: {dmm_a: dmm_b}",
    "on_fail: stop\non_error: stop\ntimeout_seconds: 5",
    "steps: {first/deep: {params: {temp: 40}, sweeps: [{temp: [1, 2]}], skip: false}}",
    "steps: {first/deep: {requires: [], description: x, on_fail: stop, roles: {}}}",
    "steps: {first/deep/soak: {params: {load: 2}}}",
    "steps: {second/deep/soak: {sweeps: [{vin: [1, 2]}, {load: [3, 4]}]}}",
    "steps: {first/deep/need: {params: {vin: null}}}",
    "steps: {first/deep/soak: {retry: null, skip: why}}",
    # A test that walks `vectors` takes the value that replaced its sweep.
    "steps: {walk: {params: {n: 2}}}",
    "steps: {first/deep/walk: {params: {n: 2}}}",
    # What a run refuses.
    "steps: {rail: {sweeps: [{zz: [1, 2]}]}}",
    "steps: {first/deep/soak: {sweeps: [{zz: [1, 2]}]}}",
    "steps: {rail: {params: {zz: 1}}}",
    "steps: {rail: {params: {vin: text}}}",
    # A fixed value over a sweep is held to the argument's type, as any param is.
    "steps: {rail: {params: {load: text}}}",
    "steps: {first/deep/soak: {params: {load: text}}}",
    # So is a swept value.
    "steps: {rail: {sweeps: [{load: [1, text]}]}}",
    "steps: {first/deep/soak: {sweeps: [{load: [text]}]}}",
    "steps: {rail: {params: {vin: {param: zz}}}}",
    "steps: {rail: {params: {zz: null}}}",
    "steps: {rail: {requires: [swap]}}",
    "steps: {rail: {requires: [zz]}}",
    "steps: {gap: {sweeps: [{temp: [25, 55]}]}}",
    "steps: {zz: {skip: true}}",
    "steps: {first: {limits: {v: null}}}",
    "steps: {first/deep: {params: {zz: 1}}}",
    "steps: {first/deep/soak: {params: {zz: 1}}}",
    "steps: {swap: {roles: {dmm_a: zz}}}",
    "params: {zz: 1}",
    "params: {temp: text}",
    "roles: {zz: dmm_a}",
    "roles: {dmm_a: zz}",
]


class _Collected:
    """The vectors of each step a collection made: one item each."""

    def __init__(self) -> None:
        self.vectors: Counter[str] = Counter()

    def pytest_collection_finish(self, session: pytest.Session) -> None:
        for item in session.items:
            self.vectors[item.nodeid.partition("::")[2].partition("[")[0]] += 1


def test_the_check_answers_as_collection_does(pytester: pytest.Pytester) -> None:
    path = _project(pytester, "", buck=TABLE_BUCK, mid=TABLE_MID, warm=TABLE_WARM)
    (pytester.path / "tests" / "test_rail.py").write_text(TABLE_TESTS)
    differ = []
    refused = []
    for body in PROFILES:
        path.write_text(f"sequence: buck\n{body}\n")
        collected = _Collected()
        result = run_pytest(pytester, *ARGS, "--collect-only", plugins=[collected])
        out = result.stdout.str() + result.stderr.str()
        counted: list[StepVectors] = []
        report = validate_project(pytester.path, load_test=source_loader(pytester.path))
        (of_profile,) = [r for r in report.files if r.file == "profiles/p.yaml"]
        if (of_profile.status == "passed") != (result.ret == 0):
            refused.append(f"{body}: validate says {of_profile.errors}; run: {out[-600:]}")
        try:
            _check(pytester, counted)
        except ConfigError as exc:
            # Every fault of the table is the profile's: it names its file, or says its name.
            whose = exc.file == path
            if result.ret == 0 or str(exc) not in out or not whose:
                differ.append(f"{body}: check says {exc}; run: {out[-600:]}")
            continue
        totals = {c.step: c.total for c in counted if c.step in collected.vectors}
        if result.ret != 0 or totals != collected.vectors:
            differ.append(f"{body}: check {totals}; run {dict(collected.vectors)} {out[-600:]}")
    assert not differ, "\n\n".join(differ)
    # ``testerkit validate`` refuses what the run refuses, each as a problem of the profile.
    assert not refused, "\n\n".join(refused)
