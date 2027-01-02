"""``testerkit validate`` and a run say the same of the same files (#115, #153).

The runs are in this process (``run_pytest``); no new process is started.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

import pytest

from testerkit.cli.validate import validate_project
from testerkit.editing import Workspace
from testerkit.mcp import tools
from tests.test_execution.inner_run import run_pytest
from tests.test_execution.test_sequence_run import INI

pytest_plugins = ["pytester"]

_PART = """\
pins:
  VOUT: {designator: J1.1, net: VOUT}
  SENSE: {designator: J1.2, net: VOUT}
characteristics:
  rail:
    function: dc_voltage
    direction: output
    unit: V
    pin: VOUT
    bands:
      - {when: {temp: 25}, nominal: 3.3, accuracy: {pct_reading: 2}}
"""
_STATION = "instruments:\n  dmm: {type: dmm, mock: true}\n"
_TESTS = """\
def test_rail(temp, verify):
    verify("rail", 3.3, unit="V")


def test_v(verify):
    verify("v", 3.3, unit="V")
"""
_FIXTURE = "connections:\n  vout: {{instrument_role: dmm, uut_pin: VOUT, net: {net}}}\n"


def _step(limits: str, *, test: str = "test_v", more: str = "") -> str:
    return f"steps:\n  - name: a\n    test: tests/test_a.py::{test}\n{more}    limits: {limits}\n"


_SWEPT = _step(
    "{rail: {characteristic: rail}}",
    test="test_rail",
    more="    sweeps:\n      - {temp: [25, 55]}\n",
)


_MINIMUM = _SWEPT.replace("characteristic: rail", "characteristic: rail, comparator: GE")
_HIGH_ONLY_AT_55 = _PART + "      - {when: {temp: 55}, high: 3.4}\n"


_PROMPT = """\
steps:
  - name: ask
    prompt: {{message: Read it, prompt_type: number, unit: V, limit: {limit}}}
    auto_answer: 3.3
    sweeps:
      - {{temp: [25, 55]}}
