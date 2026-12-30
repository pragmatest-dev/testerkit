"""Each site has its own serial (#117)."""

from __future__ import annotations

import pytest

from testerkit.execution.sites import ResolvedSite
from testerkit.execution.uut_provider import CLIUUTProvider, UUTProviderError
from tests.test_execution.inner_run import run_pytest
from tests.test_execution.test_sequence_run import INI

pytest_plugins = ["pytester"]


def _sites() -> list[ResolvedSite]:
    return [
        ResolvedSite(site_index=i, site_name=name, connections={}, instrument_roles=set())
        for i, name in enumerate(["left", "right"])
    ]


@pytest.mark.parametrize("given", ["A-1,A-1", "left=A-1,right=A-1", "1=A-1,0=A-1"])
def test_one_serial_for_two_sites_is_refused_naming_both(given: str) -> None:
    with pytest.raises(UUTProviderError, match="sites left and right are both given"):
        CLIUUTProvider.parse_serials(given, _sites())


def test_sites_without_a_serial_are_not_one_unit() -> None:
    assert CLIUUTProvider.parse_serials("left=,right=", _sites()) == {0: "", 1: ""}


def test_a_serial_given_twice_stops_the_run_before_any_site(pytester: pytest.Pytester) -> None:
    pytester.makeini(INI)
    (pytester.path / "testerkit.yaml").write_text("name: serials\n")
    (pytester.path / "fixtures").mkdir()
    (pytester.path / "fixtures" / "two.yaml").write_text(
        "sites:\n  - {name: left}\n  - {name: right}\n"
    )
    pytester.makepyfile(test_a="def test_ok(): pass\n")

    result = run_pytest(pytester, "--fixture-definition=two", "--uut-serial-numbers=A-1,A-1")

    assert result.ret == pytest.ExitCode.USAGE_ERROR
    assert "sites left and right are both given the serial 'A-1'" in "\n".join(result.errlines)
