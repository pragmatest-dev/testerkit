"""A fixed value against a sweep of the same name, and a profile over a plain test's code."""

from __future__ import annotations

import textwrap

import pytest

from testerkit.execution.profile_steps import (
    discovered_replaced,
    override_step,
    profile_replaced,
)
from testerkit.execution.sequence import CodeLayers, effective_step
from testerkit.models.project import ProfileConfig, ProfileStep
from testerkit.models.sequence import SequenceConfig, TestStepConfig
from testerkit.models.test_config import SweepEntry, sweep_rows
from tests.test_execution.inner_run import run_pytest
from tests.test_execution.test_sequence_run import write_project

pytest_plugins = ["pytester"]

PAIRED = {"vin": [5, 9, 12], "load": [1, 2, 5]}


def _rows(step: dict, code: CodeLayers | None = None, profile: dict | None = None) -> list:
    made = TestStepConfig(name="s", test="t.py::test_s", **step)
    if profile is not None:
        made = override_step(made, ProfileStep(**profile), "p", "s")
        assert isinstance(made, TestStepConfig)
    effective = effective_step(SequenceConfig(id="q"), made, code)
    return [{**row, **effective.params} for row in sweep_rows(effective.entry.sweeps)]


def _sweep(**columns: list) -> list[SweepEntry]:
    return [SweepEntry(root=columns)]


FIXED_TWO = [{"vin": 5, "load": 2}, {"vin": 9, "load": 2}, {"vin": 12, "load": 2}]


@pytest.mark.parametrize(
    ("step", "code", "profile"),
    [
        ({"params": {"load": 2}}, CodeLayers(sweeps=_sweep(**PAIRED)), None),
        ({"params": {"load": 2}}, CodeLayers(parametrize=_sweep(**PAIRED)), None),
        ({"sweeps": [PAIRED]}, None, {"params": {"load": 2}}),
        ({}, CodeLayers(sweeps=_sweep(**PAIRED)), {"params": {"load": 2}}),
    ],
    ids=["step-over-code", "step-over-parametrize", "profile-over-step", "profile-over-code"],
)
def test_a_stronger_value_replaces_only_its_name(step, code, profile) -> None:
    assert _rows(step, code, profile) == FIXED_TWO


def test_a_stronger_sweep_replaces_a_weaker_value() -> None:
    swept = {"sweeps": [{"vin": [1, 2]}]}
    assert _rows(swept, CodeLayers(params={"vin": 9})) == [{"vin": 1}, {"vin": 2}]
    assert _rows({"params": {"vin": 9}}, profile=swept) == [{"vin": 1}, {"vin": 2}]


def test_a_stronger_sweep_takes_only_its_name_from_a_paired_parametrize() -> None:
    code = CodeLayers(parametrize=_sweep(vin=[1, 2], load=[3, 4]))
    rows = [{"load": 3, "vin": 7}, {"load": 4, "vin": 7}]
    assert _rows({"sweeps": [{"vin": [7]}]}, code) == rows
    assert _rows({}, code, {"sweeps": [{"vin": [7]}]}) == rows


def test_at_one_level_the_sweep_wins() -> None:
    both = {"sweeps": [{"vin": [1, 2]}], "params": {"vin": 9}}
    swept = [{"vin": 1}, {"vin": 2}]
    assert _rows(both) == swept
    assert _rows({}, profile=both) == swept
    assert _rows({}, CodeLayers(params={"vin": 9}, parametrize=_sweep(vin=[1, 2]))) == swept


def test_a_value_the_codes_own_sweep_beat_returns_when_that_sweep_is_replaced() -> None:
    code = CodeLayers(params={"vin": 9}, sweeps=_sweep(vin=[1, 2]))
    assert _rows({"sweeps": []}, code) == [{"vin": 9}]
    assert _rows({}, code, {"sweeps": []}) == [{"vin": 9}]


def test_a_sequence_run_keeps_the_other_names_sweeping(pytester: pytest.Pytester) -> None:
    write_project(
        pytester,
        """
steps:
  - name: lux
    prompt: {message: Read, prompt_type: number}
    auto_answer: 7
  - name: walks_answer
    test: tests/test_rail.py::test_walks_answer
    params: {load: {output: lux}}
  - name: walks_profile
    test: tests/test_rail.py::test_walks
    sweeps: [{vin: [5, 9], load: [1, 5]}]
  - name: returns
    test: tests/test_rail.py::test_returns
    sweeps: []
  - name: walks
    test: tests/test_rail.py::test_walks
    params: {load: 2}
  - name: cases
    test: tests/test_rail.py::test_cases
    params: {load: 2}
""",
        test_src=textwrap.dedent(
            """
            import pytest

            @pytest.mark.testerkit_sweeps([{"vin": [5, 9], "load": [1, 5]}])
            def test_walks(vectors):
                assert [(v["vin"], v["load"]) for v in vectors] == [(5, 2), (9, 2)]

            @pytest.mark.parametrize("vin,load", [(5, 1), (9, 5)])
            def test_cases(vin, load):
                assert load == 2

            @pytest.mark.testerkit_sweeps([{"vin": [5, 9], "load": [1, 5]}])
            def test_walks_answer(vectors):
                assert [(v["vin"], v["load"]) for v in vectors] == [(5, 7), (9, 7)]

            @pytest.mark.testerkit_params(vin=9)
            @pytest.mark.testerkit_sweeps([{"vin": [1, 2]}])
            def test_returns(vin):
                assert vin == 9
            """
        ),
    )
    (pytester.path / "testerkit.yaml").write_text("name: demo\n")
    (pytester.path / "profiles").mkdir()
    (pytester.path / "profiles" / "p.yaml").write_text(
        "sequence: buck\nsteps:\n  walks_profile: {params: {load: 2}}\n"
    )
    result = run_pytest(pytester, "--test-profile=p", "--use-auto-answers")
    result.assert_outcomes(passed=7)


