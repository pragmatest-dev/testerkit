"""Coverage for ``required_inputs`` resolution and ``default_profile``.

The resolver runs at session start and walks every declared input
through CLI flag → env var → ``testerkit.prompts.ask`` (in that order),
fail-fast on missing values. ``default_profile`` + ``--no-test-profile``
control disambiguation when profiles are declared.
"""

from __future__ import annotations

import argparse
from types import SimpleNamespace
from typing import Any

import pytest
from jsonschema import Draft202012Validator
from pydantic import ValidationError

from testerkit.config_errors import ConfigError
from testerkit.data.read_models import RUNS_COLUMNS
from testerkit.execution._state import get_session_inputs, set_session_inputs
from testerkit.execution.profiles import (
    fill_operator,
    install_session_inputs,
    required_input_key_to_cli_flag,
    required_input_key_to_env_var,
    required_input_stages,
    resolve_default_profile,
    resolve_required_inputs,
)
from testerkit.models.project import (
    REFUSED_INPUT_KEYS,
    PhasePolicy,
    ProfileConfig,
    ProjectConfig,
)
from testerkit.models.test_config import PromptConfig
from testerkit.prompts import set_prompt_handler
from testerkit.pytest_plugin import hooks
from testerkit.store import load_project


class _StubConfig:
    """Minimal pytest config stand-in exposing ``getoption``."""

    def __init__(self, options: dict[str, str | None] | None = None) -> None:
        self._opts = options or {}

    def getoption(self, name: str, default: object = None) -> object:
        return self._opts.get(name, default)


# ---------------------------------------------------------------------------
# key → flag / env helpers
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("given", ["abc", "23,4", "nan"])
@pytest.mark.parametrize("by_flag", [True, False])
def test_a_number_input_refuses_anything_else_before_the_run(
    monkeypatch: pytest.MonkeyPatch, given: str, by_flag: bool
) -> None:
    room = PromptConfig(message="Room?", prompt_type="number")
    project = ProjectConfig(name="demo", required_inputs={"room": room})
    if not by_flag:
        monkeypatch.setenv("TESTERKIT_ROOM", given)
    config = _StubConfig({"--room": given} if by_flag else {})
    with pytest.raises(ConfigError, match="--room" if by_flag else "TESTERKIT_ROOM"):
        resolve_required_inputs(project, config)


@pytest.mark.parametrize("given_by", ["--cso-code", "TESTERKIT_CSO_CODE"])
def test_a_choice_input_refuses_a_value_outside_the_choices(
    monkeypatch: pytest.MonkeyPatch, given_by: str
) -> None:
    cso = PromptConfig(message="CSO?", prompt_type="choice", choices=["RFB", "KLM"])
    project = ProjectConfig(name="demo", required_inputs={"cso_code": cso})
    if given_by.startswith("TESTERKIT_"):
        monkeypatch.setenv(given_by, "DLN")
    config = _StubConfig({given_by: "DLN"} if given_by.startswith("--") else {})
    with pytest.raises(ConfigError) as excinfo:
        resolve_required_inputs(project, config)
    text = str(excinfo.value)
    assert given_by in text and "'DLN'" in text and "RFB, KLM" in text


def test_a_choice_input_takes_one_of_its_choices() -> None:
    cso = PromptConfig(message="CSO?", prompt_type="choice", choices=["RFB"])
    project = ProjectConfig(name="demo", required_inputs={"cso_code": cso})
    config = _StubConfig({"--cso-code": "RFB"})
    assert resolve_required_inputs(project, config)["cso_code"].value == "RFB"


def test_the_refusal_names_the_option_that_gave_a_run_column() -> None:
    who = PromptConfig(message="Who?", prompt_type="choice", choices=["RF"])
    project = ProjectConfig(name="demo", required_inputs={"operator_id": who})
    with pytest.raises(ConfigError, match="--operator gives 'XX'"):
        resolve_required_inputs(project, _StubConfig({"--operator": "XX"}))


def test_cli_flag_underscore_to_hyphen() -> None:
    assert required_input_key_to_cli_flag("lot_number") == "--lot-number"
    assert required_input_key_to_cli_flag("wafer_id") == "--wafer-id"


def test_env_var_uppercase_with_prefix() -> None:
    assert required_input_key_to_env_var("lot_number") == "TESTERKIT_LOT_NUMBER"
    assert required_input_key_to_env_var("operator") == "TESTERKIT_OPERATOR"


# ---------------------------------------------------------------------------
# resolve_required_inputs — CLI > env > prompt fallthrough
# ---------------------------------------------------------------------------


def test_resolve_returns_empty_when_nothing_declared() -> None:
    project = ProjectConfig(name="p")
    config = _StubConfig({})
    assert resolve_required_inputs(project, config) == {}


