"""Whether mock instruments are on, however they were switched (CLI, environment, project)."""

from __future__ import annotations

import pytest


class TestMocksActive:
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
