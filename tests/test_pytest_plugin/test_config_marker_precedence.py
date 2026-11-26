"""Config TesterKit markers (sidecar, profile) beat the code's decorators.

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
    result = pytester.runpytest("--collect-only", "-s", *args)
    assert result.ret == 0, result.stdout.str() + result.stderr.str()
    line = next(ln for ln in result.stdout.lines if ln.startswith("REPORT "))
    return json.loads(line.removeprefix("REPORT "))


def _indented(entry: str, by: int) -> str:
    return textwrap.indent(entry, " " * by)


def _assert_config_wins(report: dict) -> None:
    assert report["retry"]["max_retries"] == 3
    assert report["connections"] == ["cfg_conn"]
    assert report["characteristics"] == ["cfg_char"]
    # last-wins readers: config marker is still last
    assert report["prompts"] == ["p_cfg"]
    assert report["mocks"] == "cfg.attr"


def test_sidecar_beats_decorators(pytester: pytest.Pytester) -> None:
    (pytester.path / "test_seq.yaml").write_text(
        "tests:\n  test_x:\n" + _indented(_CONFIG_ENTRY, 4)
    )
    _assert_config_wins(_report(pytester))


def test_profile_beats_decorators(pytester: pytest.Pytester) -> None:
    (pytester.path / "testerkit.yaml").write_text("name: demo\n")
    (pytester.path / "profiles").mkdir()
    (pytester.path / "profiles" / "p.yaml").write_text(_CONFIG_ENTRY)
    _assert_config_wins(_report(pytester, "--test-profile=p"))


def test_profile_beats_sidecar(pytester: pytest.Pytester) -> None:
    (pytester.path / "test_seq.yaml").write_text(
        "tests:\n  test_x:\n"
        + _indented(
            "retry: {max_retries: 2}\nconnections: [side_conn]\ncharacteristics: [side_char]\n", 4
        )
    )
    (pytester.path / "testerkit.yaml").write_text("name: demo\n")
    (pytester.path / "profiles").mkdir()
    (pytester.path / "profiles" / "p.yaml").write_text(_CONFIG_ENTRY)
    _assert_config_wins(_report(pytester, "--test-profile=p"))


def test_decorator_applies_without_config(pytester: pytest.Pytester) -> None:
    report = _report(pytester)
    assert report["retry"]["max_retries"] == 1
    assert report["connections"] == ["code_conn"]
    assert report["characteristics"] == ["code_char"]
    assert report["prompts"] == ["p_code"]
    assert report["mocks"] == "code.attr"


def test_limits_keep_last_wins(pytester: pytest.Pytester) -> None:
    """Sidecar limit overrides the decorator's, as before: 7 fails the sidecar's high of 5."""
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
    (pytester.path / "test_seq.yaml").write_text(
        "tests:\n  test_x:\n    limits:\n      m: {low: 0, high: 5}\n"
    )
    pytester.runpytest().assert_outcomes(failed=1)


def test_sidecar_config_usefixtures_is_a_load_error(pytester: pytest.Pytester) -> None:
    pytester.makeini(_INI)
    pytester.makepyfile(test_seq=_TEST_FILE)
    (pytester.path / "test_seq.yaml").write_text(
        "tests:\n  test_x:\n    runner:\n      markers:\n        - usefixtures: [dmm]\n"
    )
    result = pytester.runpytest("--collect-only")
    assert result.ret != 0
    assert "usefixtures` can't be added from config" in result.stdout.str() + result.stderr.str()


def test_sidecar_other_config_marks_still_load(pytester: pytest.Pytester) -> None:
    pytester.makeini(_INI)
    pytester.makepyfile(test_seq=_TEST_FILE)
    (pytester.path / "test_seq.yaml").write_text(
        "tests:\n  test_x:\n    runner:\n      markers:\n        - skip: no bench\n"
    )
    result = pytester.runpytest("--collect-only", "-p", "no:cacheprovider")
    assert result.ret == 0


def test_sidecar_limit_with_bad_one_sided_comparator_is_a_config_error(
    pytester: pytest.Pytester,
) -> None:
    pytester.makeini(_INI)
    pytester.makepyfile(test_seq=_TEST_FILE)
    (pytester.path / "test_seq.yaml").write_text(
        "tests:\n  test_x:\n    limits:\n      m: {low: 1, comparator: LT}\n"
    )
    result = pytester.runpytest("--collect-only")
    output = result.stdout.str() + result.stderr.str()
    assert result.ret != 0
    assert "comparator LT uses only 'high'" in output
    assert "test_seq.yaml" in output
