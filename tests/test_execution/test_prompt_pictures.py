"""A prompt's picture (``image:``): checked before the run, kept once per project.

Each test draws bytes of its own, so that its file in the shared project data folder is its
own, and takes that file away at the end.
"""

from __future__ import annotations

import hashlib
import json
import os
import textwrap
import time
import uuid
from collections.abc import Iterator
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb
import pytest
from pydantic import ValidationError

from testerkit.api.models import LaunchRequest
from testerkit.api.runner import _check_pictures
from testerkit.cli.data_cmd import _merge_data_dir, _plan_data_copy, _RunRefs
from testerkit.cli.forward_cmd import _forget_gone_dates
from testerkit.cli.validate import validate_project
from testerkit.config_errors import ConfigError
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.event_store import EventStore
from testerkit.data.files import FileStore, run_file_store
from testerkit.data.files.catalog import ensure_schema, scan_sidecars
from testerkit.data.retention import prune_all
from testerkit.execution.prompt_images import forget_pictures, keep_picture, read_picture
from testerkit.mcp.server import _with_picture
from testerkit.models.names_and_units import reset_project_root, set_project_root
from testerkit.models.project import ProjectConfig
from testerkit.models.test_config import PromptConfig
from testerkit.prompts.core import _saved_path
from testerkit.replication import read_new_file_records
from tests.test_cli.test_forward_live_files import FakeClock, FakeServer, _pusher, _row
from tests.test_execution.inner_run import run_pytest
from tests.test_execution.test_sequence_run import (
    run_sequence,
    write_default_profile,
    write_project,
)

pytest_plugins = ["pytester"]

_PNG = b"\x89PNG\r\n\x1a\n"
_PNG_END = b"\0\0\0\0IEND\xaeB`\x82"


def _picture() -> bytes:
    return _PNG + b"\0\0\0\x10IDAT" + uuid.uuid4().bytes + b"\0\0\0\0" + _PNG_END


def _jpeg(segments: bytes = b"") -> bytes:
    return b"\xff\xd8" + segments + b"\xff\xda\x00\x02" + uuid.uuid4().hex.encode() + b"\xff\xd9"


def _uri(data: bytes) -> str:
    return f"file://_content/{hashlib.sha256(data).hexdigest()}.png"


@pytest.fixture
def picture() -> Iterator[bytes]:
    data = _picture()
    yield data
    FileStore().delete(_uri(data))


def _put_picture(root: Path, data: bytes) -> None:
    (root / "images").mkdir(exist_ok=True)
    (root / "images" / "connect_j3.png").write_bytes(data)


STEPS = """
steps:
  - name: seat
    prompt: {message: Connect J3 as shown, image: images/connect_j3.png}
  - name: look
    test: tests/test_rail.py::test_look
"""

TESTS = textwrap.dedent(
    """
    import pytest

    @pytest.mark.testerkit_prompts(j3={"message": "Look", "image": "images/connect_j3.png"})
    def test_look(prompt):
        prompt("j3")
    """
)


@pytest.mark.parametrize(
    "image", ["/etc/passwd", "C:\\pics\\a.png", "\\\\host\\a.png", "../a.png", "a\\..\\..\\b", ""]
)
def test_a_picture_outside_the_project_is_refused(image: str) -> None:
    with pytest.raises((ValueError, ValidationError), match="image"):
        PromptConfig(message="m", image=image)


