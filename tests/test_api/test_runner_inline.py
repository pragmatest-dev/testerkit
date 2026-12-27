"""E1: a launch may carry an inline sequence and/or profile (run-scoped files, not the project)."""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from testerkit.api.models import LaunchRequest
from testerkit.api.runner import TestRunner
from testerkit.config_errors import ConfigError
from testerkit.data.data_dir import resolve_data_dir
from testerkit.execution.inline import (
    INLINE_PROFILE_ENV,
    INLINE_SEQUENCE_ENV,
    remove_inline_files,
)
from testerkit.store import load_profile, load_sequence

SEQUENCE: dict[str, Any] = {
    "steps": [
        {"name": "first", "test": "tests/test_a.py::test_one"},
        {"name": "second", "test": "tests/test_a.py::test_two", "requires": ["first"]},
    ]
}


class _FakeProcess:
    stdout = None
    returncode: int | None = 0

    async def wait(self) -> int:
        return 0


class _EndlessProcess(_FakeProcess):
    returncode = None

    async def wait(self) -> int:
        await asyncio.Event().wait()
        return 0


@pytest.fixture
def launched(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Every launch's command and environment, with no process started."""
    calls: list[dict[str, Any]] = []

    async def fake_exec(*cmd: str, **kwargs: Any) -> _FakeProcess:
        env = kwargs["env"]
        call: dict[str, Any] = {"cmd": cmd, "env": env}
        # The inline files live only while the process runs: read them here, as it would.
        if sequence := env.get(INLINE_SEQUENCE_ENV):
            call["steps"] = [s.name for s in load_sequence(Path(sequence)).main]
            folder = Path(sequence).parent
            call["modes"] = {
                p.relative_to(folder).as_posix(): p.stat().st_mode & 0o777
                for p in [folder, *folder.rglob("*")]
            }
        if profile := env.get(INLINE_PROFILE_ENV):
            call["mock_instruments"] = load_profile(Path(profile)).mock_instruments
        calls.append(call)
        return _FakeProcess()

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    for name in (
        "TESTERKIT_USE_AUTO_ANSWERS",
        "TESTERKIT_MOCK_INSTRUMENTS",
        "TESTERKIT_TEST_PROFILE",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.delenv("PYTEST_ADDOPTS", raising=False)
    return calls


def _start(project: Path, **fields: Any) -> str:
    async def go() -> str:
        runner = TestRunner(data_dir=resolve_data_dir())
        launch = await runner.start(_request(**fields), project)
        await asyncio.gather(*(r.task for r in runner.runs.values() if r.task))
        return launch.run_id

    return asyncio.run(go())


def _inline_folder(run_id: str) -> Path:
    return resolve_data_dir() / "files" / "_inline" / run_id


def _bare_project(tmp_path: Path) -> Path:
    (tmp_path / "testerkit.yaml").write_text("name: demo\n")
    return tmp_path


def _request(**fields: Any) -> LaunchRequest:
    """A request built from raw bodies, the way the HTTP and MCP callers give them."""
    return LaunchRequest.model_validate(fields)


class TestRequest:
    def test_both_bodies_validate_in_memory_with_the_existing_models(self) -> None:
        request = _request(
            inline_sequence=SEQUENCE,
            inline_profile={"mock_instruments": True, "steps": {"second": {"skip": True}}},
        )
        assert request.inline_sequence and request.inline_profile
        assert [s.name for s in request.inline_sequence.main] == ["first", "second"]
        assert request.inline_profile.mock_instruments is True

    def test_a_bad_body_is_refused_by_its_schema(self) -> None:
        with pytest.raises(ValidationError):
            _request(inline_sequence={"steps": [{"name": "x"}]})
        with pytest.raises(ValidationError):
            _request(inline_profile={"no_such_field": 1})

    def test_an_inline_sequence_has_no_id(self) -> None:
        with pytest.raises(ValidationError, match="no id"):
            _request(inline_sequence={"id": "x", **SEQUENCE})

    @pytest.mark.parametrize("named", [{"sequence": "s"}, {"no_sequence": True}])
    def test_inline_and_named_sequence_exclude_each_other(self, named: dict[str, Any]) -> None:
        with pytest.raises(ValidationError, match="inline_sequence"):
            _request(inline_sequence=SEQUENCE, **named)

    @pytest.mark.parametrize("named", [{"test_profile": "p"}, {"no_test_profile": True}])
    def test_inline_and_named_profile_exclude_each_other(self, named: dict[str, Any]) -> None:
        with pytest.raises(ValidationError, match="inline_profile"):
            _request(inline_profile={}, **named)


MARKS_BODIES = [
    ("inline_sequence", {"marks": [{"skipif": "1 == 1"}], **SEQUENCE}, "inline_sequence.marks"),
    (
        "inline_sequence",
        {"steps": [{"name": "a", "test": "t.py::t", "marks": [{"xfail": "True"}]}]},
        "inline_sequence.steps.0.marks",
    ),
    (
        "inline_sequence",
        {"setup": [{"name": "a", "test": "t.py::t", "marks": [{"xfail": "True"}]}]},
        "inline_sequence.setup.0.marks",
    ),
    (
        "inline_sequence",
        {"cleanup": [{"name": "a", "action": "t.py::t", "marks": [{"xfail": "True"}]}]},
        "inline_sequence.cleanup.0.marks",
    ),
    ("inline_profile", {"steps": {"first": {"marks": [{"slow": None}]}}}, "steps.first.marks"),
]


class TestInlineMarksRefused:
    @pytest.mark.parametrize(("key", "body", "field"), MARKS_BODIES)
    def test_a_marks_key_is_a_validation_error_naming_it(
        self, key: str, body: dict[str, Any], field: str
    ) -> None:
        with pytest.raises(ValidationError, match="not accepted in inline bodies") as info:
            _request(**{key: body})
        assert field in str(info.value) and "sequence or profile as a file" in str(info.value)

    def test_the_http_route_answers_422(self, tmp_path: Path) -> None:
        from fastapi.testclient import TestClient

        from testerkit.api.app import create_app

        response = TestClient(create_app()).post(
            "/api/runs", json={"inline_sequence": {"marks": [{"skipif": "1"}], **SEQUENCE}}
        )
        assert response.status_code == 422
        assert "not accepted in inline bodies" in response.text

    def test_a_committed_file_with_marks_still_loads(self, tmp_path: Path) -> None:
        path = tmp_path / "s.yaml"
        path.write_text("marks: [{skipif: 'False'}]\nsteps: []\n")
        assert load_sequence(path).marks == [{"skipif": "False"}]

    @pytest.mark.parametrize(("key", "body", "field"), MARKS_BODIES)
    def test_the_plugin_refuses_a_hand_set_variable_too(
        self, key: str, body: dict[str, Any], field: str, tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:  # fmt: skip
        from testerkit.execution.inline import INLINE_PROFILE_ENV as P
        from testerkit.execution.inline import load_inline_bodies
        from testerkit.store import dump_yaml

        path = tmp_path / "inline.yaml"
        path.write_text(dump_yaml(body))
        monkeypatch.setenv(INLINE_SEQUENCE_ENV if key == "inline_sequence" else P, str(path))
        with pytest.raises(ConfigError, match="not accepted in inline bodies"):
            load_inline_bodies()


CODE = "Limit(high=ctx.get_param('vin') * 0.01)"


def _limit_bodies(limit: dict[str, Any]) -> list[tuple[str, dict[str, Any], str]]:
    """The same limit in every place an inline body can carry one: key, body, field."""
    limits = {"limits": {"v": limit}}
    return [
        ("inline_sequence", {**SEQUENCE, **limits}, "inline_sequence.limits.v"),
        (
            "inline_sequence",
            {"steps": [{"name": "a", "test": "t.py::t", **limits}]},
            "inline_sequence.steps.0.limits.v",
        ),
        (
            "inline_sequence",
            {"setup": [{"name": "a", "test": "t.py::t", **limits}]},
            "inline_sequence.setup.0.limits.v",
        ),
        (
            "inline_sequence",
            {"cleanup": [{"name": "a", "test": "t.py::t", **limits}]},
            "inline_sequence.cleanup.0.limits.v",
        ),
        ("inline_profile", {"steps": {"first": limits}}, "inline_profile.steps.first.limits.v"),
    ]


class TestInlineLimitCode:
    """A launch may name code that is already on the machine, but not contain code."""

    @pytest.mark.parametrize(("key", "body", "field"), _limit_bodies({"callable": CODE}))
    def test_python_text_is_a_validation_error_naming_it(
        self, key: str, body: dict[str, Any], field: str
    ) -> None:
        with pytest.raises(ValidationError, match="Python text is not accepted") as info:
            _request(**{key: body})
        assert f"{field}.callable" in str(info.value)

    def test_python_text_in_a_band_is_refused(self) -> None:
        limit = {"bands": [{"when": {"vin": 5}, "callable": CODE}]}
        with pytest.raises(ValidationError, match=r"limits\.v\.bands\.0\.callable"):
            _request(inline_sequence={**SEQUENCE, "limits": {"v": limit}})

    @pytest.mark.parametrize(
        "text", ["__import__('os').getcwd()", "ctx", "a.b()", "a.b if x else y", "a.b\nc.d", "a."]
    )
    def test_anything_but_a_dotted_name_is_refused(self, text: str) -> None:
        with pytest.raises(ValidationError, match="Python text is not accepted"):
            _request(inline_sequence={**SEQUENCE, "limits": {"v": {"callable": text}}})

    @pytest.mark.parametrize(("key", "body", "field"), _limit_bodies({"callable": "my_limits.v"}))
    def test_a_function_name_is_accepted(self, key: str, body: dict[str, Any], field: str) -> None:
        assert getattr(_request(**{key: body}), key) is not None

    def test_the_http_route_answers_422(self) -> None:
        from fastapi.testclient import TestClient

        from testerkit.api.app import create_app

        body = {**SEQUENCE, "limits": {"v": {"callable": CODE}}}
        response = TestClient(create_app()).post("/api/runs", json={"inline_sequence": body})
        assert response.status_code == 422
        assert "Python text is not accepted" in response.text

    def test_a_committed_file_keeps_python_text(self, tmp_path: Path) -> None:
        path = tmp_path / "s.yaml"
        path.write_text(f'limits: {{v: {{callable: "{CODE}"}}}}\nsteps: []\n')
        limit = load_sequence(path).limits["v"]
        assert limit is not None and limit.callable == CODE

    @pytest.mark.parametrize(("key", "body", "field"), _limit_bodies({"callable": CODE}))
    def test_the_plugin_refuses_a_hand_set_variable_too(
        self, key: str, body: dict[str, Any], field: str, tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:  # fmt: skip
        from testerkit.execution.inline import load_inline_bodies
        from testerkit.store import dump_yaml

        path = tmp_path / "inline.yaml"
        path.write_text(dump_yaml(body))
        monkeypatch.setenv(
            INLINE_SEQUENCE_ENV if key == "inline_sequence" else INLINE_PROFILE_ENV, str(path)
        )
        with pytest.raises(ConfigError, match="Python text is not accepted"):
            load_inline_bodies()


class TestPluginRefusesCallStep:
    def test_a_hand_set_variable_with_a_call_step_is_refused(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from testerkit.execution.inline import load_inline_bodies
        from testerkit.store import dump_yaml

        path = tmp_path / "inline.yaml"
        path.write_text(dump_yaml({"steps": [{"name": "c", "sequence": "other"}]}))
        monkeypatch.setenv(INLINE_SEQUENCE_ENV, str(path))
        with pytest.raises(ConfigError, match="cannot call another sequence"):
            load_inline_bodies()


class TestCarriage:
    def test_the_bodies_ride_as_run_scoped_files_and_the_project_stays_clean(
        self, tmp_path: Path, launched: list[dict[str, Any]]
    ) -> None:
        project = _bare_project(tmp_path)
        before = sorted(p.name for p in project.rglob("*"))
        run_id = _start(
            project,
            inline_sequence=SEQUENCE,
            inline_profile={"mock_instruments": True},
        )
        assert sorted(p.name for p in project.rglob("*")) == before
        env = launched[0]["env"]
        sequence_file = Path(env[INLINE_SEQUENCE_ENV])
        profile_file = Path(env[INLINE_PROFILE_ENV])
        folder = _inline_folder(run_id)
        assert sequence_file.is_relative_to(folder) and profile_file.is_relative_to(folder)
        assert launched[0]["steps"] == ["first", "second"]
        assert launched[0]["mock_instruments"] is True

    @pytest.mark.skipif(os.name == "nt", reason="POSIX file modes")
    def test_only_the_launching_user_can_read_the_files(
        self, tmp_path: Path, launched: list[dict[str, Any]]
    ) -> None:
        _start(_bare_project(tmp_path), inline_sequence=SEQUENCE, inline_profile={})
        assert launched[0]["modes"] == {
            ".": 0o700,
            "inline.yaml": 0o600,
            "profile": 0o700,
            "profile/inline.yaml": 0o600,
        }

    def test_the_files_are_deleted_when_the_run_ends(
        self, tmp_path: Path, launched: list[dict[str, Any]]
    ) -> None:
        run_id = _start(_bare_project(tmp_path), inline_sequence=SEQUENCE, inline_profile={})
        assert launched[0]["steps"] == ["first", "second"]  # there while the process ran
        assert not _inline_folder(run_id).exists()

    def test_the_files_are_deleted_when_the_process_never_starts(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def no_exec(*cmd: str, **kwargs: Any) -> None:
            raise FileNotFoundError("uv")

        monkeypatch.setattr(asyncio, "create_subprocess_exec", no_exec)
        run_id = _start(_bare_project(tmp_path), inline_sequence=SEQUENCE)
        assert not _inline_folder(run_id).exists()

    def test_a_launcher_that_stops_mid_run_leaves_them_for_the_test_process(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        project = _bare_project(tmp_path)

        async def go() -> str:
            started = asyncio.Event()

            async def fake_exec(*cmd: str, **kwargs: Any) -> _EndlessProcess:
                started.set()
                return _EndlessProcess()

            monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
            runner = TestRunner(data_dir=resolve_data_dir())
            launch = await runner.start(_request(inline_sequence=SEQUENCE), project)
            await started.wait()
            await asyncio.sleep(0)
            task = runner.runs[launch.run_id].task
            assert task is not None
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            return launch.run_id

        run_id = asyncio.run(go())
        try:
            assert (_inline_folder(run_id) / "inline.yaml").is_file()
        finally:
            remove_inline_files(run_id, resolve_data_dir())

    def test_no_new_cli_flag_carries_them(
        self, tmp_path: Path, launched: list[dict[str, Any]]
    ) -> None:
        _start(_bare_project(tmp_path), inline_sequence=SEQUENCE, inline_profile={})
        flags = [t.partition("=")[0] for t in launched[0]["cmd"] if t.startswith("--")]
        assert not any(
            "inline" in f or f.startswith(("--sequence", "--test-profile")) for f in flags
        )

    def test_a_launch_without_them_sets_no_variable(
        self, tmp_path: Path, launched: list[dict[str, Any]]
    ) -> None:
        _start(_bare_project(tmp_path))
        assert INLINE_SEQUENCE_ENV not in launched[0]["env"]
        assert INLINE_PROFILE_ENV not in launched[0]["env"]

    def test_a_call_step_is_refused_before_anything_starts(
        self, tmp_path: Path, launched: list[dict[str, Any]]
    ) -> None:
        body = {"steps": [{"name": "c", "sequence": "other"}]}
        with pytest.raises(ConfigError, match="cannot call another sequence"):
            _start(_bare_project(tmp_path), inline_sequence=body)
        assert launched == []


class TestAgentChecks:
    def test_an_agent_cannot_use_auto_answers_by_an_inline_profile(
        self, tmp_path: Path, launched: list[dict[str, Any]]
    ) -> None:
        with pytest.raises(ConfigError, match="profile's `use_auto_answers`"):
            _start(
                _bare_project(tmp_path),
                started_by="agent",
                inline_profile={"use_auto_answers": True},
                mock_instruments=False,
            )
        assert launched == []

    def test_an_inline_profile_that_mocks_lifts_the_refusal(
        self, tmp_path: Path, launched: list[dict[str, Any]]
    ) -> None:
        _start(
            _bare_project(tmp_path),
            started_by="agent",
            inline_profile={"use_auto_answers": True, "mock_instruments": True},
        )
        assert launched

    def test_an_inline_profile_replaces_the_default_profile_in_the_check(
        self, tmp_path: Path, launched: list[dict[str, Any]]
    ) -> None:
        project = _bare_project(tmp_path)
        (project / "testerkit.yaml").write_text("name: demo\ndefault_profile: bench\n")
        (project / "profiles").mkdir()
        (project / "profiles" / "bench.yaml").write_text("use_auto_answers: true\n")
        _start(project, started_by="agent", inline_profile={})
        assert launched


class TestInlineMocksKeepE5:
    def test_inline_mocks_on_real_instruments_still_refuse_agent_auto_answers(
        self, tmp_path: Path, launched: list[dict[str, Any]]
    ) -> None:
        body = {"steps": [{"name": "a", "test": "t.py::t", "mocks": [{"target": "x.y"}]}]}
        with pytest.raises(ConfigError, match="profile's `use_auto_answers`"):
            _start(
                _bare_project(tmp_path),
                started_by="agent",
                inline_sequence=body,
                inline_profile={"use_auto_answers": True},
                mock_instruments=False,
            )
        assert launched == []


def test_the_run_tool_takes_both_bodies_and_says_so() -> None:
    from testerkit.mcp.server import create_mcp_server

    tool = asyncio.run(create_mcp_server().get_tool("testerkit_run"))
    schema = tool.parameters
    assert {"inline_sequence", "inline_profile"} <= set(schema["properties"])
    assert "inline_sequence" in (tool.description or "")
    assert json.dumps(schema)  # serialisable