def test_cli_flag_wins_over_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TESTERKIT_LOT_NUMBER", "from_env")
    project = ProjectConfig(
        name="p",
        required_inputs={"lot_number": PromptConfig(message="lot?", prompt_type="text")},
    )
    config = _StubConfig({"--lot-number": "from_flag"})
    assert resolve_required_inputs(project, config)["lot_number"].value == "from_flag"


def test_env_var_wins_when_no_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TESTERKIT_LOT_NUMBER", "L42")
    project = ProjectConfig(
        name="p",
        required_inputs={"lot_number": PromptConfig(message="lot?", prompt_type="text")},
    )
    config = _StubConfig({})
    assert resolve_required_inputs(project, config)["lot_number"].value == "L42"


def test_prompt_handler_fallthrough_when_no_flag_or_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("TESTERKIT_WAFER_ID", raising=False)
    set_prompt_handler(lambda cfg: "W17")
    try:
        project = ProjectConfig(
            name="p",
            required_inputs={"wafer_id": PromptConfig(message="wafer?", prompt_type="text")},
        )
        config = _StubConfig({})
        assert resolve_required_inputs(project, config)["wafer_id"].value == "W17"
    finally:
        set_prompt_handler(None)


def test_missing_required_input_raises_usage_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("TESTERKIT_LOT_NUMBER", raising=False)
    set_prompt_handler(None)  # No handler; auto-confirm not set; non-tty -> error
    project = ProjectConfig(
        name="p",
        required_inputs={"lot_number": PromptConfig(message="lot?", prompt_type="text")},
    )
    config = _StubConfig({})
    with pytest.raises(ConfigError, match="lot_number") as excinfo:
        resolve_required_inputs(project, config)
    assert "required_inputs_recorded" in str(excinfo.value)
    assert "--lot-number" in str(excinfo.value)
    assert "TESTERKIT_LOT_NUMBER" in str(excinfo.value)


def test_empty_prompt_value_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TESTERKIT_LOT_NUMBER", raising=False)
    set_prompt_handler(lambda cfg: "")
    try:
        project = ProjectConfig(
            name="p",
            required_inputs={"lot_number": PromptConfig(message="lot?", prompt_type="text")},
        )
        config = _StubConfig({})
        with pytest.raises(ConfigError, match="lot_number") as excinfo:
            resolve_required_inputs(project, config)
        assert "required_inputs_recorded" in str(excinfo.value)
        assert "--lot-number" in str(excinfo.value)
        assert "TESTERKIT_LOT_NUMBER" in str(excinfo.value)
    finally:
        set_prompt_handler(None)