def test_two_runs_keep_one_copy_that_a_changed_file_leaves_alone(
    pytester: pytest.Pytester, picture: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TESTERKIT_USE_AUTO_ANSWERS", "1")
    write_project(pytester, STEPS, test_src=TESTS)
    _put_picture(pytester.path, picture)
    sessions = []
    for _ in range(2):
        result, run, _ = run_sequence(pytester, "--sequence", "buck", want=2)
        sessions.append(run.session_id)
    _put_picture(pytester.path, _picture())  # the project's file changes afterwards

    store = EventStore.get_shared()
    for session_id in sessions:
        opened = store.events(session_id=uuid.UUID(session_id), event_type="prompt.opened")
        assert [e["image"] for e in opened] == [_uri(picture)] * 2  # the step and the test
    files = FileStore()
    assert files.read(_uri(picture)) == picture
    name = _uri(picture).rsplit("/", 1)[1]
    assert sorted(p.name for p in (resolve_data_dir() / "files" / "_content").glob(f"{name}*")) == [
        name,
        f"{name}.meta.json",
    ]


LOOK = "  - name: look\n    test: tests/test_rail.py::test_look\n"
FIRST = "  - name: first\n    test: tests/test_rail.py::test_first\n"


@pytest.mark.parametrize(
    "steps",
    [
        STEPS.split("  - name: look")[0],
        "steps:\n" + LOOK,
    ],
    ids=["prompt-step", "marker"],
)
def test_a_missing_picture_stops_before_the_first_step(
    pytester: pytest.Pytester, steps: str
) -> None:
    write_project(
        pytester,
        steps.replace("steps:\n", "steps:\n" + FIRST),
        test_src=TESTS + "\ndef test_first():\n    open('ran', 'w')\n",
    )
    result = run_pytest(pytester, f"--uut-serial-number={uuid.uuid4().hex}")
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    result.stderr.fnmatch_lines(["*there is no picture 'images/connect_j3.png'*"])
    assert not (pytester.path / "ran").exists()

    report = validate_project(pytester.path)
    assert report.failed == 1
    assert "images/connect_j3.png" in "\n".join(report.files[0].errors)


@pytest.mark.parametrize("args", [("-k", "test_first"), ("--collect-only",)])
def test_only_a_test_that_will_run_needs_its_picture(
    pytester: pytest.Pytester, args: tuple[str, ...]
) -> None:
    first = "\ndef test_first():\n    pass\n"
    write_project(pytester, "steps:\n" + LOOK, test_src=TESTS + first)
    result = run_pytest(pytester, *args, f"--uut-serial-number={uuid.uuid4().hex}")
    assert result.ret == pytest.ExitCode.OK


def test_a_picture_renamed_while_the_run_goes_on_is_still_shown(
    pytester: pytest.Pytester, picture: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TESTERKIT_USE_AUTO_ANSWERS", "1")
    renames = """
def test_first():
    import pathlib
    pathlib.Path("images/connect_j3.png").rename("images/moved.png")
"""
    steps = STEPS.replace("steps:\n", "steps:\n" + FIRST)
    write_project(pytester, steps, test_src=TESTS + renames)
    _put_picture(pytester.path, picture)
    _, run, _ = run_sequence(pytester, "--sequence", "buck", want=3)
    opened = EventStore.get_shared().events(
        session_id=uuid.UUID(run.session_id), event_type="prompt.opened"
    )
    assert [e["image"] for e in opened] == [_uri(picture)] * 2


def test_a_picture_only_the_code_names_is_left_out_with_a_warning(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TESTERKIT_USE_AUTO_ANSWERS", "1")
    code = """
from testerkit.models.test_config import PromptConfig
from testerkit.prompts.core import ask

def test_look():
    assert ask(PromptConfig(message="Look", image="images/none.png")) is True
"""
    write_project(pytester, "steps:\n" + LOOK, test_src=code)
    # also with every warning made an error: a run that is going is not ended for a picture
    result, run, _ = run_sequence(pytester, "--sequence", "buck", "-W", "error", want=1)
    result.assert_outcomes(passed=1)
    (opened,) = EventStore.get_shared().events(
        session_id=uuid.UUID(run.session_id), event_type="prompt.opened"
    )
    assert opened["image"] is None
    assert opened["message"] == "Look (The picture images/none.png can't be shown.)"


def test_a_profiles_prompt_needs_its_picture_too(pytester: pytest.Pytester) -> None:
    write_project(pytester, "steps:\n" + LOOK, test_src="def test_look():\n    pass\n")
    write_default_profile(
        pytester,
        """
        steps:
          test_look:
            prompts:
              j3: {message: Look, image: images/none.png}
        """,
    )
    result = run_pytest(pytester, f"--uut-serial-number={uuid.uuid4().hex}")
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    result.stderr.fnmatch_lines(["*there is no picture 'images/none.png'*"])


def test_pictures_go_to_the_files_backend_and_a_site_prints_that_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    other = tmp_path / "elsewhere"
    monkeypatch.setenv("TESTERKIT_FILES_BACKEND", other.as_uri())
    data = _picture()
    uri = run_file_store(resolve_data_dir())._keep_content(data, ".png")
    key = uri.removeprefix("file://")
    try:
        assert (other / key).read_bytes() == data
        assert _saved_path(uri, resolve_data_dir()) == str(other / key)
    finally:
        FileStore().delete(uri)


def test_validate_passes_with_the_picture_and_names_a_missing_one_in_testerkit_yaml(
    tmp_path: Path,
) -> None:
    (tmp_path / "testerkit.yaml").write_text(
        "name: demo\nrequired_inputs:\n  lot_number:\n"
        '    {message: "Lot?", prompt_type: text, image: images/connect_j3.png}\n'
    )
    assert "required_inputs.lot_number.image" in str(validate_project(tmp_path).files[0].errors)
    _put_picture(tmp_path, _picture())
    assert validate_project(tmp_path).failed == 0


def _save_many(data_dir: str, source: str) -> list[str]:
    store = FileStore(_data_dir=Path(data_dir))
    data = Path(source).read_bytes()
    return [store._keep_content(data, ".png") for _ in range(20)]


def test_processes_saving_the_same_bytes_at_once_leave_one_whole_file(tmp_path: Path) -> None:
    data = _PNG + uuid.uuid4().bytes * 200_000 + _PNG_END
    source = tmp_path / "big.png"
    source.write_bytes(data)
    with ProcessPoolExecutor(max_workers=2) as pool:
        jobs = [pool.submit(_save_many, str(tmp_path / "data"), str(source)) for _ in range(2)]
        uris = {uri for job in jobs for uri in job.result()}
    assert uris == {_uri(data)}
    folder = tmp_path / "data" / "files" / "_content"
    name = _uri(data).rsplit("/", 1)[1]
    assert sorted(p.name for p in folder.iterdir()) == [name, f"{name}.meta.json"]
    assert (folder / name).read_bytes() == data


def test_a_damaged_copy_is_written_again_and_a_newer_record_is_left(tmp_path: Path) -> None:
    data = _picture()
    store = FileStore(_data_dir=tmp_path / "data")
    blob = tmp_path / "data" / "files" / store._keep_content(data, ".png").removeprefix("file://")
    record = blob.with_name(f"{blob.name}.meta.json")
    blob.write_bytes(b"x" * len(data))  # damaged, at the same length
    record.write_bytes(b'{"mime": ')
    store._keep_content(data, ".png")
    assert blob.read_bytes() == data
    assert json.loads(record.read_text())["mime"] == "image/png"

    newer = '{"schema_version": "99.0", "something_new": 1}'
    record.write_text(newer)
    store._keep_content(data, ".png")
    assert record.read_text() == newer


def test_the_ending_comes_from_the_content_so_one_picture_is_one_file(tmp_path: Path) -> None:
    store = FileStore(_data_dir=tmp_path / "data")
    jpeg = _jpeg()
    for name in ("a.jpg", "b.JPEG", "c.png"):
        (tmp_path / name).write_bytes(jpeg)
    token = set_project_root(tmp_path)
    try:
        uris = {keep_picture(name, store) for name in ("a.jpg", "b.JPEG", "c.png")}
    finally:
        reset_project_root(token)
        forget_pictures()
    assert uris == {f"file://_content/{hashlib.sha256(jpeg).hexdigest()}.jpg"}


@pytest.mark.parametrize("data", [_picture(), _jpeg()], ids=["png", "jpg"])
def test_bytes_after_the_end_of_a_picture_are_accepted(tmp_path: Path, data: bytes) -> None:
    (tmp_path / "a.png").write_bytes(data + b"\0" * 9)
    assert read_picture("a.png", tmp_path)[0] == data + b"\0" * 9


@pytest.mark.parametrize(
    ("name", "data", "said"),
    [
        (".env", b"TOKEN=secret", "is not a PNG, JPEG, GIF or WebP picture"),
        ("page.png", b"<html><script></script></html>", "is not a PNG"),
        ("photo.heic", b"\0\0\0\x18ftypheic", "is not a PNG"),
        ("scan.tiff", b"II*\0", "is not a PNG"),
        ("shot.bmp", b"BM6\0", "is not a PNG"),
        ("empty.png", b"", "is empty"),
        ("cut.png", _picture()[:-1], "is cut off"),
        # the end's name inside the data is not the end
        ("inside.png", _PNG + b"\0\0\0\x20IDAT" + _PNG_END, "is cut off"),
        ("cut.jpg", _jpeg()[:-2], "is cut off"),
        # the end marker of the small picture inside a camera's header is not the end
        ("thumb.jpg", _jpeg(b"\xff\xe1\x00\x06\xff\xd8\xff\xd9")[:-2], "is cut off"),
    ],
    ids=str.split("env html heic tiff bmp empty cut-png inside-png cut-jpg thumbnail"),
)
def test_an_unusable_picture_is_refused(tmp_path: Path, name: str, data: bytes, said: str) -> None:
    (tmp_path / name).write_bytes(data)
    with pytest.raises(ConfigError, match=said) as refused:
        read_picture(name, tmp_path)
    assert name in str(refused.value) and "PNG, JPEG, GIF" in str(refused.value)

    project = ProjectConfig.model_validate(
        {"name": "demo", "required_inputs": {"lot": {"message": "Lot?", "image": name}}}
    )
    with pytest.raises(ConfigError, match=said):
        _check_pictures(LaunchRequest(), project, tmp_path)


def test_a_launch_refuses_an_unusable_inline_picture(tmp_path: Path) -> None:
    body = {"steps": [{"name": "look", "prompt": {"message": "Look", "image": "none.png"}}]}
    request = LaunchRequest.model_validate({"inline_sequence": body})
    with pytest.raises(ConfigError, match="inline_sequence.steps.look.prompt.image"):
        _check_pictures(request, ProjectConfig(name="demo"), tmp_path)


def _saved(data_dir: Path) -> tuple[str, Path]:
    uri = FileStore(_data_dir=data_dir)._keep_content(_picture(), ".png")
    return uri, data_dir / "files" / uri.removeprefix("file://")


def test_prune_leaves_the_content_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "testerkit.yaml").write_text("name: demo\ndata_dir: data\n")
    monkeypatch.chdir(tmp_path)
    _, blob = _saved(tmp_path / "data")
    old = (datetime.now(UTC) - timedelta(days=400)).date().isoformat()
    stale = tmp_path / "data" / "files" / old / "s" / "x.bin"
    stale.parent.mkdir(parents=True)
    stale.write_bytes(b"x")

    for exts in (None, frozenset({"png"})):
        removed = prune_all(tmp_path / "data", "0d", data_types=("files",), exts=exts)
        assert blob not in removed["files"]
    assert not stale.exists()
    assert blob.exists() and blob.with_name(f"{blob.name}.meta.json").exists()


def test_prune_removes_what_a_killed_save_left(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "testerkit.yaml").write_text("name: demo\ndata_dir: data\n")
    monkeypatch.chdir(tmp_path)
    _, blob = _saved(tmp_path / "data")
    part = blob.with_name(f"{blob.stem}.part-0123abcd{blob.suffix}")
    fresh = blob.with_name(f"{blob.stem}.part-9999abcd{blob.suffix}")
    for file in (part, fresh):
        file.write_bytes(b"cut")
    day_ago = time.time() - 2 * 86_400
    os.utime(part, (day_ago, day_ago))

    removed = prune_all(tmp_path / "data", "90d", data_types=("files",))
    assert removed["files"] == [part]
    assert not part.exists() and fresh.exists() and blob.exists()


def test_promote_keeps_it_when_only_a_skipped_run_names_it(tmp_path: Path) -> None:
    uri, blob = _saved(tmp_path / "src")
    skipped = _RunRefs(channels=set(), files={uri.removeprefix("file://")}, sessions=set())
    plan = _plan_data_copy(tmp_path / "src", tmp_path / "global", [skipped], [])
    assert blob.name in {c.src.name for c in plan}


def test_the_live_files_sender_leaves_it_to_the_upload() -> None:
    server = FakeServer()
    pusher = _pusher(server, FakeClock())
    pusher.on_catalog_row(_row(uri="file://_content/abc.png", session=None))
    assert pusher.tick() is None
    assert server.pushes == []


def test_promote_import_and_upload_carry_the_file(tmp_path: Path) -> None:
    uri, blob = _saved(tmp_path / "src")
    wanted = {blob.name, f"{blob.name}.meta.json"}

    plan = _plan_data_copy(tmp_path / "src", tmp_path / "global", [], [])
    assert wanted <= {c.src.name for c in plan}

    _merge_data_dir(tmp_path / "src", tmp_path / "dst")
    assert (tmp_path / "dst" / "files" / "_content" / blob.name).read_bytes() == blob.read_bytes()

    files = tmp_path / "src" / "files"
    # Read by every pass, also one that reads no date folder.
    (record,) = read_new_file_records(files, set(), folders=[])
    assert (record.uri, record.session_id) == (uri, None)
    assert read_new_file_records(files, {uri}) == []


def test_the_upload_does_not_forget_that_it_sent_the_file(tmp_path: Path) -> None:
    # It is in no date folder, which is what the sent list is thinned by.
    sent = {"file://_content/abc.png", "file://2000-01-01/s/gone.bin"}
    (tmp_path / "files").mkdir()
    kept, _ = _forget_gone_dates(tmp_path / "files", tmp_path / "cursor.json", sent)
    assert kept == {"file://_content/abc.png"}


def test_the_files_catalog_reads_it_with_no_session(tmp_path: Path) -> None:
    uri, _ = _saved(tmp_path / "data")
    conn = duckdb.connect(":memory:")
    ensure_schema(conn)
    for _ in range(2):  # the second scan has a watermark and still looks, and adds nothing
        scan_sidecars(conn, tmp_path / "data" / "files")
        assert conn.execute("SELECT uri, session_id, mime FROM file_catalog").fetchall() == [
            (uri, None, "image/png")
        ]


def test_an_assistant_is_told_a_picture_is_too_big(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "testerkit.mcp.server.prompt_picture_bytes",
        lambda *_: _picture() + bytes(1_000_001),
    )
    answer: Any = _with_picture({"id": "1"}, "file://_content/x.png", None)
    assert [c.type for c in answer.content] == ["text", "text"]
    assert "file://_content/x.png is too big" in answer.content[1].text


def test_an_assistant_gets_the_picture_as_image_content(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("testerkit.mcp.server.prompt_picture_bytes", lambda *_: _picture())
    answer: Any = _with_picture({"id": "1", "image": "file://_content/x.png"}, "u", None)
    assert [c.type for c in answer.content] == ["text", "image"]
    assert answer.content[1].mimeType == "image/png"


@pytest.mark.parametrize(
    "data", [None, b"plain words", _PNG + b"cut"], ids=["gone", "other", "cut"]
)
def test_an_assistant_is_told_a_picture_cannot_be_shown(
    monkeypatch: pytest.MonkeyPatch, data: bytes | None
) -> None:
    monkeypatch.setattr("testerkit.mcp.server.prompt_picture_bytes", lambda *_: data)
    answer: Any = _with_picture({"id": "1"}, "file://_content/x.png", None)
    assert [c.type for c in answer.content] == ["text", "text"]
    assert "file://_content/x.png can't be shown" in answer.content[1].text


def test_camera_bytes_after_the_end_of_a_jpeg_are_allowed(tmp_path: Path) -> None:
    (tmp_path / "shot.jpg").write_bytes(_jpeg(b"\xff\xe1\x00\x04ab") + bytes(64) + b"more")
    assert read_picture("shot.jpg", tmp_path)[1] == ".jpg"


def test_a_nul_in_the_path_is_a_config_error(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="image"):
        read_picture("images/a\0.png", tmp_path)


def test_a_files_store_that_cannot_be_written_is_a_usage_error(
    pytester: pytest.Pytester, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = tmp_path / "not_a_folder"
    store.write_text("")
    monkeypatch.setenv("TESTERKIT_FILES_BACKEND", store.as_uri())
    write_project(pytester, STEPS, test_src=TESTS)
    _put_picture(pytester.path, _picture())
    result = run_pytest(pytester, f"--uut-serial-number={uuid.uuid4().hex}")
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    result.stderr.fnmatch_lines([f"*cannot be saved in {store}*"])
    assert "INTERNALERROR" not in result.stdout.str()

    (pytester.path / "testerkit.yaml").write_text(
        "name: demo\nrequired_inputs:\n  lot:\n"
        '    {message: "Lot?", prompt_type: text, image: images/connect_j3.png}\n'
    )
    result = run_pytest(pytester, f"--uut-serial-number={uuid.uuid4().hex}")
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    result.stderr.fnmatch_lines([f"*cannot be saved in {store}*"])


def test_prune_leaves_a_recording_that_goes_on_and_takes_old_part_files_by_age(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "testerkit.yaml").write_text("name: demo\ndata_dir: data\n")
    monkeypatch.chdir(tmp_path)
    day_ago = time.time() - 2 * 86_400
    parts = []
    for day in (datetime.now(UTC) - timedelta(days=n) for n in (2, 400)):
        part = tmp_path / "data" / "files" / day.date().isoformat() / "s" / "x.part-0123abcd.tdms"
        part.parent.mkdir(parents=True)
        part.write_bytes(b"recorded so far")
        os.utime(part, (day_ago, day_ago))
        parts.append(part)

    removed = prune_all(tmp_path / "data", "90d", data_types=("files",))
    assert removed["files"] == [parts[1]]
    assert parts[0].exists()
