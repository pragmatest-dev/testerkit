"""``GET /api/profiles/{id}``, the MCP ``profile`` kind, the CLI and one service agree."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from click.testing import CliRunner
from fastapi import FastAPI
from fastapi.testclient import TestClient

from testerkit.api.app import create_api_router
from testerkit.api.config_lists import profile_detail
from testerkit.cli import main
from testerkit.mcp import tools as mcp_tools

_SEQUENCE = """\
limits:
  v_rail: {low: 3.2, high: 3.4, unit: V}
marks:
  - smoke: null
steps:
  - name: rail
    description: Rail voltage
    test: tests/test_rail.py::test_rail
  - name: other
    test: tests/test_rail.py::test_rail
    marks:
      - slow: null
"""


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / "sequences").mkdir()
    (tmp_path / "sequences" / "buck.yaml").write_text(_SEQUENCE)
    (tmp_path / "profiles").mkdir()
    (tmp_path / "profiles" / "prod.yaml").write_text(
        "test_phase: production\nsequence: buck\nsteps:\n  rail:\n    limits:\n"
        "      v_rail: null\n    marks:\n      - fast: null\n"
    )
    (tmp_path / "profiles" / "ghost.yaml").write_text(
        "sequence: buck\nsteps:\n  ghost: {skip: true}\n"
    )
    (tmp_path / "profiles" / "lost.yaml").write_text("sequence: nope\n")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_x.py").write_text("def test_x():\n    pass\n")
    (tmp_path / "profiles" / "plain.yaml").write_text("steps:\n  test_x: {skip: true}\n")
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.fixture
def client(project: Path) -> TestClient:
    app = FastAPI()
    app.include_router(create_api_router())
    return TestClient(app)


def test_http_mcp_cli_and_service_agree(client: TestClient, project: Path) -> None:
    http = client.get("/api/profiles/prod").json()
    mcp = mcp_tools.testerkit_tool(action="get", type="profile", id="prod", project=str(project))
    cli = json.loads(CliRunner().invoke(main, ["profile", "show", "prod", "--json"]).output)
    detail = profile_detail("prod")
    assert detail is not None
    service = detail.model_dump(mode="json")
    assert http == mcp == cli == service


def test_bound_profile_resolves_steps_and_unmatched_keys(client: TestClient) -> None:
    body = client.get("/api/profiles/prod").json()
    assert body["steps"][0]["limits"] == [
        {"name": "v_rail", "origin": "removed by profile", "value": None}
    ]
    assert {k["key"]: k["matched"] for k in body["keys"]} == {"rail": ["rail"]}


def test_each_step_carries_its_applied_description(client: TestClient, project: Path) -> None:
    (project / "profiles" / "desc.yaml").write_text(
        "sequence: buck\nsteps:\n  other:\n    description: Idle current (prod)\n"
    )

    steps = {s["path"]: s for s in client.get("/api/profiles/desc").json()["steps"]}

    assert steps["rail"]["description"] == "Rail voltage"
    assert steps["other"]["description"] == "Idle current (prod)"
    detail = profile_detail("desc")
    assert detail is not None
    by_path = {s.path: s for s in detail.steps}
    assert by_path["rail"].description == "Rail voltage"
    assert by_path["other"].description == "Idle current (prod)"


def test_a_sequence_skipped_step_shows_skipped_with_its_origin(project: Path) -> None:
    (project / "sequences" / "buck2.yaml").write_text(
        _SEQUENCE.replace("  - name: other\n", "  - name: other\n    skip: true\n")
    )
    (project / "profiles" / "p2.yaml").write_text("sequence: buck2\n")

    detail = profile_detail("p2")

    assert detail is not None
    steps = {s.path: s for s in detail.steps}
    assert steps["rail"].skipped is False
    assert steps["other"].skipped is True
    skip = [s.model_dump() for s in steps["other"].settings if s.name == "skip"]
    assert skip == [{"name": "skip", "value": "skipped by sequence buck2", "origin": "step"}]


def test_a_skipped_call_shows_its_steps_skipped_by_the_profile(project: Path) -> None:
    (project / "sequences" / "outer.yaml").write_text("steps:\n  - {name: down, sequence: buck}\n")
    (project / "profiles" / "p3.yaml").write_text(
        'sequence: outer\nsteps:\n  down: {skip: "bench has no load"}\n'
    )

    detail = profile_detail("p3")

    assert detail is not None
    steps = {s.path: s for s in detail.steps}
    assert steps["down/rail"].skipped is True
    skip = [s for s in steps["down/rail"].settings if s.name == "skip"]
    assert [(s.value, s.origin) for s in skip] == [
        ("skipped by profile p3: bench has no load", "profile")
    ]


def test_a_profile_skip_shows_the_steps_that_require_it_skipped_with_the_cause(
    project: Path,
) -> None:
    (project / "sequences" / "buck3.yaml").write_text(
        _SEQUENCE.replace("  - name: other\n", "  - name: other\n    requires: [rail]\n")
    )
    (project / "profiles" / "p4.yaml").write_text("sequence: buck3\nsteps:\n  rail: {skip: true}\n")

    detail = profile_detail("p4")

    assert detail is not None
    steps = {s.path: s for s in detail.steps}
    assert steps["other"].skipped is True
    skip = [s.model_dump() for s in steps["other"].settings if s.name == "skip"]
    assert skip == [
        {"name": "skip", "value": "requires 'rail', which was skipped", "origin": "profile"}
    ]


def _knock_ons(profile_id: str) -> dict[str, tuple[str, str]]:
    """The skip each step is shown with because of a requirement: path -> (value, origin)."""
    detail = profile_detail(profile_id)
    assert detail is not None
    return {
        step.path: (value, setting.origin)
        for step in detail.steps
        for setting in step.settings
        if setting.name == "skip" and "requires" in (value := setting.value or "")
    }


def test_a_step_requiring_a_step_inside_a_call_is_knocked_on_by_it(project: Path) -> None:
    (project / "sequences" / "inner.yaml").write_text(
        "steps:\n"
        "  - {name: rail, test: tests/test_rail.py::test_rail}\n"
        "  - {name: other, test: tests/test_rail.py::test_rail, requires: [rail]}\n"
    )
    (project / "sequences" / "outer2.yaml").write_text(
        "steps:\n  - {name: down, sequence: inner}\n"
    )
    (project / "profiles" / "p6.yaml").write_text(
        "sequence: outer2\nsteps:\n  down/rail: {skip: true}\n"
    )

    assert _knock_ons("p6") == {"down/other": ("requires 'rail', which was skipped", "profile")}


def test_a_call_whose_steps_are_all_skipped_counts_as_skipped_for_its_requirers(
    project: Path,
) -> None:
    (project / "sequences" / "outer3.yaml").write_text(
        "steps:\n"
        "  - {name: down, sequence: buck}\n"
        "  - {name: after, test: tests/test_rail.py::test_rail, requires: [down]}\n"
    )
    (project / "profiles" / "p7.yaml").write_text(
        "sequence: outer3\nsteps:\n  down/rail: {skip: true}\n  down/other: {skip: true}\n"
    )
    assert _knock_ons("p7") == {"after": ("requires 'down', which was skipped", "profile")}

    # One step of the call still runs: the requirement is met.
    (project / "profiles" / "p8.yaml").write_text(
        "sequence: outer3\nsteps:\n  down/rail: {skip: true}\n"
    )
    assert _knock_ons("p8") == {}


def test_the_steps_of_a_knocked_on_call_inherit_the_cause_and_its_origin(project: Path) -> None:
    (project / "sequences" / "outer4.yaml").write_text(
        "steps:\n"
        "  - {name: first, test: tests/test_rail.py::test_rail}\n"
        "  - {name: down, sequence: buck, requires: [first]}\n"
    )
    (project / "profiles" / "p9.yaml").write_text(
        "sequence: outer4\nsteps:\n  first: {skip: true}\n"
    )
    cause = ("requires 'first', which was skipped", "profile")
    assert _knock_ons("p9") == {"down": cause, "down/rail": cause, "down/other": cause}

    # A skip the sequence file states is the step's own origin.
    (project / "sequences" / "outer5.yaml").write_text(
        "steps:\n"
        "  - {name: first, test: tests/test_rail.py::test_rail, skip: true}\n"
        "  - {name: down, sequence: buck, requires: [first]}\n"
    )
    (project / "profiles" / "p10.yaml").write_text("sequence: outer5\n")
    step_cause = ("requires 'first', which was skipped", "step")
    assert _knock_ons("p10") == {
        "down": step_cause,
        "down/rail": step_cause,
        "down/other": step_cause,
    }


def test_an_un_skip_inside_a_skipped_call_shows_why_it_does_not_run(project: Path) -> None:
    (project / "sequences" / "outer.yaml").write_text("steps:\n  - {name: down, sequence: buck}\n")
    (project / "profiles" / "p5.yaml").write_text(
        "sequence: outer\nsteps:\n  down: {skip: true}\n  down/rail: {skip: false}\n"
    )

    detail = profile_detail("p5")

    assert detail is not None
    steps = {s.path: s for s in detail.steps}
    assert steps["down/rail"].skipped is True
    assert "skip" in steps["down/rail"].overrides
    skip = [s.value for s in steps["down/rail"].settings if s.name == "skip"]
    assert skip == ["skipped by profile p5 (call down)"]


def test_marks_are_the_effective_marks_each_layer_replacing_whole(client: TestClient) -> None:
    steps = {s["path"]: s for s in client.get("/api/profiles/prod").json()["steps"]}
    # The profile's marks replace the sequence default; the step's own replace it too.
    assert steps["rail"]["marks"] == ["fast"]
    assert steps["other"]["marks"] == ["slow"]


def test_resolved_limit_values_carry_their_origin(client: TestClient, project: Path) -> None:
    (project / "profiles" / "tight.yaml").write_text(
        "sequence: buck\nsteps:\n  rail:\n    limits:\n"
        "      v_rail: {low: 3.25, high: 3.35, unit: V}\n"
    )
    steps = {s["path"]: s for s in client.get("/api/profiles/tight").json()["steps"]}
    assert steps["rail"]["limits"] == [
        {"name": "v_rail", "origin": "profile", "value": "3.25 to 3.35 V"}
    ]
    assert steps["other"]["limits"] == [
        {"name": "v_rail", "origin": "sequence default", "value": "3.2 to 3.4 V"}
    ]


def test_a_key_matching_no_step_is_an_error_like_the_run(client: TestClient) -> None:
    response = client.get("/api/profiles/ghost")
    assert response.status_code == 422
    assert "ghost" in response.text


def test_a_sequence_that_does_not_exist_is_an_error_not_no_sequence(client: TestClient) -> None:
    response = client.get("/api/profiles/lost")
    assert response.status_code == 422
    assert "nope" in response.text and "buck" in response.text


def test_sequence_less_profile_lists_keys_only(client: TestClient) -> None:
    body = client.get("/api/profiles/plain").json()
    assert body["steps"] == []
    assert body["keys"] == [{"key": "test_x", "matched": ["tests/test_x.py::test_x"]}]


def test_unknown_is_404(client: TestClient) -> None:
    assert client.get("/api/profiles/nope").status_code == 404


_CODE_TESTS = """\
import pathlib