"""
_SKIP_MARK = "import pytest\n\n\n@pytest.mark.skip\n" + _TESTS
_SKIPIF_MARK = "import pytest\n\n\n@pytest.mark.skipif(1 > 2, reason='no')\n" + _TESTS
_UNREACHED = _step(
    "{rail: {bands: [{when: {temp: 25}, characteristic: rail},"
    " {when: {temp: 85}, characteristic: rail_hot}]}}",
    test="test_rail",
    more="    sweeps:\n      - {temp: [25]}\n",
)
_NOPE = _step("{v: {callable: agree_limits.nope}}")


def _project(root: Path, files: Mapping[str, str]) -> None:
    texts = {
        "testerkit.yaml": "name: agree\n",
        "parts/psu.yaml": _PART,
        "stations/bench.yaml": _STATION,
        "tests/test_a.py": _TESTS,
        "agree_limits.py": "def there(ctx):\n    return None\n",
        **files,
    }
    for name, text in texts.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def _validated(root: Path) -> tuple[int, str]:
    report = validate_project(root)
    lines = [line for f in report.files for line in [*f.errors, *f.previews]]
    return report.failed, "\n".join(lines)


@pytest.mark.parametrize(
    ("files", "failed", "said"),
    [
        pytest.param(
            {"sequences/s.yaml": _SWEPT},
            1,
            "characteristic 'rail' of part 'psu' has no spec band at temp=55",
            id="part-band-gap",
        ),
        pytest.param(
            {"sequences/s.yaml": "params: {speed: 3}\n" + _step("{v: {low: 0}}")},
            0,
            "param `speed` is declared but no step uses it",
            id="unused-param",
        ),
        pytest.param(
            {"sequences/s.yaml": _step("{v: {callable: agree_limits.nope}}")},
            1,
            "limit callable 'agree_limits.nope': module 'agree_limits' has no function 'nope'",
            id="missing-callable",
        ),
        pytest.param(
            {
                "sequences/s.yaml": _step("{v: {low: 0}}"),
                "fixtures/f.yaml": _FIXTURE.format(net="X"),
            },
            1,
            "`net: X` is not the net of `uut_pin: VOUT`, which part 'psu' puts on net 'VOUT'",
            id="wrong-net",
        ),
        pytest.param(
            {
                "sequences/s.yaml": _step("{v: {low: 0}}"),
                "parts/psu.yaml": _PART.replace("    pin: VOUT", "    pin: VOTU"),
            },
            1,
            "pin 'VOTU' is not under the part's `pins:`",
            id="unknown-pin",
        ),
        pytest.param(
            {"sequences/s.yaml": _PROMPT.format(limit="{characteristic: rail}")},
            1,
            "characteristic 'rail' of part 'psu' has no spec band at temp=55",
            id="prompt-part-band-gap",
        ),
        pytest.param(
            {"sequences/s.yaml": _PROMPT.format(limit="{callable: agree_limits.nope}")},
            1,
            "limit callable 'agree_limits.nope': module 'agree_limits' has no function 'nope'",
            id="prompt-missing-callable",
        ),
    ],
)
def test_validate_and_a_run_say_the_same(
    pytester: pytest.Pytester, files: dict[str, str], failed: int, said: str
) -> None:
    pytester.makeini(INI + "pythonpath = .\n")
    _project(pytester.path, files)

    count, validated = _validated(pytester.path)
    fixture = ["--fixture-definition=f"] if "fixtures/f.yaml" in files else []
    result = run_pytest(
        pytester, "--sequence=s", "--station-definition=bench", "--use-auto-answers", *fixture
    )

    assert count == failed, validated
    assert said in validated
    assert said in "\n".join(result.outlines + result.errlines)


@pytest.mark.parametrize("limit", ["{characteristic: rail}", "{callable: agree_limits.nope}"])
def test_a_prompts_limit_is_named_as_it_is_written(tmp_path: Path, limit: str) -> None:
    _project(tmp_path, {"sequences/s.yaml": _PROMPT.format(limit=limit)})

    _, validated = _validated(tmp_path)

    assert "steps.ask.prompt.limit: " in validated
    assert "limits.ask" not in validated


_TWO_PARTS = {"parts/other.yaml": _PART.replace("when: {temp: 25}, ", "")}


@pytest.mark.parametrize(
    "files",
    [
        pytest.param(
            {
                "sequences/s.yaml": _MINIMUM.replace("[25, 55]", "[25]"),
                "parts/psu.yaml": _HIGH_ONLY_AT_55,
            },
            id="unused-part-band-without-minimum",
        ),
        pytest.param(
            {"sequences/s.yaml": _MINIMUM, "parts/psu.yaml": _HIGH_ONLY_AT_55, **_TWO_PARTS},
            id="another-part-has-a-minimum",
        ),
        pytest.param(
            {"sequences/s.yaml": _SWEPT, **_TWO_PARTS}, id="another-part-holds-the-vector"
        ),
        pytest.param(
            {"sequences/s.yaml": _SWEPT.replace("    sweeps:", "    skip: later\n    sweeps:")},
            id="skipped-step",
        ),
        pytest.param(
            {
                "sequences/s.yaml": _step(
                    "{v: {characteristic: rail, low: 0}, w: {callable: not_here.f}}"
                )
            },
            id="stated-values-and-a-module-not-found",
        ),
        pytest.param(
            {"fixtures/f.yaml": _FIXTURE.format(net="VOUT")},
            id="right-net",
        ),
        pytest.param(
            {
                "fixtures/f.yaml": _FIXTURE.format(net="B"),
                "parts/other.yaml": _PART.replace("net: VOUT}", "net: B}"),
            },
            id="net-of-another-part",
        ),
        pytest.param(
            {"parts/psu.yaml": "characteristics:\n" + _PART.split("characteristics:\n")[1]},
            id="part-with-no-pins",
        ),
        pytest.param({"sequences/s.yaml": _SWEPT, "tests/test_a.py": _SKIP_MARK}, id="skip-mark"),
        pytest.param(
            {"sequences/s.yaml": _SWEPT, "tests/test_a.py": _SKIPIF_MARK}, id="skipif-mark"
        ),
        pytest.param({"sequences/s.yaml": _UNREACHED}, id="band-no-vector-reaches"),
        pytest.param(
            {"sequences/s.yaml": _NOPE.replace("    limits:", "    skip: later\n    limits:")},
            id="callable-of-a-skipped-step",
        ),
        pytest.param(
            {"sequences/s.yaml": _NOPE, "tests/agree_limits.py": "def nope(ctx):\n    return 1\n"},
            id="two-modules-of-the-name",
        ),
        pytest.param(
            {
                "sequences/s.yaml": _NOPE,
                "agree_limits.py": "import pytest\n\npytest.importorskip('not_here')\n",
            },
            id="module-that-skips",
        ),
        pytest.param(
            {"sequences/s.yaml": _NOPE, "agree_limits.py": "import sys\n\nsys.exit(3)\n"},
            id="module-that-exits",
        ),
        pytest.param(
            {
                "parts/base.yaml": _PART.replace(
                    "  SENSE: {designator: J1.2, net: VOUT}\n", ""
                ).replace("    pin: VOUT", "    pin: SENSE"),
                "parts/psu.yaml": "base: base\npins:\n  SENSE: {designator: J1.2, net: VOUT}\n",
            },
            id="pin-the-part-built-on-it-adds",
        ),
    ],
)
def test_what_is_not_certain_is_not_reported(tmp_path: Path, files: dict[str, str]) -> None:
    _project(tmp_path, files)

    failed, said = _validated(tmp_path)

    assert failed == 0, said


def test_a_save_names_a_test_that_does_not_exist(tmp_path: Path) -> None:
    _project(tmp_path, {})
    steps = [
        {"name": n, "test": f"tests/test_a.py::{t}"} for n, t in (("a", "nope"), ("b", "test_v"))
    ]

    saved = tools.testerkit_tool(
        action="save", type="sequence", id="s", content={"steps": steps}, project=str(tmp_path)
    )

    assert saved["success"] is True
    (warning,) = saved["warnings"]
    assert "step 'a' runs 'tests/test_a.py::nope', which does not resolve" in warning


def test_a_skipped_call_is_not_judged(tmp_path: Path) -> None:
    call = "steps:\n  - name: c\n    sequence: inner\n    skip: later\n"
    _project(tmp_path, {"sequences/s.yaml": call, "sequences/inner.yaml": _SWEPT})

    report = validate_project(tmp_path, [tmp_path / "sequences/s.yaml"])

    assert report.failed == 0, report.files[0].errors


def test_a_part_that_does_not_load_refuses_no_fixture(tmp_path: Path) -> None:
    _project(
        tmp_path,
        {
            "fixtures/f.yaml": _FIXTURE.format(net="B"),
            "parts/other.yaml": _PART.replace("net: VOUT}", "net: B}") + "nonsense: 1\n",
        },
    )

    failed = [f.file for f in validate_project(tmp_path).files if f.errors]

    assert failed == ["parts/other.yaml"]


def test_a_wrong_param_of_the_default_profile_fails_the_profile_alone(tmp_path: Path) -> None:
    _project(
        tmp_path,
        {
            "testerkit.yaml": "name: agree\ndefault_profile: p\n",
            "profiles/p.yaml": "sequence: s\nparams: {q: 3}\n",
            "sequences/s.yaml": _step("{v: {low: 0}}"),
        },
    )

    failed = [f.file for f in validate_project(tmp_path).files if f.errors]

    assert failed == ["profiles/p.yaml"]


def test_comparator_needs_an_edge_before_the_first_step(pytester: pytest.Pytester) -> None:
    pytester.makeini(INI + "pythonpath = .\n")
    _project(pytester.path, {"sequences/s.yaml": _MINIMUM, "parts/psu.yaml": _HIGH_ONLY_AT_55})
    problem = "comparator GE reads `low`, which the band of characteristic 'rail' does not state"

    count, validated = _validated(pytester.path)
    assert count == 1, validated
    assert problem in validated
    assert any(problem in p.problem for p in Workspace(pytester.path).problems())

    result = run_pytest(pytester, "--sequence=s", "--station-definition=bench")
    assert result.ret == pytest.ExitCode.INTERRUPTED, result.stdout.str()
    result.assert_outcomes(errors=1)
    assert problem in result.stdout.str()


def test_an_unknown_characteristic_stops_the_run(pytester: pytest.Pytester) -> None:
    pytester.makeini(INI + "pythonpath = .\n")
    second = "  - name: b\n    test: tests/test_a.py::test_v\n    limits: {v: {low: 0}}\n"
    wrong = _step("{v: {characteristic: rail_33, tolerance_pct: 1}}")
    _project(pytester.path, {"sequences/s.yaml": wrong + second})

    count, validated = _validated(pytester.path)
    result = run_pytest(pytester, "--sequence=s", "--station-definition=bench")

    assert count == 1, validated
    assert "characteristic 'rail_33' is not on part 'psu'" in validated
    assert result.ret == pytest.ExitCode.USAGE_ERROR, result.stdout.str()
    result.stderr.fnmatch_lines(["*'rail_33' is not on part 'psu'*"])
