"""Config TesterKit markers (profile) beat the code's decorators.

``retry``, ``connections`` and ``characteristics`` are read first-marker-wins, so
the config value must come first. ``limits``, ``prompts`` and ``mocks`` are read
last-wins and keep their current result: config last.
"""

from __future__ import annotations

import json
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

# Reports, per test, the marker each reader sees: the first marker for the
# first-wins readers, the last marker in own_markers for the last-wins readers.
_CONFTEST = textwrap.dedent(
    """
    import json

    def pytest_collection_finish(session):
        item = session.items[0]
        first = lambda name: next(iter(item.iter_markers(name)))
        last = lambda name: [m for m in item.own_markers if m.name == name][-1]
        mock_entry = last("testerkit_mocks").args[0][0]
        report = {
            "retry": dict(first("testerkit_retry").kwargs),
            "connections": list(first("testerkit_connections").args[0]),
            "characteristics": list(first("testerkit_characteristics").args[0]),
            "prompts": sorted(last("testerkit_prompts").kwargs),
            "mocks": mock_entry["target"] if isinstance(mock_entry, dict) else mock_entry.target,
        }
        print("REPORT " + json.dumps(report))
    """
)

_TEST_FILE = textwrap.dedent(
    """
    import pytest

    @pytest.mark.testerkit_retry(max_retries=1)
    @pytest.mark.testerkit_connections(["code_conn"])
    @pytest.mark.testerkit_characteristics(["code_char"])
    @pytest.mark.testerkit_prompts(p_code={"message": "code"})
    @pytest.mark.testerkit_mocks([{"target": "code.attr"}])
    def test_x():
        pass
    """
)

_CONFIG_ENTRY = textwrap.dedent(
    """\
    steps:
      test_x:
        retry: {max_retries: 3}
        connections: [cfg_conn]
        characteristics: [cfg_char]
        prompts: {p_cfg: {message: cfg}}
        mocks: [{target: cfg.attr}]
    """
)


def _report(pytester: pytest.Pytester, *args: str) -> dict:
    pytester.makeini(_INI)
    pytester.makeconftest(_CONFTEST)
    pytester.makepyfile(test_seq=_TEST_FILE)
    # A subprocess: the marker report is read off a real stdout, and the run shares no
    # plugin or ContextVar state with the suite's own session.
    result = pytester.runpytest_subprocess("--collect-only", "-s", *args)
    output = result.stdout.str() + result.stderr.str()
    assert result.ret == 0, output
    line = next((ln for ln in result.stdout.lines if ln.startswith("REPORT ")), None)
    assert line is not None, output
    return json.loads(line.removeprefix("REPORT "))


def _assert_config_wins(report: dict) -> None:
    assert report["retry"]["max_retries"] == 3
    assert report["connections"] == ["cfg_conn"]
    assert report["characteristics"] == ["cfg_char"]
    # last-wins readers: config marker is still last
    assert report["prompts"] == ["p_cfg"]
    assert report["mocks"] == "cfg.attr"


def _profile(pytester: pytest.Pytester, text: str) -> None:
    (pytester.path / "testerkit.yaml").write_text("name: demo\n")
    (pytester.path / "profiles").mkdir()
    (pytester.path / "profiles" / "p.yaml").write_text(text)


def test_profile_beats_decorators(pytester: pytest.Pytester) -> None:
    _profile(pytester, _CONFIG_ENTRY)
    _assert_config_wins(_report(pytester, "--test-profile=p"))


def test_decorator_applies_without_config(pytester: pytest.Pytester) -> None:
    report = _report(pytester)
    assert report["retry"]["max_retries"] == 1
    assert report["connections"] == ["code_conn"]
    assert report["characteristics"] == ["code_char"]
    assert report["prompts"] == ["p_code"]
    assert report["mocks"] == "code.attr"


def test_limits_keep_last_wins(pytester: pytest.Pytester) -> None:
    """A profile limit overrides the decorator's: 7 fails the profile's high of 5."""
    pytester.makeini(_INI)
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            import pytest

            @pytest.mark.testerkit_limits(m={"low": 0, "high": 10})
            def test_x(verify):
                verify("m", 7)
            """
        )
    )
    _profile(pytester, "steps:\n  test_x:\n    limits:\n      m: {low: 0, high: 5}\n")
    pytester.runpytest_subprocess("--test-profile=p").assert_outcomes(failed=1)


def test_profile_config_usefixtures_is_a_load_error(pytester: pytest.Pytester) -> None:
    pytester.makeini(_INI)
    pytester.makepyfile(test_seq=_TEST_FILE)
    _profile(
        pytester,
        "steps:\n  test_x:\n    marks:\n      - usefixtures: [dmm]\n",
    )
    result = pytester.runpytest_subprocess("--collect-only", "--test-profile=p")
    assert result.ret != 0
    assert "usefixtures` can't be added from config" in result.stdout.str() + result.stderr.str()


def test_profile_other_config_marks_still_load(pytester: pytest.Pytester) -> None:
    pytester.makeini(_INI)
    pytester.makepyfile(test_seq=_TEST_FILE)
    _profile(pytester, "steps:\n  test_x:\n    marks:\n      - skipif: 'True'\n")
    result = pytester.runpytest_subprocess(
        "--collect-only", "-p", "no:cacheprovider", "--test-profile=p"
    )
    assert result.ret == 0


def test_profile_marks_skip_points_to_the_skip_key(pytester: pytest.Pytester) -> None:
    pytester.makeini(_INI)
    pytester.makepyfile(test_seq=_TEST_FILE)
    _profile(pytester, "steps:\n  test_x:\n    marks:\n      - skip: no bench\n")
    result = pytester.runpytest_subprocess("--collect-only", "--test-profile=p")
    assert result.ret != 0
    assert "use the `skip:` key" in result.stdout.str() + result.stderr.str()


def test_profile_limit_with_bad_one_sided_comparator_is_a_config_error(
    pytester: pytest.Pytester,
) -> None:
    pytester.makeini(_INI)
    pytester.makepyfile(test_seq=_TEST_FILE)
    _profile(pytester, "steps:\n  test_x:\n    limits:\n      m: {low: 1, comparator: LT}\n")
    result = pytester.runpytest_subprocess("--collect-only", "--test-profile=p")
    output = result.stdout.str() + result.stderr.str()
    assert result.ret != 0
    assert "comparator LT uses only 'high'" in output
    assert "p.yaml" in output


_RETRY_CODE = """
import pytest

@pytest.mark.testerkit_retry(max_retries=3)
class TestRail:
    @pytest.mark.flaky(reruns=1)
    def test_x(self):
        assert False
"""


def test_between_code_markers_the_closest_retry_stays_the_method_flaky(
    pytester: pytest.Pytester,
) -> None:
    pytester.makeini(_INI)
    pytester.makepyfile(test_rail=_RETRY_CODE)
    result = pytester.runpytest_subprocess()
    assert result.parseoutcomes() == {"failed": 1, "rerun": 1}


def test_a_profile_retry_beats_code_retry_and_flaky_in_a_plain_run(
    pytester: pytest.Pytester,
) -> None:
    pytester.makeini(_INI)
    pytester.makepyfile(test_rail=_RETRY_CODE)
    _profile(pytester, "steps:\n  TestRail/test_x:\n    retry: {max_retries: 2}\n")
    result = pytester.runpytest_subprocess("--test-profile=p")
    assert result.parseoutcomes() == {"failed": 1, "rerun": 2}
