"""Coverage for ``required_inputs`` resolution and ``default_profile``.

The resolver runs at session start and walks every declared input
through CLI flag → env var → ``testerkit.prompts.ask`` (in that order),
fail-fast on missing values. ``default_profile`` + ``--no-test-profile``
control disambiguation when profiles are declared.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from testerkit.execution._state import get_session_inputs, set_session_inputs
from testerkit.execution.profiles import (
    ProfileError,
    fill_operator,
    install_session_inputs,
    required_input_key_to_cli_flag,
    required_input_key_to_env_var,
    required_input_stages,
    resolve_default_profile,
    resolve_required_inputs,
)
from testerkit.models.project import ProfileConfig, ProjectConfig
from testerkit.models.test_config import PromptConfig
from testerkit.prompts import set_prompt_handler


class _StubConfig:
    """Minimal pytest config stand-in exposing ``getoption``."""

    def __init__(self, options: dict[str, str | None] | None = None) -> None:
        self._opts = options or {}

    def getoption(self, name: str, default: object = None) -> object:
        return self._opts.get(name, default)


# ---------------------------------------------------------------------------
# key → flag / env helpers
# ---------------------------------------------------------------------------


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
    assert resolve_required_inputs(project, config) == {"lot_number": "from_flag"}


def test_env_var_wins_when_no_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TESTERKIT_LOT_NUMBER", "L42")
    project = ProjectConfig(
        name="p",
        required_inputs={"lot_number": PromptConfig(message="lot?", prompt_type="text")},
    )
    config = _StubConfig({})
    assert resolve_required_inputs(project, config) == {"lot_number": "L42"}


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
        assert resolve_required_inputs(project, config) == {"wafer_id": "W17"}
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
    with pytest.raises(ProfileError, match="lot_number"):
        resolve_required_inputs(project, config)


def test_empty_prompt_value_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TESTERKIT_LOT_NUMBER", raising=False)
    set_prompt_handler(lambda cfg: "")
    try:
        project = ProjectConfig(
            name="p",
            required_inputs={"lot_number": PromptConfig(message="lot?", prompt_type="text")},
        )
        config = _StubConfig({})
        with pytest.raises(ProfileError, match="lot_number"):
            resolve_required_inputs(project, config)
    finally:
        set_prompt_handler(None)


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
        assert inputs == {"operator_id": "badge-7"}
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


def test_the_operator_flag_wins_and_the_input_is_not_asked() -> None:
    def refuse(cfg: object) -> str:
        raise AssertionError("must not ask")

    set_prompt_handler(refuse)
    try:
        project = ProjectConfig(name="p", required_inputs={"operator_id": _text("Who?")})
        config = _OptionConfig({"--operator": "flagged"})
        config.option.operator = "flagged"
        assert install_session_inputs(project, config, phase="production") == {
            "operator_id": "flagged"
        }
        assert config.option.operator == "flagged"
    finally:
        set_prompt_handler(None)
        set_session_inputs({})


def test_the_lot_flag_wins_and_the_input_is_not_asked() -> None:
    project = ProjectConfig(name="p", required_inputs={"uut_lot_number": _text("Lot?")})
    config = _OptionConfig({"--uut-lot-number": "L1"})
    assert resolve_required_inputs(project, config) == {"uut_lot_number": "L1"}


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
