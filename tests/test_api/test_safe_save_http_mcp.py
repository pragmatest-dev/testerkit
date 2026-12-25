"""The HTTP and MCP save change what they are sent, and only that (Y256)."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import pytest
from click.testing import CliRunner
from fastapi import FastAPI
from fastapi.testclient import TestClient

from testerkit.api.app import create_api_router
from testerkit.cli.root import main
from testerkit.config_errors import ConfigError
from testerkit.mcp import tools as mcp_tools
from testerkit.models.station import StationDefinition
from testerkit.store import load_profile, load_station, save_station

_FAMILY = """\
instruments:
  psu: {type: psu, mock: true}
  dmm: {type: dmm, mock: true}
"""

_BENCH = """\
# the bench by the door
manufacturer: Acme
model: B1
revision: A
base: family
location: lab   # second floor
description: shared
"""


def test_save_keeps_what_it_is_not_sent_and_refuses_a_stale_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "stations").mkdir()
    (tmp_path / "stations" / "family.yaml").write_text(_FAMILY)
    path = tmp_path / "stations" / "bench.yaml"
    path.write_text(_BENCH)
    monkeypatch.chdir(tmp_path)
    app = FastAPI()
    app.include_router(create_api_router())
    client = TestClient(app)

    def http(content: dict, **request: Any):
        body = {"content": content, "project": str(tmp_path), **request}
        return client.post("/api/save/station/bench", json=body)

    def mcp(**call: Any) -> dict:
        return mcp_tools.testerkit_tool(type="station", id="bench", project=str(tmp_path), **call)

    version = client.get("/api/stations/bench").json()["version"]
    assert mcp(action="get")["version"] == version

    content = {"location": "annex", "description": None}
    unread = http(content)
    assert unread.status_code == 422
    assert "version" in unread.json()["detail"]

    preview = http(content, preview=True).json()
    assert preview == mcp(action="save", content=content, preview=True)
    assert "+location: annex   # second floor" in preview["diff"]
    assert (preview["version"], path.read_text()) == (version, _BENCH)

    saved = http(content, version=version).json()
    expected = _BENCH.replace("location: lab", "location: annex").replace(
        "description: shared\n", ""
    )
    assert path.read_text() == expected  # the base's roles stay inherited
    assert saved["diff"] == preview["diff"]
    assert saved["version"] == client.get("/api/stations/bench").json()["version"] != version

    stale = http({"location": "roof"}, version=version)
    assert stale.status_code == 409
    assert "Read the file again" in stale.json()["detail"]
    assert mcp(action="save", content={"location": "roof"}, version=version) == stale.json()
    assert path.read_text() == expected

    # null removes an inherited role; a role left out stays inherited.
    mcp(action="save", content={"instruments": {"dmm": None}}, version=saved["version"])
    assert path.read_text() == expected + "instruments:\n  dmm: null\n"


def test_what_get_returns_for_every_example_saves_unchanged(tmp_path: Path) -> None:
    examples = tmp_path / "examples"
    shutil.copytree(
        Path(__file__).parents[2] / "examples",
        examples,
        ignore=shutil.ignore_patterns("data", ".venv", "__pycache__"),
    )
    saved = 0
    for path in sorted(examples.rglob("*.yaml")):
        kind = path.parent.name.removesuffix("s")
        if kind not in ("station", "part", "sequence", "fixture", "instrument", "asset", "profile"):
            continue
        call: dict = {"type": kind, "id": path.stem, "project": str(path.parents[1])}
        body = mcp_tools.testerkit_tool(action="get", **call)
        result = mcp_tools.testerkit_tool(
            action="save", content=body, version=body["version"], **call
        )
        assert result.get("diff") == "", (path, result)
        saved += 1
    assert saved > 20


def test_get_can_be_sent_back_and_null_is_content_where_the_file_means_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    files = {
        "stations/bench.yaml": "instruments:\n  dmm: {type: dmm, mock: true}\n",
        "sequences/seq.yaml": "steps:\n  - name: a\n    test: t.py::test_a\n",
        "profiles/prod.yaml": "sequence: seq\ndescription: line   # why\n",
        "parts/p1.yaml": "description: a part\n",
        "fixtures/f1.yaml": "description: a fixture\n",
        "instruments/d1.yaml": "manufacturer: Acme\nmodel: M1\ntype: dmm\n",
        "assets/a1.yaml": "instrument: d1\nserial_number: S1\n",
    }
    for name, text in files.items():
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).write_text(text)
    monkeypatch.chdir(tmp_path)
    app = FastAPI()
    app.include_router(create_api_router())
    client = TestClient(app)

    def mcp(kind: str, entity_id: str, **call: Any) -> dict:
        return mcp_tools.testerkit_tool(type=kind, id=entity_id, project=str(tmp_path), **call)

    for name, text in files.items():
        folder, entity_id = name.removesuffix(".yaml").split("/")
        kind = folder.removesuffix("s")
        body = client.get(f"/api/{folder}/{entity_id}").json()
        assert "version" in body, (kind, body)
        assert mcp(kind, entity_id, action="get") == body
        saved = mcp(kind, entity_id, action="save", content=body, version=body["version"])
        assert (saved.get("diff"), (tmp_path / name).read_text()) == ("", text), saved
        other = mcp(kind, entity_id, action="save", content={"id": "other"}, preview=True)
        assert other["status"] == 422
        rows = client.get(f"/api/{folder}").json()
        assert [row["version"] for row in rows[folder]] == [body["version"]], folder

    def save(kind: str, entity_id: str, content: dict) -> str:
        path = tmp_path / f"{kind}s" / f"{entity_id}.yaml"
        version = mcp(kind, entity_id, action="get")["version"] if path.exists() else None
        result = mcp(kind, entity_id, action="save", content=content, version=version)
        assert result.get("success"), result
        return path.read_text()

    # An instrument got by type answers with the id and version of the file found.
    by_type = client.get("/api/instruments/dmm").json()
    assert by_type == mcp("instrument", "dmm", action="get")
    assert by_type == client.get("/api/instruments/d1").json() and by_type["version"]

    # null is written where it is an entry of a map whose values may be null.
    switched_off = {"sequence": "seq", "steps": {"a": {"limits": {"v": None}}}}
    save("profile", "new", switched_off)
    save("profile", "prod", {"steps": {"a": {"limits": {"v": None}}}})
    for profile in ("new", "prod"):
        limits = load_profile(tmp_path / "profiles" / f"{profile}.yaml").steps["a"].limits
        assert limits == {"v": None}, profile
        assert "v: null" in (tmp_path / "profiles" / f"{profile}.yaml").read_text(), profile
    assert "# why" in (tmp_path / "profiles" / "prod.yaml").read_text()
    role = {"instruments": {"dmm": {"mock_config": {"c": None}}}}
    save("station", "bench", role)
    new_role = {"type": "dmm", "mock": True, "mock_config": {"c": None}}
    new_station = {"instruments": {"dmm": new_role}}
    save("station", "other", new_station)
    for station in ("bench", "other"):
        held = load_station(tmp_path / "stations" / f"{station}.yaml").instruments["dmm"]
        assert held.mock_config == {"c": None}, station
    # ... and anywhere else it removes.
    assert "description" not in save("profile", "prod", {"description": None})

    # A left-out field stays when the content holds the id.
    assert "a part" in save("part", "p1", {"id": "p1", "revision": "B"})

    # An id that is not a plain file name is refused before anything is read or written.
    before = sorted(tmp_path.rglob("*"))
    for kind in ("station", "part", "sequence", "fixture", "instrument", "profile", "asset"):
        for bad in ("_draft", ".hidden", "line1/b", "../../escape", "a..b"):
            refused = mcp(kind, bad, action="save", content={"description": "x"})
            assert refused["status"] == 422 and "usable id" in refused["detail"], refused
    assert sorted(tmp_path.rglob("*")) == before

    # A save that found no file does not edit one that appears before it writes.
    real = mcp_tools._current_content
    theirs = "location: theirs\ndescription: kept\n"
    late = tmp_path / "stations" / "late.yaml"

    def appear(*args: Any) -> Any:
        late.write_text(theirs)
        return real(*args)

    mine = {"content": {"location": "mine"}, "project": str(tmp_path)}
    for send in (
        lambda: mcp("station", "late", action="save", content=mine["content"]),
        lambda: client.post("/api/save/station/late", json=mine).json(),
    ):
        with monkeypatch.context() as patched:
            patched.setattr(mcp_tools, "_current_content", appear)
            refused = send()
        assert refused["status"] == 409, refused
        assert late.read_text() == theirs
        late.unlink()

    # A file that cannot be decoded is named, as any file that does not load is.
    latin = tmp_path / "stations" / "latin.yaml"
    latin.write_bytes(b"location: caf\xe9\n")
    got = client.get("/api/stations/latin")
    assert got.status_code == 422 and got.json()["problems"][0]["file"] == str(latin)
    assert mcp("station", "latin", action="get") == got.json()
    refused = mcp("station", "latin", action="save", content={"location": "x"}, preview=True)
    assert refused["status"] == 422 and "latin.yaml" in refused["detail"], refused
    with pytest.raises(ConfigError, match="latin.yaml"):
        save_station(StationDefinition(id="latin"))
    for command in (["station", "setup"], ["fixture", "setup", "latin"]):
        (tmp_path / "fixtures" / "latin.yaml").write_bytes(b"description: \xe9\n")
        monkeypatch.setattr("testerkit.cli.station.scan", lambda *a, **k: [("R", None)])
        run = CliRunner().invoke(main, command, input="latin\n")
        assert run.exit_code == 1 and "latin.yaml" in run.output, (command, run.output)
    latin.unlink()
    (tmp_path / "fixtures" / "latin.yaml").unlink()

    # A refusal does not claim the file does not load.
    path = tmp_path / "stations" / "bench.yaml"
    path.chmod(0o444)
    version = mcp("station", "bench", action="get")["version"]
    refused = mcp("station", "bench", action="save", content={"location": "x"}, version=version)
    assert "read-only" in refused["detail"] and "did not load" not in refused["title"]


def test_a_save_keeps_the_nulls_that_clear_an_inherited_setting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    files = {
        "sequences/seq.yaml": "on_fail: null\nsteps:\n  - name: a\n    test: t.py::test_a\n"
        "    timeout_seconds: null\n",
        "profiles/prod.yaml": "sequence: seq\ntimeout_seconds: null\n"
        "steps:\n  a: {on_error: null}\n",
    }
    for name, text in files.items():
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).write_text(text)
    monkeypatch.chdir(tmp_path)
    app = FastAPI()
    app.include_router(create_api_router())
    client = TestClient(app)

    def mcp(kind: str, entity_id: str, **call: Any) -> dict:
        return mcp_tools.testerkit_tool(type=kind, id=entity_id, project=str(tmp_path), **call)

    for name, text in files.items():
        folder, entity_id = name.removesuffix(".yaml").split("/")
        kind = folder.removesuffix("s")
        body = client.get(f"/api/{folder}/{entity_id}").json()
        saved = mcp(kind, entity_id, action="save", content=body, version=body["version"])
        assert (saved.get("diff"), (tmp_path / name).read_text()) == ("", text), saved

        version = mcp(kind, entity_id, action="get")["version"]
        edit = {"content": {"description": "line"}, "version": version}
        assert client.post(f"/api/save/{kind}/{entity_id}", json=edit).json().get("success")
        kept = (tmp_path / name).read_text()
        assert kept.count("null") == text.count("null"), kept

    new = {"sequence": "seq", "on_fail": None, "steps": {"a": {"timeout_seconds": None}}}
    assert mcp("profile", "new", action="save", content=new).get("success")
    written = (tmp_path / "profiles" / "new.yaml").read_text()
    assert "on_fail: null" in written and "timeout_seconds: null" in written
