"""``testerkit data prune`` of files and channel files on a bench that uploads (#453).

The upload records are written by the real uploader passes; only the POSTs are replaced. Runs and
events: ``test_runs_prune.py`` and ``test_events_prune.py``.
"""

from __future__ import annotations

import json
import os
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

import pyarrow as pa
import pyarrow.ipc as ipc
import pytest
from click.testing import CliRunner

from testerkit.cli import forward_cmd, main
from testerkit.data import retention
from testerkit.data.files.models import FileArtifactMetadata
from testerkit.data.retention import (
    KEPT_HALF_WRITTEN,
    KEPT_NOT_SENT,
    KEPT_NOT_TAKEN,
    KEPT_UNFINISHED,
    PruneNotes,
    prune_all,
)
from tests.test_data.real_run import write_run

OLD = (date.today() - timedelta(days=60)).isoformat()
TODAY = datetime.now(UTC).date().isoformat()


@pytest.fixture
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / "testerkit.yaml").write_text(f"name: test\ndata_dir: {tmp_path / 'data'}\n")
    monkeypatch.chdir(tmp_path)
    return tmp_path / "data"


@pytest.fixture
def posted() -> list[str]:
    """The names of what the server was sent."""
    return []


@pytest.fixture
def refusing(monkeypatch: pytest.MonkeyPatch, posted: list[str]) -> set[str]:
    """The server: takes everything but what has a name in the returned set."""
    refused: set[str] = set()

    def post(*args, **kwargs) -> dict:
        name = kwargs.get("rel_path") or args[2].name
        if any(r in name for r in refused):
            raise OSError("refused by the server")
        posted.append(name)
        return {"row_count": 1}

    monkeypatch.setattr(forward_cmd, "_post_channel_segment", post)
    monkeypatch.setattr(forward_cmd, "_post_file_blob", post)
    return refused


def _file(data: Path, name: str, day: str = OLD) -> Path:
    blob = data / "files" / day / "sess" / name
    blob.parent.mkdir(parents=True, exist_ok=True)
    blob.write_bytes(b"x")
    meta = FileArtifactMetadata(mime="text/plain", extension="txt", size_bytes=1)
    blob.with_name(name + ".meta.json").write_text(meta.model_dump_json())
    return blob


def _signal(data: Path, name: str, day: str = OLD, seq: int = 0) -> Path:
    suffix = f"_{seq:03d}" if seq else ""
    path = data / "channels" / day / f"{name}_0123abcd{suffix}.arrow"
    path.parent.mkdir(parents=True, exist_ok=True)
    table = pa.table({"value": [1.0], "sample_offset": pa.array([seq], type=pa.int64())})
    with ipc.new_stream(str(path), table.schema) as writer:
        writer.write_table(table)
    written = datetime.combine(date.fromisoformat(day), time(12), UTC).timestamp()
    os.utime(path, (written, written))
    return path


def _forward(
    data: Path,
    *,
    channels: bool = True,
    files: bool = True,
    use_cursor: bool = True,
    policy: forward_cmd.ForwardBatchPolicy | None = None,
) -> None:
    """One ``testerkit forward --once`` pass; ``files=False`` is ``--no-files``."""
    events_dir, channels_dir, files_dir, runs_dir = (
        data / name for name in ("events", "channels", "files", "runs")
    )
    cursor = "_forward_cursor.json"
    forward_cmd._forward_all_once(
        events_dir,
        events_dir / cursor,
        channels_dir,
        channels_dir / cursor,
        files_dir,
        files_dir / cursor,
        runs_dir,
        runs_dir / cursor,
        "http://x",
        "t",
        timeout=5,
        flush_all=True,
        channels=channels,
        files=files,
        use_cursor=use_cursor,
        policy=policy,
    )


def _earlier_records(data: Path) -> None:
    """Uploading is set up, and nothing is recorded about files or channels."""
    (data / "events").mkdir(parents=True)
    (data / "events" / "_forward_watermarks.json").write_text('{"events": "2026-01-01"}')


def _prune(data: Path, *, dry_run: bool = False) -> tuple[dict[str, list[Path]], PruneNotes]:
    notes = PruneNotes()
    result = prune_all(data, "30d", data_types=("channels", "files"), dry_run=dry_run, notes=notes)
    return result, notes


