"""A ``ConfigError`` raised while pytest starts prints as a usage error (exit 4).

Without this the error shows as an ``INTERNALERROR`` traceback; pytest prints only
its own ``UsageError`` cleanly. Each case checks the file or field, the ``Fix:``
line, and that no traceback is shown.
"""

from __future__ import annotations

import socket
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

_TEST = "def test_ok():\n    pass\n"


def _assert_clean_usage_error(result: pytest.RunResult) -> str:
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    output = result.stdout.str() + result.stderr.str()
    assert "Traceback" not in output
    assert "INTERNALERROR" not in output
    assert "Fix:" in output
    return output


def test_profile_with_addopts_is_a_usage_error(pytester: pytest.Pytester) -> None:
    pytester.makeini(_INI)
    pytester.makepyfile(test_ok=_TEST)
    (pytester.path / "testerkit.yaml").write_text("name: demo\n")
    (pytester.path / "profiles").mkdir()
    (pytester.path / "profiles" / "bad.yaml").write_text(
        textwrap.dedent(
            """
            runner:
              addopts: ["-x"]
            """
        )
    )

    result = pytester.runpytest("--test-profile=bad")

    output = _assert_clean_usage_error(result)
    assert "addopts" in output


def test_duplicate_key_in_project_file_is_a_usage_error(pytester: pytest.Pytester) -> None:
    pytester.makeini(_INI)
    pytester.makepyfile(test_ok=_TEST)
    (pytester.path / "testerkit.yaml").write_text("name: demo\nname: again\n")

    result = pytester.runpytest()

    output = _assert_clean_usage_error(result)
    assert "testerkit.yaml" in output
    assert "duplicate key" in output


def test_broken_profile_file_is_a_usage_error(pytester: pytest.Pytester) -> None:
    pytester.makeini(_INI)
    pytester.makepyfile(test_ok=_TEST)
    (pytester.path / "testerkit.yaml").write_text("name: demo\n")
    (pytester.path / "profiles").mkdir()
    (pytester.path / "profiles" / "broken.yaml").write_text("description: one\ndescription: two\n")

    result = pytester.runpytest()

    output = _assert_clean_usage_error(result)
    assert "broken.yaml" in output


def _assert_names_file_and_field(result: pytest.RunResult, file_name: str, field: str) -> None:
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    output = result.stdout.str() + result.stderr.str()
    assert "Traceback" not in output
    assert "INTERNALERROR" not in output
    assert file_name in output
    assert field in output


def test_schema_error_in_profile_file_is_a_usage_error(pytester: pytest.Pytester) -> None:
    pytester.makeini(_INI)
    pytester.makepyfile(test_ok=_TEST)
    (pytester.path / "testerkit.yaml").write_text("name: demo\n")
    (pytester.path / "profiles").mkdir()
    (pytester.path / "profiles" / "prod.yaml").write_text("test_phase: production\nbogus_key: 1\n")

    _assert_names_file_and_field(pytester.runpytest(), "prod.yaml", "bogus_key")


def test_schema_error_in_project_file_is_a_usage_error(pytester: pytest.Pytester) -> None:
    pytester.makeini(_INI)
    pytester.makepyfile(test_ok=_TEST)
    (pytester.path / "testerkit.yaml").write_text("name: demo\nbogus_key: 1\n")

    _assert_names_file_and_field(pytester.runpytest(), "testerkit.yaml", "bogus_key")


def test_duplicate_key_station_file_is_not_skipped(pytester: pytest.Pytester) -> None:
    pytester.makeini(_INI)
    pytester.makepyfile(test_ok=_TEST)
    (pytester.path / "stations").mkdir()
    (pytester.path / "stations" / "bench.yaml").write_text(
        f"name: a\nname: b\nhostname: {socket.gethostname()}\n"
    )

    result = pytester.runpytest()

    output = _assert_clean_usage_error(result)
    assert "bench.yaml" in output
    assert "duplicate key" in output


