"""A fixed value against a sweep of the same name, and a profile over a plain test's code."""

from __future__ import annotations

import textwrap

import pytest

from testerkit.execution.profile_steps import discovered_replaced, override_step
from testerkit.execution.sequence import CodeLayers, effective_step
from testerkit.models.project import ProfileConfig, ProfileStep
from testerkit.models.sequence import SequenceConfig, SequenceStep
from testerkit.models.test_config import SweepEntry, sweep_rows
from tests.test_execution.inner_run import run_pytest
from tests.test_execution.test_sequence_run import write_project

pytest_plugins = ["pytester"]

PAIRED = {"vin": [5, 9, 12], "load": [1, 2, 5]}


def _rows(step: dict, code: CodeLayers | None = None, profile: dict | None = None) -> list:
    made = SequenceStep(name="s", test="t.py::test_s", **step)
    if profile is not None:
        made = override_step(made, ProfileStep(**profile), "p", "s")
        assert isinstance(made, SequenceStep)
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


def test_a_sequence_run_keeps_the_other_names_sweeping(pytester: pytest.Pytester) -> None:
    write_project(
        pytester,
        """
steps:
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
            """
        ),
    )
    run_pytest(pytester, "--sequence", "buck").assert_outcomes(passed=3)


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
    # replaced 2, parametrized 2, paired 2, cleared 1, params 2 + 1, class 3 methods x 3 + 1
    result.assert_outcomes(passed=20)


def test_an_empty_list_in_a_profile_replaces_the_codes_field() -> None:
    profile = ProfileConfig.model_validate(
        {"steps": {"test_a": {"characteristics": [], "mocks": [], "limits": {}}}}
    )
    assert discovered_replaced(profile, None, "test_a", "t.py::test_a") == [
        "mocks",
        "characteristics",
    ]
