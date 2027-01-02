"""A file address reaches only the files TesterKit stored: one that leads out reads as not found."""

from __future__ import annotations

import os
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from testerkit.api.app import create_api_router
from testerkit.data.backends.parquet import load_file
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.files import get_filestore
from testerkit.mcp import tools


@pytest.fixture
def outside(tmp_path: Path) -> Path:
    path = tmp_path / "outside.txt"
    path.write_text("not TesterKit's to serve")
    return path


def _leading_to(path: Path, start: Path) -> str:
    return Path(os.path.relpath(path, start)).as_posix()


def test_a_file_store_address_that_leads_out_is_neither_served_nor_deleted(outside: Path) -> None:
    store = get_filestore()
    session = str(uuid4())
    uri = store.write("note", b"kept", session_id=session)
    files = resolve_data_dir() / "files"
    up = _leading_to(outside, files)
    app = FastAPI()
    app.include_router(create_api_router())
    client = TestClient(app)
    # From the root, and from inside a folder that exists.
    inside = files / uri.removeprefix("file://")
    nested = f"{inside.parent.relative_to(files).as_posix()}/{_leading_to(outside, inside.parent)}"
    for address in (up, nested, f"/{up}", up.replace("/", "\\")):
        out = f"file://{address}"
        assert client.get("/api/files/content", params={"uri": out}).status_code == 404, address
        assert store.read(out) is None and store.size(out) is None
        assert store.read_range(out) is None and store.open_input(out) is None
        assert load_file(None, out) == out
        store.delete(out)
        assert outside.exists()
    assert client.get("/api/files/content", params={"uri": uri}).content == b"kept"


def test_an_older_reference_that_leads_out_of_its_folder_is_not_read(
    tmp_path: Path, outside: Path
) -> None:
    parquet = tmp_path / "runs" / "run.parquet"
    folder = parquet.parent / "run_ref"
    folder.mkdir(parents=True)
    (folder / "blob..1.bin").write_bytes(b"kept")
    secret = outside.with_suffix(".bin")
    outside.rename(secret)
    for name in (_leading_to(secret, folder), str(secret), ".."):
        for ref in (f"file://_ref/{name}", f"_ref/{name}"):
            assert load_file(parquet, ref) == ref, ref
    assert load_file(parquet, "file://_ref/blob..1.bin") == b"kept"


def test_reading_a_project_file_stops_at_the_project_folder(tmp_path: Path) -> None:
    project, sibling = tmp_path / "bench", tmp_path / "bench-old"
    for folder in (project, sibling):
        folder.mkdir()
        (folder / "notes.txt").write_text(folder.name)
    read = tools.testerkit_tool(action="read", path="../bench-old/notes.txt", project=str(project))
    assert read["status"] == 422
    assert "bench" in str(
        tools.testerkit_tool(action="read", path="notes.txt", project=str(project))
    )


def test_a_server_works_only_on_the_project_it_serves(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    served, other = tmp_path / "served", tmp_path / "other"
    for folder in (served, other):
        folder.mkdir()
        (folder / "testerkit.yaml").write_text("name: demo\n")
        (folder / "notes.txt").write_text(folder.name)
    monkeypatch.chdir(served)
    app = FastAPI()
    app.include_router(create_api_router())
    client = TestClient(app)
    test = {"content": {"code": "def test_x(): pass\n"}}
    new = {"template": "generic_dmm", "id": "d1"}
    for folder in (other, Path("/")):
        named = {"project": str(folder)}
        for response in (
            client.get("/api/read", params={"path": "notes.txt", **named}),
            client.get("/api/validate", params={"path": "testerkit.yaml", **named}),
            client.post("/api/save/test/test_x", json={**test, **named}),
            client.post("/api/new/instrument", json={**new, **named}),
        ):
            assert response.status_code == 422
            assert "the project it was started in" in response.json()["detail"]
    assert sorted(p.name for p in other.iterdir()) == ["notes.txt", "testerkit.yaml"]
    # Named or left out, the served project works.
    for named in ({}, {"project": str(served)}):
        read = client.get("/api/read", params={"path": "notes.txt", **named})
        assert read.json()["content"] == "served"
    assert client.post("/api/new/instrument", json=new).status_code == 200
    assert (served / "instruments" / "d1.yaml").exists()


@pytest.mark.parametrize("name", ["../../out", "..\\out", "/tmp/out", "C:out"])
def test_a_definition_is_saved_under_a_plain_name_only(tmp_path: Path, name: str) -> None:
    project = tmp_path / "a" / "project"
    project.mkdir(parents=True)
    part = {"name": "x", "characteristics": {}}
    saved = tools.testerkit_tool(
        action="save", type="part", id=name, content=part, project=str(project)
    )
    assert saved["status"] == 422
    assert list(tmp_path.rglob("*.yaml")) == []