def test_a_bench_that_never_uploads_prunes_by_age(data: Path) -> None:
    blob, signal = _file(data, "a.txt"), _signal(data, "v")
    result, notes = _prune(data)
    assert result == {"channels": [signal], "files": [blob]}
    assert not blob.exists() and not signal.exists()
    assert notes.kept_files == {} and notes.kept_channels == {}


@pytest.mark.parametrize("dry_run", [False, True])
def test_sent_is_deleted_and_unsent_is_kept(data: Path, refusing: set[str], dry_run: bool) -> None:
    sent_file, sent_signal = _file(data, "a.txt"), _signal(data, "v")
    _forward(data)
    new_file, new_signal = _file(data, "b.txt"), _signal(data, "v", seq=1)

    result, notes = _prune(data, dry_run=dry_run)

    assert result == {"channels": [sent_signal], "files": [sent_file]}
    assert notes.kept_files == {KEPT_NOT_SENT: [new_file]}
    assert notes.kept_channels == {KEPT_NOT_SENT: [new_signal]}
    assert new_file.exists() and new_signal.exists()
    assert sent_file.exists() is dry_run and sent_signal.exists() is dry_run


def test_a_signal_that_is_not_listed_is_kept_however_old_its_folder(
    data: Path, refusing: set[str]
) -> None:
    """A clock that was set back, a folder copied in by hand: nothing is taken as sent."""
    _signal(data, "w", day=TODAY)
    _forward(data)  # the watermark is today's
    copied = _signal(data, "v")  # old folder, old file time

    assert _prune(data)[1].kept_channels == {KEPT_NOT_SENT: [copied]}


def test_one_full_pass_after_an_upgrade_completes_the_list_of_channels(
    data: Path, refusing: set[str], posted: list[str]
) -> None:
    """Earlier versions listed only the recent streams, and kept their mark as ``channels``."""
    old = _signal(data, "v")
    _signal(data, "w", day=TODAY)
    (data / "events").mkdir(parents=True)
    (data / "events" / "_forward_watermarks.json").write_text(json.dumps({"channels": TODAY}))
    assert _prune(data)[1].kept_channels == {KEPT_NOT_SENT: [old]}

    def sent_old() -> int:
        return sum("/v_" in name for name in posted)

    _forward(data)
    assert sent_old() == 1
    assert _prune(data, dry_run=True)[0]["channels"] == [old]

    (data / "channels" / "_forward_cursor.json").unlink()
    os.utime(old.parent, (0, 0))
    _forward(data)  # the full pass was once
    assert sent_old() == 1


def test_a_stream_blocked_at_its_first_file_is_listed_and_kept(
    data: Path, refusing: set[str]
) -> None:
    half = _signal(data, "v")
    half.write_bytes(half.read_bytes()[:40])
    _forward(data)

    cursor = json.loads((data / "channels" / "_forward_cursor.json").read_text())
    assert cursor["streams"] == {f"{OLD}/v_0123abcd": -1}
    assert half.exists() and _prune(data)[0]["channels"] == []


class _Killed(BaseException):
    """The upload process ends: nothing after this is saved."""


class _Server:
    """Keeps what it took, by offset. Unless ``takes_late``, rows below the newest it has of
    a stream are dropped, as the server does."""

    def __init__(self) -> None:
        self.received: list[list[int]] = []
        self.takes_late = False
        self.answer_lost: type[BaseException] | None = None  # raised after taking the rows
        self._have: set[int] = set()

    def post(self, url, token, channel_id, table, *, rel_path, timeout) -> dict:
        offsets = table.column("sample_offset").to_pylist()
        self.received.append(offsets)
        top = max(self._have, default=-1)
        taken = [o for o in offsets if o not in self._have and (self.takes_late or o > top)]
        self._have.update(taken)
        if self.answer_lost:
            raise self.answer_lost("no answer")
        return {"row_count": len(offsets), "deduped": len(offsets) - len(taken)}


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch) -> _Server:
    fake = _Server()
    monkeypatch.setattr(forward_cmd, "_post_channel_segment", fake.post)
    return fake


def _torn(data: Path) -> tuple[Path, bytes]:
    """A first file that cannot be read, old enough to be passed over, and one after it."""
    torn = _signal(data, "v")
    good = torn.read_bytes()
    torn.write_bytes(good[:40])
    os.utime(torn, (0, 0))
    _signal(data, "v", seq=1)
    return torn, good


def _why_channels_are_kept(data: Path) -> dict[str, list[Path]]:
    return _prune(data, dry_run=True)[1].kept_channels