import pytest

pathlib.Path(__file__).with_name("imported").write_text("yes")


@pytest.mark.testerkit_limits(v_code={"low": 1, "high": 2, "unit": "V"})
@pytest.mark.testerkit_prompts(ask={"message": "which", "prompt_type": "text"})
def test_coded():
    pass
"""


def _code_project(project: Path, profile: str) -> None:
    (project / "tests" / "test_coded.py").write_text(_CODE_TESTS)
    (project / "sequences" / "coded.yaml").write_text(
        "steps:\n  - {name: a, test: tests/test_coded.py::test_coded}\n"
    )
    (project / "profiles" / "coded.yaml").write_text(profile)


def test_a_profile_removing_a_limit_only_the_code_defines_shows(
    client: TestClient, project: Path
) -> None:
    _code_project(project, "sequence: coded\nsteps:\n  a:\n    limits:\n      v_code: null\n")

    response = client.get("/api/profiles/coded")

    assert response.status_code == 200, response.text
    step = response.json()["steps"][0]
    assert step["limits"] == [{"name": "v_code", "origin": "removed by profile", "value": None}]
    cli = CliRunner().invoke(main, ["profile", "show", "coded", "--json"])
    assert cli.exit_code == 0, cli.output
    assert not (project / "tests" / "imported").exists()  # looking never runs the test's code


def test_a_profile_answering_a_prompt_only_the_code_defines_shows(
    client: TestClient, project: Path
) -> None:
    _code_project(project, "sequence: coded\nsteps:\n  a:\n    auto_answers: {ask: yes}\n")

    response = client.get("/api/profiles/coded")

    assert response.status_code == 200, response.text
    cli = CliRunner().invoke(main, ["profile", "show", "coded", "--json"])
    assert cli.exit_code == 0, cli.output
    assert not (project / "tests" / "imported").exists()  # looking never runs the test's code


def test_on_error_shows_with_the_layer_it_comes_from(project: Path) -> None:
    (project / "sequences" / "buck.yaml").write_text(
        "on_error: continue\nsteps:\n"
        "  - {name: rail, test: tests/test_rail.py::test_rail}\n"
        "  - {name: other, test: tests/test_rail.py::test_rail, on_error: stop}\n"
        "  - {name: third, test: tests/test_rail.py::test_rail, on_error: stop}\n"
    )
    (project / "profiles" / "tuned.yaml").write_text(
        "sequence: buck\non_error: stop\nsteps:\n  third: {on_error: continue}\n"
    )
    (project / "profiles" / "plain_seq.yaml").write_text("sequence: buck\n")

    detail = profile_detail("tuned")

    assert detail is not None
    shown = {s.path: {x.name: (x.value, x.origin) for x in s.settings} for s in detail.steps}
    assert shown["rail"]["on_error"] == ("stop", "profile default")
    assert shown["other"]["on_error"] == ("stop", "step")
    assert shown["third"]["on_error"] == ("continue", "profile")
    bare = profile_detail("plain_seq")
    assert bare is not None
    assert {
        s.path: dict((x.name, x.origin) for x in s.settings)["on_error"] for s in bare.steps
    } == {
        "rail": "sequence default",
        "other": "step",
        "third": "step",
    }


def test_timeout_seconds_shows_with_the_layer_it_comes_from(project: Path) -> None:
    (project / "sequences" / "buck.yaml").write_text(
        "timeout_seconds: 90\nsteps:\n"
        "  - {name: rail, test: tests/test_rail.py::test_rail, timeout_seconds: 30}\n"
        "  - {name: other, test: tests/test_rail.py::test_rail}\n"
        "  - {name: third, test: tests/test_rail.py::test_rail}\n"
    )
    (project / "profiles" / "tuned.yaml").write_text(
        "sequence: buck\ntimeout_seconds: 10\nsteps:\n  third: {timeout_seconds: 5}\n"
    )

    detail = profile_detail("tuned")

    assert detail is not None
    shown = {s.path: {x.name: (x.value, x.origin) for x in s.settings} for s in detail.steps}
    assert shown["rail"]["timeout_seconds"] == ("30", "step")
    # The value at the top limits the whole sequence: no step takes it over.
    assert "timeout_seconds" not in shown["other"]
    assert shown["third"]["timeout_seconds"] == ("5", "profile")


def test_a_null_setting_clears_what_it_inherits_and_shows_as_removed(project: Path) -> None:
    (project / "sequences" / "buck.yaml").write_text(
        "on_fail: stop\non_error: continue\ntimeout_seconds: 90\nsteps:\n"
        "  - {name: rail, test: tests/test_rail.py::test_rail, timeout_seconds: 30}\n"
        "  - {name: other, test: tests/test_rail.py::test_rail, timeout_seconds: null}\n"
        "  - {name: third, test: tests/test_rail.py::test_rail}\n"
    )
    (project / "profiles" / "tuned.yaml").write_text(
        "sequence: buck\non_fail: null\nsteps:\n"
        "  third: {on_error: null}\n  rail: {timeout_seconds: null}\n"
    )

    detail = profile_detail("tuned")

    assert detail is not None
    shown = {s.path: {x.name: (x.value, x.origin) for x in s.settings} for s in detail.steps}
    removed = (None, "removed by profile")
    assert shown["rail"]["on_fail"] == removed
    assert shown["rail"]["timeout_seconds"] == removed
    assert "timeout_seconds" not in shown["other"]  # it had none to remove
    assert "timeout_seconds" not in shown["third"]
    assert shown["third"]["on_error"] == removed


def test_settings_that_do_not_apply_to_a_step_are_not_shown(project: Path) -> None:
    """A prompt step has no limit, and a cleanup step never stops anything. A time limit shows
    where it is written."""
    (project / "sequences" / "kid.yaml").write_text(
        "steps:\n  - {name: x, test: tests/test_rail.py::test_rail}\n"
    )
    (project / "sequences" / "buck.yaml").write_text(
        "on_error: stop\non_fail: stop\ntimeout_seconds: 90\nsteps:\n"
        "  - {name: rail, test: tests/test_rail.py::test_rail, timeout_seconds: 5}\n"
        "  - {name: ask, prompt: Connect it}\n"
        "  - {name: kid, sequence: kid, timeout_seconds: 7}\n"
        "cleanup:\n"
        "  - {name: power_off, test: tests/test_rail.py::test_rail}\n"
    )
    (project / "profiles" / "tuned.yaml").write_text(
        "sequence: buck\non_error: stop\ntimeout_seconds: 10\n"
    )

    detail = profile_detail("tuned")

    assert detail is not None
    shown = {s.path: {x.name for x in s.settings} for s in detail.steps}
    assert {"on_error", "on_fail", "timeout_seconds"} <= shown["rail"]
    assert "timeout_seconds" not in shown["ask"]
    assert {"on_error", "on_fail", "timeout_seconds"} <= shown["kid"]
    assert not shown["power_off"] & {"on_error", "on_fail"}
    assert "timeout_seconds" not in shown["power_off"]
