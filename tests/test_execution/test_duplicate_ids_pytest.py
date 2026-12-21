"""A duplicate definition id fails a pytest session start, for every kind (Y172).

Two files with one id must stop the session with the same error ``validate`` and the
list APIs give, whether or not the run selects that definition.
"""

from __future__ import annotations

import textwrap

import pytest

from tests.test_execution.inner_run import run_pytest

pytest_plugins = ["pytester"]

_INI = textwrap.dedent(
    """
    [pytest]
    addopts = -p no:testerkit -p testerkit.pytest_plugin
    """
)

_STATION = "name: bench\n"
_PART = "name: widget\ncharacteristics: {}\n"
_FIXTURE = "name: jig\n"
_SEQUENCE = "steps:\n  - {name: one, test: test_ok.py::test_ok}\n"
_PROFILE = "description: x\n"
_INSTRUMENT = "manufacturer: Acme\nmodel: M1\nname: dmm\ntype: dmm\n"

# kind folder, id, file text, the kind word in the error
_KINDS = [
    ("stations", "bench", _STATION, "station"),
    ("parts", "widget", _PART, "part"),
    ("fixtures", "jig", _FIXTURE, "fixture"),
    ("sequences", "seq", _SEQUENCE, "sequence"),
    ("profiles", "prof", _PROFILE, "profile"),
    ("instruments", "dmm", _INSTRUMENT, "instrument"),
]


@pytest.mark.parametrize(("folder", "entity_id", "text", "word"), _KINDS)
def test_two_files_with_one_id_fail_the_session_start(
    pytester: pytest.Pytester, folder: str, entity_id: str, text: str, word: str
) -> None:
    pytester.makeini(_INI)
    pytester.makepyfile(test_ok="def test_ok():\n    pass\n")
    (pytester.path / "testerkit.yaml").write_text("name: demo\n")
    for rel in (f"{folder}/{entity_id}.yaml", f"{folder}/sub/{entity_id}.yaml"):
        path = pytester.path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    result = run_pytest(pytester)

    assert result.ret == 4
    output = result.stderr.str() + result.stdout.str()
    assert f"{entity_id!r}" in output
    assert "defined in" in output or "declared in" in output
    assert "INTERNALERROR" not in output
    assert word in output