@pytest.mark.parametrize("takes_late", [True, False])
def test_a_file_the_uploader_passed_over_is_not_taken_as_sent(
    data: Path, server: _Server, takes_late: bool
) -> None:
    server.takes_late = takes_late
    torn, good = _torn(data)
    _forward(data)
    assert server.received == [[1]]
    assert torn in _why_channels_are_kept(data)[KEPT_HALF_WRITTEN]

    torn.write_bytes(good)  # it can be read after all
    assert _why_channels_are_kept(data) == {KEPT_NOT_SENT: [torn]}
    _forward(data)
    _forward(data)

    assert server.received == [[1], [0]]  # tried again, once
    assert _why_channels_are_kept(data) == ({} if takes_late else {KEPT_NOT_TAKEN: [torn]})


@pytest.mark.parametrize("ends", [OSError, _Killed])
def test_a_pass_that_ends_after_the_post_does_not_lose_what_it_passed_over(
    data: Path, server: _Server, ends: type[BaseException]
) -> None:
    torn, good = _torn(data)
    server.answer_lost = ends
    with pytest.raises(ends):
        _forward(data)

    server.answer_lost = None
    torn.write_bytes(good)
    _forward(data)  # 0 and 1 go together, and the server drops both

    assert torn in _why_channels_are_kept(data)[KEPT_NOT_TAKEN]


def test_a_list_rewritten_by_an_earlier_version_keeps_what_did_not_arrive(
    data: Path, server: _Server
) -> None:
    torn, good = _torn(data)
    _forward(data)
    torn.write_bytes(good)
    cursor = data / "channels" / "_forward_cursor.json"
    cursor.write_text(json.dumps({"version": 2, "streams": {f"{OLD}/v_0123abcd": 1}}))

    assert _why_channels_are_kept(data) == {KEPT_NOT_SENT: [torn]}


def test_full_check_sends_again_what_the_server_did_not_take(data: Path, server: _Server) -> None:
    torn, good = _torn(data)
    _forward(data)
    torn.write_bytes(good)
    _forward(data)
    assert _why_channels_are_kept(data) == {KEPT_NOT_TAKEN: [torn]}
    retention.request_full_forward_check(data)
    _forward(data)  # still not taken
    assert server.received == [[1], [0], [0]]
    assert _why_channels_are_kept(data) == {KEPT_NOT_TAKEN: [torn]}

    server.takes_late = True
    argv = ["--once", "--no-live", "--url", "http://x", "--token", "t", "--data-dir", str(data)]
    result = CliRunner().invoke(forward_cmd.forward, [*argv, "--full-check"])

    assert result.exit_code == 0, result.output
    assert server.received[-1] == [0]
    assert _why_channels_are_kept(data) == {}