def test_yaml_syntax_error_in_project_file_is_a_usage_error(pytester: pytest.Pytester) -> None:
    pytester.makeini(_INI)
    pytester.makepyfile(test_ok=_TEST)
    (pytester.path / "testerkit.yaml").write_text("name: [unclosed\n")

    result = pytester.runpytest()

    assert result.ret == pytest.ExitCode.USAGE_ERROR
    output = result.stdout.str() + result.stderr.str()
    assert "Traceback" not in output
    assert "INTERNALERROR" not in output
    assert "testerkit.yaml" in output


def test_yaml_syntax_error_in_profile_file_is_a_usage_error(pytester: pytest.Pytester) -> None:
    pytester.makeini(_INI)
    pytester.makepyfile(test_ok=_TEST)
    (pytester.path / "testerkit.yaml").write_text("name: demo\n")
    (pytester.path / "profiles").mkdir()
    (pytester.path / "profiles" / "broken.yaml").write_text("description: [unclosed\n")

    result = pytester.runpytest()

    assert result.ret == pytest.ExitCode.USAGE_ERROR
    output = result.stdout.str() + result.stderr.str()
    assert "Traceback" not in output
    assert "INTERNALERROR" not in output
    assert "broken.yaml" in output


def _station_project(pytester: pytest.Pytester, extra_yaml: str = "") -> None:
    pytester.makeini(_INI)
    pytester.makepyfile(test_ok="def test_a():\n    pass\n\n\ndef test_b():\n    pass\n")
    (pytester.path / "testerkit.yaml").write_text("name: demo\n" + extra_yaml)
    (pytester.path / "stations").mkdir()
    (pytester.path / "stations" / "starter.yaml").write_text("name: Starter\n")


def test_default_station_naming_no_file_is_a_usage_error(pytester: pytest.Pytester) -> None:
    _station_project(pytester, "default_station: startr\n")

    result = pytester.runpytest()

    output = _assert_clean_usage_error(result)
    assert "startr" in output
    assert "starter" in output


def test_station_flag_naming_no_file_is_a_usage_error(pytester: pytest.Pytester) -> None:
    _station_project(pytester)

    result = pytester.runpytest("--station-definition=nope")

    output = _assert_clean_usage_error(result)
    assert "nope" in output
    assert "starter" in output


def test_fixture_stations_mismatch_stops_the_run_once(pytester: pytest.Pytester) -> None:
    _station_project(pytester)
    (pytester.path / "fixtures").mkdir()
    (pytester.path / "fixtures" / "fix.yaml").write_text("parts: [prod]\nstations: [nope]\n")

    result = pytester.runpytest("--fixture-definition=fix")

    output = _assert_clean_usage_error(result)
    assert "lists station `nope`, but no station definition has that id" in output
    assert output.count("lists station `nope`") == 1


_SITE = "  - name: {name}\n    connections: {{}}\n"


def test_multi_site_fixture_stations_mismatch_stops_the_run(pytester: pytest.Pytester) -> None:
    _station_project(pytester)
    (pytester.path / "fixtures").mkdir()
    (pytester.path / "fixtures" / "fix.yaml").write_text(
        "parts: [prod]\nstations: [nope]\nsites:\n"
        + _SITE.format(name="l")
        + _SITE.format(name="r")
    )

    result = pytester.runpytest("--fixture-definition=fix", "--site=0")

    output = _assert_clean_usage_error(result)
    assert "lists station `nope`, but no station definition has that id" in output


def test_station_chain_is_read_from_the_station_files_own_project(
    pytester: pytest.Pytester,
) -> None:
    _station_project(pytester)
    (pytester.path / "profiles").mkdir()
    (pytester.path / "profiles" / "p.yaml").write_text("stations: [family]\n")
    other = pytester.path / "other" / "stations"
    other.mkdir(parents=True)
    (other / "family.yaml").write_text("name: Family\n")
    (other / "mid.yaml").write_text("name: Mid\nbase: family\n")
    (other / "leaf.yaml").write_text("name: Leaf\nbase: mid\n")

    result = pytester.runpytest(f"--station-definition={other / 'leaf.yaml'}", "--test-profile=p")

    assert result.ret == pytest.ExitCode.OK, result.stdout.str()
