"""``testerkit forward`` and a configured ``files.backend``: nothing is passed over for good.

No daemon, no network: the files are written to a tmp folder and the HTTP posts are replaced.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pyarrow.fs as pafs
import pytest
from click.testing import CliRunner, Result

from testerkit.cli import forward_cmd
from testerkit.client import TesterKitClient
from testerkit.data.data_dir import events_folder
from testerkit.data.files import _backend
from testerkit.data.files.store import FileStore


@pytest.fixture
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A data folder whose files are kept in ``tmp_path/share``."""
    monkeypatch.setenv("TESTERKIT_FILES_BACKEND", (tmp_path / "share").as_uri())
    monkeypatch.setattr(_backend, "resolve_data_dir", lambda: tmp_path / "data")
    return tmp_path / "data"


def _write(data: Path, name: str, *, days_ago: int = 0) -> str:
    place = _backend.files_place(data / "files")
    uri = FileStore(_data_dir=data, backend_uri=place).write(name, b"x", session_id=str(uuid4()))
    if not days_ago:
        return uri
    _scheme, key = uri.split("//")
    day, session, filename = key.split("/")
    then = (datetime.now(UTC).date() - timedelta(days=days_ago)).isoformat()
    folder = Path(place.removeprefix("file://")) / then / session
    folder.mkdir(parents=True)
    for suffix in ("", ".meta.json"):
        (folder.parent.parent / day / session / f"{filename}{suffix}").rename(
            folder / f"{filename}{suffix}"
        )
    return f"file://{then}/{session}/{filename}"


def _forward(
    data: Path, monkeypatch: pytest.MonkeyPatch, *options: str
) -> tuple[list[str], Result]:
    posted: list[str] = []

    def _post_file(url, token, record, *, timeout):
        posted.append(record.uri)
        return {}

    def _post_run(url, token, artifact, *, timeout):
        posted.append(artifact.run_id)
        return {"disposition": "accepted"}

    monkeypatch.setattr(forward_cmd, "_post_file_blob", _post_file)
    monkeypatch.setattr(forward_cmd, "_post_run_parquet", _post_run)
    result = CliRunner().invoke(
        forward_cmd.forward,
        ["--once", "--url", "http://x", "--token", "t", "--data-dir", str(data), *options],
    )
    return posted, result


def _marks(data: Path) -> Path:
    return events_folder(data) / "_forward_watermarks.json"


def test_files_saved_under_0_7_are_uploaded(data: Path, monkeypatch) -> None:
    """0.7 searched only the local folder and marked the files as read up to today."""
    old = _write(data, "old", days_ago=30)
    _marks(data).parent.mkdir(parents=True)
    _marks(data).write_text(json.dumps({"files": datetime.now(UTC).date().isoformat()}))

    posted, result = _forward(data, monkeypatch)
    assert (posted, result.exit_code) == ([old], 0), result.output


def test_a_share_that_is_gone_is_an_error_and_moves_no_mark(data: Path, monkeypatch) -> None:
    first = _write(data, "first")
    assert _forward(data, monkeypatch)[0] == [first]
    before = _marks(data).read_text()
    share = data.parent / "share"
    share.rename(data.parent / "unmounted")
    run = TesterKitClient(data_dir=data).start_run(uut_serial_number="SN", station_definition="st")
    run_id = str(run.finish().run_id)

    posted, result = _forward(data, monkeypatch)

    assert result.exit_code != 0
    assert "files.backend is not there" in result.output and str(share) in result.output
    assert posted == [run_id]  # the runs go all the same
    assert (
        json.loads(_marks(data).read_text())["stored_files"] == json.loads(before)["stored_files"]
    )


def test_a_new_place_works_and_an_empty_one_moves_no_mark(data: Path, monkeypatch) -> None:
    posted, result = _forward(data, monkeypatch)  # nothing was saved: no folder yet
    assert (posted, result.exit_code) == ([], 0), result.output
    (data.parent / "share").mkdir()  # an empty mount point
    assert _forward(data, monkeypatch)[1].exit_code == 0
    assert "stored_files" not in json.loads(_marks(data).read_text())

    old = _write(data, "old", days_ago=30)  # the share is mounted
    assert _forward(data, monkeypatch)[0] == [old]