def test_a_long_pass_saves_its_progress_on_the_way(
    data: Path, server: _Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(forward_cmd, "_CURSOR_SAVE_INTERVAL_S", 0.0, raising=False)
    first = _signal(data, "v")
    _signal(data, "v", seq=1)
    post = server.post

    def switched_off_at_the_second(*args, **kwargs) -> dict:
        if server.received:
            raise _Killed
        return post(*args, **kwargs)

    monkeypatch.setattr(forward_cmd, "_post_channel_segment", switched_off_at_the_second)
    with pytest.raises(_Killed):
        _forward(data, policy=forward_cmd.ForwardBatchPolicy(channel_flush_bytes=1))

    assert _prune(data, dry_run=True)[0]["channels"] == [first]


@pytest.mark.parametrize("stores", [("files",), ("channels",), ("runs",)])
def test_a_bench_whose_uploads_never_got_through_deletes_nothing(
    data: Path, refusing: set[str], monkeypatch: pytest.MonkeyPatch, stores: tuple[str, ...]
) -> None:
    def refuse(*args, **kwargs) -> dict:
        raise OSError("401: wrong token")

    monkeypatch.setattr(forward_cmd, "_post_ingest", refuse)
    blob, signal = _file(data, "a.txt"), _signal(data, "v")
    run = write_run(data, {}, started=datetime.now(UTC) - timedelta(days=60))
    events = data / "events"
    events.mkdir(parents=True, exist_ok=True)
    refusing.add("")
    monkeypatch.setattr(forward_cmd, "_post_run_parquet", refuse)
    with pytest.raises(OSError):
        # --no-files where files are not asked about: they would be pruned by age
        _forward(data, files=stores == ("files",))  # only that record gets written

    notes = PruneNotes()
    prune_all(data, "30d", data_types=stores, notes=notes)

    assert run.exists() and signal.exists()
    assert blob.exists()


@pytest.mark.parametrize("store", ["files", "channels"])
def test_left_out_is_not_believed_for_a_store_with_a_list(
    data: Path, refusing: set[str], store: str
) -> None:
    """An earlier version, or ``--no-cursor``, sent the store after a pass left it out."""
    _forward(data, files=store != "files", channels=store != "channels")
    marks = _marks(data)
    (data / store).mkdir(exist_ok=True)
    (data / store / "_forward_cursor.json").write_text("{}")
    assert marks["left_out"][store] is True
    item = _make(data, store, "a")

    assert _prune(data)[0][store] == [] and item.exists()


@pytest.mark.parametrize("store", ["files", "channels"])
def test_a_no_cursor_pass_records_that_the_store_was_sent(
    data: Path, refusing: set[str], store: str
) -> None:
    _forward(data, files=store != "files", channels=store != "channels")
    _forward(data, use_cursor=False)

    assert _marks(data)["left_out"][store] is False


def test_full_check_lists_what_was_missed(
    data: Path, refusing: set[str], posted: list[str]
) -> None:
    _signal(data, "w", day=TODAY)
    _file(data, "today.txt", day=TODAY)
    argv = ["--once", "--no-live", "--url", "http://x", "--token", "t", "--data-dir", str(data)]
    assert CliRunner().invoke(forward_cmd.forward, argv).exit_code == 0
    missed_file, missed_signal = _file(data, "a.txt"), _signal(data, "v")
    os.utime(missed_signal.parent, (0, 0))
    posted.clear()

    result = CliRunner().invoke(forward_cmd.forward, [*argv, "--full-check"])

    assert result.exit_code == 0, result.output
    assert len(posted) == 2  # only what was not on the lists
    assert _prune(data)[0]["files"] == [missed_file]
    assert not missed_signal.exists()


def test_a_recording_that_was_not_finished_says_so(data: Path, refusing: set[str]) -> None:
    _forward(data)
    blob = _file(data, "a.txt")
    blob.with_name("a.txt.meta.json").unlink()

    assert _prune(data)[1].kept_files == {KEPT_UNFINISHED: [blob]}


def test_what_the_server_refused_is_kept(data: Path, refusing: set[str]) -> None:
    refusing.add("bad")
    signal = _signal(data, "bad")
    with pytest.raises(OSError, match="refused"):
        _forward(data)
    assert _prune(data)[1].kept_channels == {KEPT_NOT_SENT: [signal]}

    refusing.clear()
    refusing.add("bad.txt")
    blob = _file(data, "bad.txt")
    with pytest.raises(OSError, match="refused"):
        _forward(data)
    assert _prune(data)[1].kept_files == {KEPT_NOT_SENT: [blob]}
    assert blob.exists()


def test_a_signal_still_being_written_is_kept(data: Path, refusing: set[str]) -> None:
    done = _signal(data, "v")
    half = _signal(data, "v", seq=1)
    half.write_bytes(half.read_bytes()[:40])
    _forward(data)

    result, notes = _prune(data)

    assert result["channels"] == [done] and half.exists()
    assert notes.kept_channels == {KEPT_HALF_WRITTEN: [half]}


def _make(data: Path, store: str, name: str) -> Path:
    return _file(data, f"{name}.txt") if store == "files" else _signal(data, name)


@pytest.mark.parametrize("store", ["files", "channels"])
def test_a_store_every_pass_leaves_out_is_pruned_by_age(
    data: Path, refusing: set[str], store: str
) -> None:
    """``forward --no-files`` / ``--no-channels``."""
    item = _make(data, store, "a")
    _forward(data, files=store != "files", channels=store != "channels")
    _forward(data, files=store != "files", channels=store != "channels")

    result, notes = _prune(data)

    assert result[store] == [item] and not item.exists()
    assert notes.kept_files == {} and notes.kept_channels == {}


@pytest.mark.parametrize("store", ["files", "channels"])
@pytest.mark.parametrize("passes", [(False, True), (True, False), (False, True, False)])
def test_one_pass_that_includes_a_store_makes_it_count_as_sent_from_here(
    data: Path, refusing: set[str], store: str, passes: tuple[bool, ...]
) -> None:
    """The option is taken back, or one scheduled task leaves the store out and another
    sends it."""
    _make(data, store, "a")
    for included in passes:
        _forward(data, files=included or store != "files", channels=included or store != "channels")
    new = _make(data, store, "b")

    result, notes = _prune(data)

    assert new not in result[store] and new.exists()
    assert (notes.kept_files if store == "files" else notes.kept_channels) == {KEPT_NOT_SENT: [new]}


@pytest.mark.parametrize("store", ["files", "channels"])
def test_a_store_with_no_record_is_kept(data: Path, refusing: set[str], store: str) -> None:
    """Records of an earlier version: an events watermark and nothing about the store."""
    _earlier_records(data)
    item = _make(data, store, "a")

    assert _prune(data)[0][store] == [] and item.exists()


@pytest.mark.parametrize("store", ["files", "channels"])
def test_leaving_out_a_store_sent_before_the_record_keeps_it(
    data: Path, refusing: set[str], store: str
) -> None:
    _make(data, store, "a")
    _forward(data)
    marks = data / "events" / "_forward_watermarks.json"
    marks.write_text(json.dumps({k: v for k, v in _marks(data).items() if k != "left_out"}))
    _forward(data, files=store != "files", channels=store != "channels")
    new = _make(data, store, "b")

    _prune(data)

    assert new.exists()


def _marks(data: Path) -> dict:
    return json.loads((data / "events" / "_forward_watermarks.json").read_text())


def test_the_command_says_how_many_and_why(data: Path, refusing: set[str]) -> None:
    _earlier_records(data)
    _file(data, "a.txt")
    _file(data, "b.txt")
    _signal(data, "v")
    result = CliRunner().invoke(
        main,
        ["data", "prune", "--older-than", "30d", "--store", "files", "--store", "channels"]
        + ["--data-dir", str(data), "--dry-run"],
    )
    assert result.exit_code == 0, result.output
    assert f"Kept 2 file(s) older than 30d: {KEPT_NOT_SENT}." in result.output
    assert f"Kept 1 channel file(s) older than 30d: {KEPT_NOT_SENT}." in result.output
    assert "Nothing to prune." in result.output


def _passed_over(data: Path) -> Path:
    return data / "channels" / "_forward_passed_over.json"


def test_a_pass_writes_the_notes_also_when_nothing_was_passed_over(
    data: Path, refusing: set[str]
) -> None:
    _forward(data)

    assert json.loads(_passed_over(data).read_text()) == {"skipped": {}, "dropped": {}}


_BAD_NOTES = [
    None,  # deleted
    b"",
    b"{",
    b"\xff",
    b"[]",
    b"null",
    b"{}",
    b'{"skipped": [], "dropped": {}}',
    b'{"skipped": {"a": 1}, "dropped": {}}',
]


@pytest.mark.parametrize("damage", _BAD_NOTES)
def test_notes_that_cannot_be_read_keep_every_signal(
    data: Path, refusing: set[str], damage: bytes | None
) -> None:
    sent = _signal(data, "sent")
    _forward(data)
    if damage is None:
        _passed_over(data).unlink()
    else:
        _passed_over(data).write_bytes(damage)

    result, notes = _prune(data)

    assert result["channels"] == [] and sent.exists()
    assert notes.kept_channels == {retention.KEPT_NOTES_UNREADABLE: [sent]}


@pytest.mark.parametrize("damage", _BAD_NOTES)
def test_forward_does_not_write_over_notes_it_cannot_read(
    data: Path,
    refusing: set[str],
    posted: list[str],
    damage: bytes | None,
    caplog: pytest.LogCaptureFixture,
) -> None:
    _signal(data, "a", TODAY)
    _forward(data)
    path = _passed_over(data)
    if damage is None:
        path.unlink()
    else:
        path.write_bytes(damage)
    torn = _signal(data, "b", TODAY)
    torn.write_bytes(torn.read_bytes()[:40])
    os.utime(torn, (0, 0))  # old enough to be passed over
    _signal(data, "b", TODAY, seq=1)
    later = _signal(data, "c", TODAY)
    posted.clear()

    _forward(data)
    _forward(data)

    assert any(f"/{later.stem}_" in name for name in posted)  # it goes on sending
    assert (path.read_bytes() if path.exists() else None) == damage
    assert [r.getMessage() for r in caplog.records].count(
        f"can't read {path}; `data prune` keeps all channels"
    ) == 1
