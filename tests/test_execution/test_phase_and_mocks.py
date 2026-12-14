"""``test_phase`` data-stamp resolution under dirty git / mocks.

One name across CLI flag, profile facet, and data column. The resolver
demotes the **data stamp** to ``"development"`` when a run can't
produce trustworthy data (dirty git or active mocks); profile
selection reads the unmodified CLI value.
"""

from __future__ import annotations

from typing import cast
from unittest.mock import patch

import pytest

from testerkit.execution.profiles import decide_test_phase, resolve_test_phase
from testerkit.pytest_plugin.helpers import current_test_phase

pytest_plugins = ["pytester"]


class TestResolveTestPhase:
    def test_clean_git_no_mocks_honors_requested_phase(self) -> None:
        with patch("testerkit.execution._git.is_git_clean", return_value=True):
            assert resolve_test_phase("production") == "production"

    def test_dirty_git_demotes_regardless_of_request(self) -> None:
        with patch("testerkit.execution._git.is_git_clean", return_value=False):
            assert resolve_test_phase("production") == "development"
            assert resolve_test_phase("validation") == "development"
            assert resolve_test_phase("characterization") == "development"

    def test_mocks_active_demotes_regardless_of_request(self) -> None:
        """Mocks active → stamp = development, even on a clean repo."""
        with patch("testerkit.execution._git.is_git_clean", return_value=True):
            assert resolve_test_phase("production", mocks_active=True) == "development"
            assert resolve_test_phase("validation", mocks_active=True) == "development"

    def test_dirty_git_plus_mocks_still_demotes(self) -> None:
        """Either dirty git OR mocks is sufficient for demotion."""
        with patch("testerkit.execution._git.is_git_clean", return_value=False):
            assert resolve_test_phase("production", mocks_active=True) == "development"

    def test_none_requested_defaults_to_development(self) -> None:
        with patch("testerkit.execution._git.is_git_clean", return_value=True):
            assert resolve_test_phase(None) == "development"

    def test_mocks_active_still_records_the_dirty_tree_reason(self) -> None:
        """Every reason is decided once, so the printed line and the stamp cannot differ."""
        with patch("testerkit.execution._git.is_git_clean", return_value=False):
            decision = decide_test_phase("production", mocks_active=True)
        assert decision.reasons == ["mock instruments are on", "the working tree is not committed"]