def test_not_required_is_never_asked(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TESTERKIT_LOT_NUMBER", raising=False)
    calls: list[str] = []

    def asker(prompt: PromptConfig, field: str) -> str:
        calls.append(field)
        return "asked"

    project = ProjectConfig(
        name="p",
        phases={"production": PhasePolicy(required_inputs_recorded=False)},
        required_inputs={"lot_number": _text("lot?")},
    )
    assert resolve_required_inputs(project, _StubConfig({}), phase="production", asker=asker) == {}
    assert calls == []
    config = _StubConfig({"--lot-number": "L1"})
    found = resolve_required_inputs(project, config, phase="production", asker=asker)
    assert found["lot_number"].value == "L1"


def test_development_may_require_inputs(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TESTERKIT_LOT_NUMBER", raising=False)
    calls: list[str] = []

    def asker(prompt: PromptConfig, field: str) -> str:
        calls.append(field)
        return "asked"

    project = ProjectConfig(
        name="p",
        phases={"development": PhasePolicy(required_inputs_recorded=True)},
        required_inputs={"lot_number": _text("lot?")},
    )
    resolved = resolve_required_inputs(project, _StubConfig({}), phase="development", asker=asker)
    assert calls == ["lot_number"]
    assert resolved == {"lot_number": ("asked", "operator")}


# ---------------------------------------------------------------------------
# resolve_default_profile — disambiguation rules
# ---------------------------------------------------------------------------


def test_no_profiles_declared_returns_none() -> None:
    project = ProjectConfig(name="p")
    assert resolve_default_profile(None, False, project) is None


def test_explicit_profile_name_passes_through() -> None:
    project = ProjectConfig(
        name="p",
        profiles={"prod": ProfileConfig(test_phase="production")},
    )
    assert resolve_default_profile("prod", False, project) == "prod"


def test_no_profile_flag_bypasses_default() -> None:
    project = ProjectConfig(
        name="p",
        default_profile="prod",
        profiles={"prod": ProfileConfig(test_phase="production")},
    )
    assert resolve_default_profile(None, True, project) is None


def test_default_profile_applied_when_bare_pytest() -> None:
    project = ProjectConfig(
        name="p",
        default_profile="dev",
        profiles={
            "dev": ProfileConfig(test_phase="development"),
            "prod": ProfileConfig(test_phase="production"),
        },
    )
    assert resolve_default_profile(None, False, project) == "dev"


def test_profiles_declared_no_selection_no_default_returns_none() -> None:
    project = ProjectConfig(
        name="p",
        profiles={
            "dev": ProfileConfig(test_phase="development"),
            "prod": ProfileConfig(test_phase="production"),
        },
    )
    assert resolve_default_profile(None, False, project) is None


# ---------------------------------------------------------------------------
# Y180 / Y181 — a key named like a run column fills it; operator falls back to the OS user
# ---------------------------------------------------------------------------


class _OptionConfig(_StubConfig):
    """A stub with the ``option`` namespace the run columns are filled on."""

    def __init__(self, options: dict[str, str | None] | None = None) -> None:
        super().__init__(options)
        self.option = SimpleNamespace(operator=None, uut_lot_number=None)


def _text(message: str) -> PromptConfig:
    return PromptConfig(message=message, prompt_type="text")


def test_a_required_operator_id_is_asked_and_fills_the_operator() -> None:
    set_prompt_handler(lambda cfg: "badge-7")
    try:
        project = ProjectConfig(name="p", required_inputs={"operator_id": _text("Who?")})
        config = _OptionConfig()
        inputs = install_session_inputs(project, config, phase="production")
        assert inputs == {"operator_id": ("badge-7", "operator")}
        assert config.option.operator == "badge-7"
    finally:
        set_prompt_handler(None)
        set_session_inputs({})


def test_required_inputs_are_asked_operator_then_lot_then_the_rest() -> None:
    project = ProjectConfig(
        name="p",
        required_inputs={
            "wafer_id": _text("Wafer?"),
            "uut_lot_number": _text("Lot?"),
            "operator_id": _text("Who?"),
            "bay": _text("Bay?"),
        },
    )
    assert required_input_stages(project) == (
        ["operator_id"],
        ["uut_lot_number", "wafer_id", "bay"],
    )


def test_a_stage_of_inputs_adds_to_the_ones_already_resolved() -> None:
    set_prompt_handler(lambda cfg: "x")
    try:
        project = ProjectConfig(
            name="p", required_inputs={"operator_id": _text("Who?"), "wafer_id": _text("W?")}
        )
        config = _OptionConfig()
        install_session_inputs(project, config, phase="production", keys=["operator_id"])
        install_session_inputs(project, config, phase="production", keys=["wafer_id"], merge=True)
        assert set(get_session_inputs()) == {"operator_id", "wafer_id"}
    finally:
        set_prompt_handler(None)
        set_session_inputs({})


def test_a_required_lot_number_fills_the_run_lot() -> None:
    set_prompt_handler(lambda cfg: "LOT-9")
    try:
        project = ProjectConfig(name="p", required_inputs={"uut_lot_number": _text("Lot?")})
        config = _OptionConfig()
        install_session_inputs(project, config, phase="production")
        assert config.option.uut_lot_number == "LOT-9"
    finally:
        set_prompt_handler(None)
        set_session_inputs({})


def test_another_key_stays_in_the_session_inputs_only() -> None:
    set_prompt_handler(lambda cfg: "W1")
    try:
        project = ProjectConfig(name="p", required_inputs={"wafer_id": _text("Wafer?")})
        config = _OptionConfig()
        install_session_inputs(project, config, phase="production")
        assert (config.option.operator, config.option.uut_lot_number) == (None, None)
    finally:
        set_prompt_handler(None)
        set_session_inputs({})


def test_the_operator_flag_wins_and_the_input_is_not_asked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("CI", raising=False)

    def refuse(cfg: object) -> str:
        raise AssertionError("must not ask")

    set_prompt_handler(refuse)
    try:
        project = ProjectConfig(name="p", required_inputs={"operator_id": _text("Who?")})
        config = _OptionConfig({"--operator": "flagged"})
        config.option.operator = "flagged"
        assert install_session_inputs(project, config, phase="production") == {
            "operator_id": ("flagged", "operator")
        }
        assert config.option.operator == "flagged"
    finally:
        set_prompt_handler(None)
        set_session_inputs({})


def test_the_lot_flag_wins_and_the_input_is_not_asked() -> None:
    project = ProjectConfig(name="p", required_inputs={"uut_lot_number": _text("Lot?")})
    config = _OptionConfig({"--uut-lot-number": "L1"})
    assert resolve_required_inputs(project, config)["uut_lot_number"].value == "L1"


def test_the_operator_falls_back_to_the_os_login_user(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("testerkit.execution.profiles.getpass.getuser", lambda: "ryan")
    config = _OptionConfig()
    assert fill_operator(config) == "ryan"
    assert config.option.operator == "ryan"


def test_an_operator_already_set_is_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("testerkit.execution.profiles.getpass.getuser", lambda: "ryan")
    config = _OptionConfig()
    config.option.operator = "badge-7"
    assert fill_operator(config) == "badge-7"


def test_a_login_lookup_that_raises_leaves_the_operator_empty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken() -> str:
        raise OSError("no login")

    monkeypatch.setattr("testerkit.execution.profiles.getpass.getuser", broken)
    config = _OptionConfig()
    assert fill_operator(config) is None
    assert config.option.operator is None


# ---------------------------------------------------------------------------
# Y218 (41) — keys `required_inputs:` may not declare
# ---------------------------------------------------------------------------


def test_the_refused_keys_cover_every_run_column_and_flag(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "testerkit.yaml").write_text("name: p\n")
    monkeypatch.chdir(tmp_path)
    columns = {name for name, _ in RUNS_COLUMNS}
    flags: set[str] = set()
    hidden: set[str] = set()  # options kept only to say what replaced them

    class _Group:
        def addoption(self, *names: str, **kwargs: Any) -> None:
            long = {name for name in names if name.startswith("--")}
            flags.update(long)
            if kwargs.get("help") == argparse.SUPPRESS:
                hidden.update(long)

    class _Recorder:
        def getgroup(self, _name: str) -> _Group:
            return _Group()

    hooks.pytest_addoption(_Recorder())
    keys = columns | {flag[2:].replace("-", "_") for flag in flags}
    assert set(REFUSED_INPUT_KEYS) == keys - {"operator_id", "uut_lot_number"}
    for flag, _env in REFUSED_INPUT_KEYS.values():
        assert flag is None or flag in flags - hidden


@pytest.mark.parametrize(
    ("key", "fix"),
    [
        (
            "uut_serial",
            "use `--uut-serial-number` / `TESTERKIT_UUT_SERIAL_NUMBER` and drop the key",
        ),
        (
            "uut_serial_number",
            "use `--uut-serial-number` / `TESTERKIT_UUT_SERIAL_NUMBER` and drop the key",
        ),
        ("station", "use `--station-definition` and drop the key"),
        ("part", "use `--uut-part-number` / `TESTERKIT_UUT_PART_NUMBER` and drop the key"),
        ("station_hostname", "TesterKit records `station_hostname` itself; drop the key"),
    ],
)
def test_a_refused_key_fails_to_load(tmp_path, key: str, fix: str) -> None:
    path = tmp_path / "testerkit.yaml"
    path.write_text(f"name: p\nrequired_inputs:\n  {key}:\n    message: x\n")
    with pytest.raises(ConfigError) as excinfo:
        load_project(path)
    text = str(excinfo.value)
    assert f"required_inputs.{key}" in text
    assert "is a run value TesterKit sets itself" in text
    assert fix in text


def test_operator_id_and_lot_number_are_allowed(tmp_path) -> None:
    path = tmp_path / "testerkit.yaml"
    path.write_text(
        "name: p\nrequired_inputs:\n  operator_id:\n    message: x\n"
        "  uut_lot_number:\n    message: y\n"
    )
    project = load_project(path)
    assert set(project.required_inputs) == {"operator_id", "uut_lot_number"}


@pytest.mark.parametrize("built", [False, True])
def test_a_limit_on_a_required_input_is_refused(built: bool) -> None:
    """It was accepted and never checked, so 99 passed a limit of 15 to 30 (Y327)."""
    asked = {"message": "Room", "prompt_type": "number", "limit": {"low": 15, "high": 30}}
    prompt = PromptConfig.model_validate(asked) if built else asked
    with pytest.raises(ValidationError, match="asked before the first step") as caught:
        ProjectConfig.model_validate({"name": "p", "required_inputs": {"room_temp": prompt}})
    said = str(caught.value)
    assert "required_inputs.room_temp.limit" in said
    assert "in a step with `prompt:`" in said


def test_the_schema_for_editors_refuses_a_limit_on_a_required_input() -> None:
    check = Draft202012Validator(ProjectConfig.model_json_schema())
    asked = {"message": "Room", "prompt_type": "number", "unit": "degC"}
    for entry, valid in ((asked, True), ("Ready?", True), ({**asked, "limit": {"low": 15}}, False)):
        assert check.is_valid({"name": "p", "required_inputs": {"room_temp": entry}}) is valid
