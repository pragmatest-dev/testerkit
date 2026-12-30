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

    result = pytester.runpytest("--station-definition=bench")

    output = result.stdout.str() + result.stderr.str()
    assert result.ret != pytest.ExitCode.OK
    assert "dmm_a" in output and "dmm_b" in output
    assert "resource_name or serial_number" in output


def test_mocked_roles_of_one_definition_are_fine(pytester: pytest.Pytester) -> None:
    _project(pytester, _STATION)

    result = pytester.runpytest("--station-definition=bench", "--mock-instruments")

    assert result.ret == pytest.ExitCode.OK


def test_a_mismatch_at_one_role_closes_the_roles_connected_before_it(
    pytester: pytest.Pytester,
) -> None:
    """The fixture never reaches its teardown on a stop, so it closes what it opened."""
    pytester.makepyfile(
        closing_drivers="""
        from pathlib import Path

        class Good:
            manufacturer = "Acme"
            model = "M1"
            serial = "SN1"

            def __init__(self, resource_name=""):
                pass

            def disconnect(self):
                Path("good_closed").write_text("yes")

        class Wrong(Good):
            model = "OTHER"
        """
    )
    _project(
        pytester,
        textwrap.dedent(
            """
            instruments:
              dmm_a:
                definition: acme_m1
                driver: closing_drivers.Good
                resource_name: A
              dmm_b:
                definition: acme_m1
                driver: closing_drivers.Wrong
                resource_name: B
            """
        ),
    )

    result = pytester.runpytest("--station-definition=bench")

    assert result.ret != pytest.ExitCode.OK
    assert (pytester.path / "good_closed").exists()


def test_unpinned_duplicates_error_even_when_no_test_asks_for_instruments(
    pytester: pytest.Pytester,
) -> None:
    _project(pytester, _STATION)
    pytester.makepyfile(test_ids="def test_unrelated():\n    assert True\n")

    result = pytester.runpytest("--station-definition=bench")

    assert result.ret != pytest.ExitCode.OK
    assert "resource_name or serial_number" in result.stdout.str() + result.stderr.str()