PLAIN = """
    import pytest

    class Dmm:
        def read(self):
            return 0

        def other(self):
            return 0

    @pytest.fixture
    def dmm():
        return Dmm()

    CODE_MOCK = pytest.mark.testerkit_mocks([{"target": "dmm.read", "return_value": 1}])

    @pytest.mark.testerkit_sweeps([{"vin": [1, 2, 3]}])
    def test_replaced(vin, load):
        assert vin == 7 and load in (1, 2)

    @pytest.mark.parametrize("vin", [1, 2])
    @pytest.mark.parametrize("load", [3, 4])
    def test_parametrized(vin, load):
        assert vin == 7

    @pytest.mark.parametrize("vin,load", [(1, 3), pytest.param(2, 4, id="high")])
    def test_paired(vin, load):
        assert vin == 7 and load in (3, 4)

    @pytest.mark.testerkit_sweeps([{"vin": [1, 2, 3]}])
    def test_cleared(vin=0):
        assert vin == 0

    @pytest.mark.testerkit_params(vin=9)
    @pytest.mark.parametrize("vin", [1, 2])
    def test_sweep_beats_params(vin):
        assert vin in (1, 2)

    @pytest.mark.testerkit_params(vin=9)
    def test_profile_beats_params(vin):
        assert vin == 7

    @pytest.mark.testerkit_params(vin=9)
    @pytest.mark.testerkit_sweeps([{"vin": [1, 2]}])
    def test_code_sweep_beats_params(vin):
        assert vin in (1, 2)

    @pytest.mark.testerkit_params(vin=9)
    @pytest.mark.testerkit_sweeps([{"vin": [1, 2]}])
    def test_params_under_a_cleared_sweep(vin):
        pass

    ATTEMPTS = []

    @pytest.mark.testerkit_retry(max_retries=2)
    def test_retry_cleared():
        ATTEMPTS.append(1)
        assert len(ATTEMPTS) > 1

    @pytest.mark.testerkit_characteristics(["ghost"])
    def test_characteristics_cleared():
        from testerkit.execution._state import get_active_test_characteristics

        assert not get_active_test_characteristics()

    @pytest.mark.testerkit_connections(["ghost"])
    def test_connections_cleared():
        pass

    @pytest.mark.testerkit_sweeps([{"vin": [1, 2, 3]}])
    class TestClass:
        @CODE_MOCK
        def test_mocks_replaced(self, dmm, vin):
            assert (dmm.read(), dmm.other()) == (0, 5)

        @CODE_MOCK
        def test_mocks_cleared(self, dmm, vin):
            assert dmm.read() == 0

        def test_class_sweep_replaced(self, vin):
            assert vin == 7

        def test_own(self, vin):
            assert vin in (1, 2, 3)
"""

PLAIN_PROFILE = """
steps:
  test_replaced:
    sweeps: [{vin: [7]}, {load: [1, 2]}]
  test_parametrized:
    sweeps: [{vin: [7]}]
  test_paired:
    sweeps: [{vin: [7]}]
  test_cleared:
    sweeps: []
  test_params_under_a_cleared_sweep:
    sweeps: []
  test_retry_cleared:
    retry: null
  test_characteristics_cleared:
    characteristics: []
  test_connections_cleared:
    connections: []
  test_profile_beats_params:
    sweeps: [{vin: [7]}]
  TestClass/test_class_sweep_replaced:
    sweeps: [{vin: [7]}]
  TestClass/test_mocks_replaced:
    mocks: [{target: dmm.other, return_value: 5}]
  TestClass/test_mocks_cleared:
    mocks: []
"""


def test_a_plain_runs_profile_replaces_the_codes_sweeps_and_mocks(
    pytester: pytest.Pytester,
) -> None:
    pytester.makeini("[pytest]\naddopts = -p no:testerkit -p testerkit.pytest_plugin\n")
    pytester.makepyfile(test_plain=textwrap.dedent(PLAIN))
    (pytester.path / "testerkit.yaml").write_text("name: demo\n")
    (pytester.path / "profiles").mkdir()
    (pytester.path / "profiles" / "p.yaml").write_text(PLAIN_PROFILE)
    result = run_pytest(pytester, "--test-profile=p")
    # replaced 2, parametrized 2, paired 2, cleared 1, params 2 + 1 + 2, class 3 methods x 3 + 1,
    # characteristics and connections 2. Retry cleared: the first failure stands. A value the
    # code's own sweep took does not come back in a plain run: still an error, as before.
    result.assert_outcomes(passed=24, failed=1, errors=1)


def test_an_empty_list_in_a_profile_replaces_the_codes_field() -> None:
    profile = ProfileConfig.model_validate(
        {"steps": {"test_a": {"characteristics": [], "mocks": [], "limits": {}}}}
    )
    assert discovered_replaced(profile, None, "test_a", "t.py::test_a") == [
        "mocks",
        "characteristics",
    ]


def test_a_profile_value_counts_in_setup_and_cleanup_steps_too() -> None:
    step = {"test": "t.py::test_s", "sweeps": [{"load": [1, 2]}]}
    sequence = SequenceConfig.model_validate(
        {
            "id": "q",
            "setup": [{"name": "a", **step}],
            "steps": [{"name": "b", "test": "t.py::test_s"}],
            "cleanup": [{"name": "c", **step}],
        }
    )
    profile = ProfileConfig.model_validate(
        {"steps": {name: {"params": {"load": 2}} for name in ("a", "c")}}
    )
    assert profile_replaced(sequence, profile) == {"a": {"load"}, "c": {"load"}}