class TestInlineMocksDemote:
    def test_inline_mocks_demote_with_their_reason(self) -> None:
        with patch("testerkit.execution._git.is_git_clean", return_value=True):
            decision = decide_test_phase("production", inline_mocks=True)
        assert (decision.phase, decision.reasons) == ("development", ["inline mocks"])

    def test_no_inline_mocks_no_demotion(self) -> None:
        with patch("testerkit.execution._git.is_git_clean", return_value=True):
            assert decide_test_phase("production", inline_mocks=False).phase == "production"

    @pytest.mark.parametrize(
        ("body", "is_profile"),
        [
            ({"mocks": [{"target": "a.b"}], "steps": []}, False),
            ({"steps": [{"name": "s", "test": "t.py::t", "mocks": [{"target": "a.b"}]}]}, False),
            ({"steps": {"s": {"mocks": [{"target": "a.b"}]}}}, True),
        ],
    )
    def test_the_plugin_stamps_it_from_the_inline_file(
        self, body: dict, is_profile: bool, tmp_path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from testerkit.execution.inline import INLINE_PROFILE_ENV, INLINE_SEQUENCE_ENV
        from testerkit.pytest_plugin.helpers import current_phase_decision
        from testerkit.store import dump_yaml

        path = tmp_path / "inline.yaml"
        path.write_text(dump_yaml(body))
        monkeypatch.setenv(INLINE_PROFILE_ENV if is_profile else INLINE_SEQUENCE_ENV, str(path))
        monkeypatch.delenv("TESTERKIT_AUTO_CONFIRM", raising=False)
        monkeypatch.delenv("TESTERKIT_TEST_PHASE", raising=False)
        config = cast("pytest.Config", _PhaseConfig())
        with patch("testerkit.execution._git.is_git_clean", return_value=True):
            decision = current_phase_decision(config)
        assert (decision.phase, decision.reasons) == ("development", ["inline mocks"])


class _PhaseConfig:
    """Config stand-in for ``current_test_phase``: a stash and ``--test-phase production``."""

    def __init__(self) -> None:
        self.stash = pytest.Stash()

    def getoption(self, name: str, default: object = None) -> object:
        return {"--test-phase": "production", "mock_instruments": False}.get(name, default)


class TestStampedPhaseResolvedOnce:
    def test_a_later_change_of_the_git_state_does_not_change_the_phase(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("TESTERKIT_AUTO_CONFIRM", raising=False)
        monkeypatch.delenv("TESTERKIT_TEST_PHASE", raising=False)
        config = cast("pytest.Config", _PhaseConfig())
        with patch("testerkit.execution._git.is_git_clean", return_value=True):
            assert current_test_phase(config) == "production"
        with patch("testerkit.execution._git.is_git_clean", return_value=False):
            assert current_test_phase(config) == "production"


class TestMockInstrumentsNoUsageError:
    """The UsageError that blocked --mock-instruments in non-dev phases is gone.

    Mocks now compose with any phase: the profile selects on the raw
    CLI value (production markers/limits apply), the stamp is demoted
    to development, dashboards filter the row out.
    """

    def test_helper_returns_true_when_cli_flag_set(self) -> None:
        from types import SimpleNamespace
        from typing import cast

        from testerkit.pytest_plugin.helpers import mocks_active as _mocks_active

        config = cast(
            "pytest.Config",
            SimpleNamespace(getoption=lambda _name, default=None: True),
        )
        assert _mocks_active(config) is True

    def test_helper_returns_false_when_no_mock_flag_set(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """``--no-mock-instruments`` overrides env var and YAML default."""
        from types import SimpleNamespace
        from typing import cast

        from testerkit.pytest_plugin.helpers import mocks_active as _mocks_active

        monkeypatch.setenv("TESTERKIT_MOCK_INSTRUMENTS", "1")  # env says yes
        config = cast(
            "pytest.Config",
            SimpleNamespace(getoption=lambda _name, default=None: False),
        )
        assert _mocks_active(config) is False  # CLI explicit False wins

    def test_helper_returns_true_when_env_var_set(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from types import SimpleNamespace
        from typing import cast

        from testerkit.pytest_plugin.helpers import mocks_active as _mocks_active

        monkeypatch.setenv("TESTERKIT_MOCK_INSTRUMENTS", "1")
        # CLI flag unset (None) → env wins
        config = cast(
            "pytest.Config",
            SimpleNamespace(getoption=lambda _name, default=None: default),
        )
        assert _mocks_active(config) is True

    def test_helper_returns_false_by_default(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from types import SimpleNamespace
        from typing import cast

        from testerkit.pytest_plugin.helpers import mocks_active as _mocks_active

        monkeypatch.delenv("TESTERKIT_MOCK_INSTRUMENTS", raising=False)
        # CLI flag unset, env unset → falls through to project YAML (False by default).
        config = cast(
            "pytest.Config",
            SimpleNamespace(getoption=lambda _name, default=None: default),
        )
        assert _mocks_active(config) is False

    def test_no_longer_references_usage_error(self) -> None:
        """Sanity check: the fixture source doesn't still call UsageError."""
        import inspect

        from testerkit.pytest_plugin import mock_instruments
        from testerkit.pytest_plugin.helpers import mocks_active as _mocks_active

        fixture_src = inspect.getsource(mock_instruments)
        helper_src = inspect.getsource(_mocks_active)
        assert "UsageError" not in fixture_src
        assert "UsageError" not in helper_src
        assert "get_sequence_test_phase" not in fixture_src


class TestMethodMocksWarning:
    """``--test-phase=production`` + active method mocks → UserWarning at session start.

    Mocks are split-intent: legitimate for fault injection (OVP/OCP),
    suspicious for accidental-leftover. The warning surfaces them so
    operators can decide whether to scrub via a profile with
    ``mocks: []``.
    """

    def test_warns_on_method_mocks_in_production(
        self, pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import textwrap
        from unittest.mock import patch

        # The suite runs with the auto-confirm switch on, which demotes every run to development.
        monkeypatch.delenv("TESTERKIT_AUTO_CONFIRM", raising=False)

        pytester.makeini(
            textwrap.dedent(
                """
                [pytest]
                addopts = -p no:testerkit -p testerkit.pytest_plugin
                asyncio_default_fixture_loop_scope = function
                filterwarnings =
                    default
                """
            )
        )
        pytester.makeconftest(
            textwrap.dedent(
                """
                import pytest

                class _Dmm:
                    def measure_dc_voltage(self):
                        return 999.0

                @pytest.fixture
                def dmm():
                    return _Dmm()
                """
            )
        )
        pytester.makepyfile(
            test_seq=textwrap.dedent(
                """
                import pytest

                class TestSeq:
                    @pytest.mark.testerkit_mocks(
                        [{"target": "dmm.measure_dc_voltage", "return_value": 4.5}]
                    )
                    def test_ovp(self, dmm):
                        assert dmm.measure_dc_voltage() == 4.5
                """
            )
        )
        with patch("testerkit.execution._git.is_git_clean", return_value=True):
            result = pytester.runpytest("-v", "--test-phase=production", "--uut-serial=SN1")
        result.assert_outcomes(passed=1)
        result.stdout.fnmatch_lines(["*Method mocks active in test_phase='production'*"])

    def test_silent_in_development(self, pytester: pytest.Pytester) -> None:
        """Development phase suppresses the warning — mocks are expected there."""
        import textwrap

        pytester.makeini(
            textwrap.dedent(
                """
                [pytest]
                addopts = -p no:testerkit -p testerkit.pytest_plugin
                asyncio_default_fixture_loop_scope = function
                filterwarnings =
                    default
                """
            )
        )
        pytester.makeconftest(
            textwrap.dedent(
                """
                import pytest

                class _Dmm:
                    def measure_dc_voltage(self):
                        return 999.0

                @pytest.fixture
                def dmm():
                    return _Dmm()
                """
            )
        )
        pytester.makepyfile(
            test_seq=textwrap.dedent(
                """
                import pytest

                class TestSeq:
                    @pytest.mark.testerkit_mocks(
                        [{"target": "dmm.measure_dc_voltage", "return_value": 4.5}]
                    )
                    def test_ovp(self, dmm):
                        assert dmm.measure_dc_voltage() == 4.5
                """
            )
        )
        result = pytester.runpytest("-v", "--test-phase=development")
        result.assert_outcomes(passed=1)
        assert "Method mocks active" not in result.stdout.str()
