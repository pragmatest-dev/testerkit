"""Session start refuses roles it cannot tell apart; a ConfigError is never swallowed (L5-3)."""

from __future__ import annotations

import textwrap

import pytest

pytest_plugins = ["pytester"]

_INI = textwrap.dedent(
    """
    [pytest]
    addopts = -p no:testerkit -p testerkit.pytest_plugin
    asyncio_default_fixture_loop_scope = function
    """
)

_TEST = "def test_uses_instruments(instruments):\n    assert instruments is not None\n"

_STATION = textwrap.dedent(
    """
    instruments:
      dmm_a:
        definition: acme_m1
        driver: acme.drivers.M1
      dmm_b:
        definition: acme_m1
        driver: acme.drivers.M1
    """
)


def _project(pytester: pytest.Pytester, station: str) -> None:
    pytester.makeini(_INI)
    pytester.makepyfile(test_ids=_TEST)
    (pytester.path / "testerkit.yaml").write_text("name: demo\n")
    (pytester.path / "instruments").mkdir()
    (pytester.path / "instruments" / "acme_m1.yaml").write_text(
        "manufacturer: Acme\nmodel: M1\ntype: dmm\n"
    )
    (pytester.path / "stations").mkdir()
    (pytester.path / "stations" / "bench.yaml").write_text(station)


def test_two_unpinned_roles_of_one_definition_error_at_session_start(
    pytester: pytest.Pytester,
) -> None:
    _project(pytester, _STATION)

    result = pytester.runpytest("--station=bench")

    output = result.stdout.str()
    assert result.ret != pytest.ExitCode.OK
    assert "dmm_a" in output and "dmm_b" in output
    assert "resource_name or serial_number" in output


def test_mocked_roles_of_one_definition_are_fine(pytester: pytest.Pytester) -> None:
    _project(pytester, _STATION)

    result = pytester.runpytest("--station=bench", "--mock-instruments")

    assert result.ret == pytest.ExitCode.OK