def test_a_file_that_cannot_be_read_is_looked_for_again(data: Path, monkeypatch) -> None:
    uri = _write(data, "first")
    [sidecar] = (data.parent / "share").glob("*/*/*.meta.json")
    whole = sidecar.read_text()
    sidecar.write_text("{half")

    posted, result = _forward(data, monkeypatch)
    assert (posted, result.exit_code) == ([], 0), result.output
    assert "stored_files" not in json.loads(_marks(data).read_text())

    sidecar.write_text(whole)
    assert _forward(data, monkeypatch)[0] == [uri]


class _CountingFs:
    """The file system of a server that charges by request: counts the requests."""

    def __init__(self, fs: pafs.FileSystem) -> None:
        self._fs = fs
        self.requests = 0

    def get_file_info(self, asked):
        self.requests += len(asked) if isinstance(asked, list) else 1
        return self._fs.get_file_info(asked)

    def __getattr__(self, name: str):
        return getattr(self._fs, name)


def _counted_pass(data: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[list[str], int]:
    """One pass, and how many times it asked the place about files and folders."""
    counting = _CountingFs(pafs.LocalFileSystem())

    def _from_uri(cls, uri: str):
        return cls(counting, uri.removeprefix("file://"))

    with monkeypatch.context() as patched:
        patched.setattr(_backend.BlobBackend, "from_uri", classmethod(_from_uri))
        posted = _forward(data, patched)[0]
    return posted, counting.requests


def _year_of_sent_files(data: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for days_ago in range(3, 368):
        _write(data, "old", days_ago=days_ago)
    assert len(_forward(data, monkeypatch)[0]) == 365


def test_a_pass_does_not_ask_about_every_date_ever_sent(data: Path, monkeypatch) -> None:
    _year_of_sent_files(data, monkeypatch)
    _write(data, "today")
    _forward(data, monkeypatch)

    posted, requests = _counted_pass(data, monkeypatch)
    assert posted == [] and requests <= 6, requests
    _write(data, "one_more")
    posted, requests = _counted_pass(data, monkeypatch)
    assert len(posted) == 1 and requests <= 8, requests  # the old dates were looked at today


def test_the_old_dates_are_forgotten_when_the_list_is_saved_on_a_later_day(
    data: Path, monkeypatch
) -> None:
    gone = _write(data, "gone", days_ago=40)
    _forward(data, monkeypatch)
    cursor = data / "files" / "_forward_cursor.json"
    saved = json.loads(cursor.read_text()) | {"dates_checked": "2000-01-01"}
    cursor.write_text(json.dumps(saved))
    [old] = (data.parent / "share").glob(gone.split("//")[1].split("/")[0])
    old.rename(data.parent / "taken_away")
    new = _write(data, "new")

    _forward(data, monkeypatch)
    assert json.loads(cursor.read_text())["sent_uris"] == [new]


def test_a_damaged_sidecar_costs_one_listing_per_date_since_it(data: Path, monkeypatch) -> None:
    """The mark stays while a file is unread, so each pass lists the dates since the mark."""
    for days_ago in (1, 0):
        _write(data, "fine", days_ago=days_ago)
    _forward(data, monkeypatch)
    _write(data, "bad")
    for sidecar in (data.parent / "share").glob("*/*/bad*.meta.json"):
        sidecar.write_text("{half")

    posted, requests = _counted_pass(data, monkeypatch)
    # the root twice, and one listing and one read per file of each date since the mark
    assert posted == [] and requests <= 6, requests


def test_a_full_check_uploads_what_a_late_mount_brought(data: Path, monkeypatch) -> None:
    """The command on the storage settings page."""
    new = _write(data, "new")
    assert _forward(data, monkeypatch)[0] == [new]
    old = _write(data, "old", days_ago=30)  # saved before, and on a share mounted only now
    assert _forward(data, monkeypatch)[0] == []

    posted, result = _forward(data, monkeypatch, "--no-cursor")
    assert result.exit_code == 0, result.output
    assert sorted(posted) == sorted([old, new])
