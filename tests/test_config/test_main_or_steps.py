"""``main:`` and ``steps:`` name the same list of a sequence (Y259)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import jsonschema
import pytest
from click.testing import CliRunner
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from testerkit.api.app import create_api_router
from testerkit.api.models import LaunchRequest
from testerkit.cli.root import main as cli
from testerkit.config_errors import ConfigError
from testerkit.execution.sequence import check_requires
from testerkit.mcp import tools as mcp_tools
from testerkit.models.config_problem import config_error_from_validation
from testerkit.models.sequence import SequenceConfig
from testerkit.store import load_sequence, save_sequence

_BOTH = "`main:` and `steps:` are the same list; put all steps under one of them"
_STEP = {"name": "rail", "test": "t.py::t"}
_FILE = """\
# bench flow
setup:
  - {name: power, test: t.py::power}
{word}:
  # the rail
  - name: rail
    test: t.py::t   # measure
"""


def _file(root: Path, word: str) -> Path:
    path = root / "sequences" / "flow.yaml"
    path.parent.mkdir(exist_ok=True)
    path.write_text(_FILE.replace("{word}", word))
    return path


def test_both_words_load_alike_and_results_call_the_list_main(tmp_path: Path) -> None:
    loaded = {word: load_sequence(_file(tmp_path, word)) for word in ("main", "steps")}
    main, steps = ([s.model_dump() for s in loaded[w].main] for w in ("main", "steps"))
    assert main == steps
    for word, sequence in loaded.items():
        assert [s for s, _, _ in sequence.listed_steps()] == ["setup", "main"]
        assert sequence.section_of("rail") == "main"
        assert word in sequence.model_dump(exclude_defaults=True)
        request = LaunchRequest.model_validate(
            {"uut_serial_number": "SN", "inline_sequence": {word: [_STEP]}}
        )
        assert request.inline_sequence is not None
        assert [s.name for s in request.inline_sequence.main] == ["rail"]


@pytest.mark.parametrize("word", ["main", "steps"])
def test_an_error_names_the_field_with_the_word_used(word: str) -> None:
    def error(step: dict[str, Any]) -> str:
        with pytest.raises(ValidationError) as caught:
            SequenceConfig.model_validate({"id": "s", word: [step]})
        return str(config_error_from_validation(caught.value, Path("s.yaml")))

    unit = {"limits": {"v": {"units": {"param": "u"}}}}
    assert f"{word}.rail.limits.v.units" in error(_STEP | unit)
    assert f"{word}.rail.prompt.message" in error({"name": "rail", "prompt": {"message": "{x}"}})
    needs = _STEP | {"requires": ["rail"]}
    sequence = SequenceConfig.model_validate({"id": "s", word: [needs]})
    with pytest.raises(ConfigError, match=f"{word}\\.rail\\.requires"):
        check_requires(sequence, Path("s.yaml"))


def test_both_words_are_refused_at_every_entry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    content: dict[str, Any] = {"main": [_STEP], "steps": [_STEP]}
    monkeypatch.chdir(tmp_path)
    path = _file(tmp_path, "main")
    path.write_text(path.read_text() + "steps: []\n")
    with pytest.raises(ConfigError) as load:
        load_sequence(path)
    assert str(path) in str(load.value) and _BOTH in str(load.value)

    validated = CliRunner().invoke(cli, ["validate", str(path)])
    assert validated.exit_code == 1 and _BOTH in " ".join(validated.output.split())

    app = FastAPI()
    app.include_router(create_api_router())
    http = TestClient(app).post(
        "/api/save/sequence/new", json={"content": content, "project": str(tmp_path)}
    )
    assert http.status_code == 422 and _BOTH in str(http.json())
    mcp = mcp_tools.testerkit_tool(
        action="save", type="sequence", id="new", content=content, project=str(tmp_path)
    )
    assert _BOTH in str(mcp)
    with pytest.raises(ValueError, match=_BOTH):
        LaunchRequest.model_validate({"uut_serial_number": "SN", "inline_sequence": content})

    schema = SequenceConfig.model_json_schema()
    jsonschema.validate({"main": [_STEP]}, schema)
    jsonschema.validate({"steps": [_STEP]}, schema)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(content, schema)


@pytest.mark.parametrize(("word", "other"), [("main", "steps"), ("steps", "main")])
def test_a_save_keeps_the_word_and_comments_of_the_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, word: str, other: str
) -> None:
    monkeypatch.chdir(tmp_path)
    path = _file(tmp_path, word)
    before = path.read_text()
    content = load_sequence(path).model_dump(exclude_defaults=True)
    content[other] = content.pop(word)
    content[other][0]["description"] = "Rail"
    saved = SequenceConfig.model_validate(content | {"id": "flow"})
    save_sequence(saved, project_root=tmp_path)
    text = path.read_text()
    assert f"{word}:\n  # the rail" in text and "# measure" in text and f"{other}:" not in text

    path.write_text(before)

    def mcp(**call: Any) -> dict:
        return mcp_tools.testerkit_tool(type="sequence", id="flow", project=str(tmp_path), **call)

    got = mcp(action="get")
    assert word in got and other not in got
    steps = [_STEP | {"description": "Rail"}]
    result = mcp(action="save", content={other: steps}, version=got["version"])
    assert result["success"], result
    text = path.read_text()
    assert f"{word}:\n" in text and "description: Rail" in text and f"{other}:" not in text
