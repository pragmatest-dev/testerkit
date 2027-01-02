"""Tests for data retention utilities."""

from __future__ import annotations

import os
import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from urllib.parse import quote
from uuid import uuid4

import pyarrow.parquet as pq
import pytest

from testerkit.data import retention
from testerkit.data.files.models import FileArtifactMetadata
from testerkit.data.retention import PruneNotes, parse_duration, prune_all, prune_date_dirs
from testerkit.execution.run_config import PACKAGES_NAME
from tests.test_data.real_run import write_run


class TestParseDuration:
    def test_valid(self):
        assert parse_duration("30d") == timedelta(days=30)
        assert parse_duration("90d") == timedelta(days=90)
        assert parse_duration(" 7d ") == timedelta(days=7)

    def test_invalid(self):
        with pytest.raises(ValueError, match="Invalid duration"):
            parse_duration("30h")
        with pytest.raises(ValueError, match="Invalid duration"):
            parse_duration("abc")


class TestPruneDateDirs:
    @pytest.fixture()
    def project_dir(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
        """Create a project dir with testerkit.yaml so prune considers it owned."""
        (tmp_path / "testerkit.yaml").write_text(f"name: test\ndata_dir: {tmp_path / 'data'}\n")
        monkeypatch.chdir(tmp_path)
        return tmp_path / "data"

    def _make_date_dirs(self, base: Path, dates: list[date]) -> None:
        for d in dates:
            (base / d.isoformat()).mkdir(parents=True)

    def test_deletes_old_keeps_recent(self, project_dir: Path):
        today = date.today()
        old = today - timedelta(days=60)
        recent = today - timedelta(days=5)
        self._make_date_dirs(project_dir, [old, recent])

        cutoff = today - timedelta(days=30)
        removed = prune_date_dirs(project_dir, cutoff)

        assert len(removed) == 1
        assert removed[0].name == old.isoformat()
        assert not (project_dir / old.isoformat()).exists()
        assert (project_dir / recent.isoformat()).exists()

    def test_dry_run(self, project_dir: Path):
        old = date.today() - timedelta(days=60)
        self._make_date_dirs(project_dir, [old])

        cutoff = date.today() - timedelta(days=30)
        removed = prune_date_dirs(project_dir, cutoff, dry_run=True)

        assert len(removed) == 1
        assert (project_dir / old.isoformat()).exists()  # not deleted

    def test_nonexistent_dir(self, project_dir: Path):
        removed = prune_date_dirs(project_dir / "nope", date.today())
        assert removed == []

    def test_ignores_non_date_dirs(self, project_dir: Path):
        (project_dir / "not-a-date").mkdir(parents=True)
        removed = prune_date_dirs(project_dir, date.today())
        assert removed == []

    def test_refuses_unowned_dir(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        no_project = tmp_path / "no_project"
        no_project.mkdir()
        monkeypatch.chdir(no_project)

        with pytest.raises(PermissionError, match="project-owned"):
            prune_date_dirs(tmp_path / "whatever", date.today())


class TestPruneAll:
    @pytest.fixture()
    def project_dir(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
        """Create a project dir with testerkit.yaml so prune considers it owned."""
        (tmp_path / "testerkit.yaml").write_text(f"name: test\ndata_dir: {tmp_path / 'data'}\n")
        monkeypatch.chdir(tmp_path)
        return tmp_path / "data"

    def _seg(self, channels_dir: Path, date_str: str, channel_id: str, sess: str) -> Path:
        d = channels_dir / date_str
        d.mkdir(parents=True, exist_ok=True)
        p = d / f"{channel_id}_{sess}.arrow"
        p.write_bytes(b"seg")
        return p

    def _run_linking(
        self, data: Path, name: str, session8: str, *, client_folder: bool = False
    ) -> Path:
        """A stored run (real writer) with a link to channel *name* in session *session8*."""
        link = f"channel://{quote(name)}?session={session8}0000aaaa"
        root = data if client_folder else data / "runs"
        return write_run(root, {"o": link}, started=datetime.now(UTC) - timedelta(days=60))

    def test_prunes_unreferenced_channels_and_event_dirs(self, project_dir: Path):
        old = (date.today() - timedelta(days=60)).isoformat()
        # No runs/ dir → nothing is referenced → the old segment ages out.
        seg = self._seg(project_dir / "channels", old, "scope.ch1", "abcdef12")
        (project_dir / "events" / old).mkdir(parents=True)

        result = prune_all(project_dir, "30d")
        # channel segment pruned (unreferenced); its now-empty date dir cleaned up
        assert seg in result["channels"]
        assert not seg.exists()
        assert not (project_dir / "channels" / old).exists()
        # event date dir pruned (whole-dir, as before)
        assert len(result["events"]) == 1
        assert not (project_dir / "events" / old).exists()

    def test_ref_aware_pins_referenced_channel(
        self, project_dir: Path, monkeypatch: pytest.MonkeyPatch
    ):
        old = (date.today() - timedelta(days=60)).isoformat()
        ch = project_dir / "channels"
        kept = self._seg(ch, old, "scope.ch1", "aaaaaaaa")  # referenced → pinned
        gone = self._seg(ch, old, "scope.ch2", "bbbbbbbb")  # unreferenced → pruned

        # A run references (scope.ch1, aaaaaaaa): it's evidence, must be kept.
        self._run_linking(project_dir, "scope.ch1", "aaaaaaaa")
        result = prune_all(project_dir, "30d", data_types=("channels",))

        assert kept.exists()  # pinned — no copy, the channel:// ref stays valid
        assert not gone.exists()  # unreferenced — aged out
        assert gone in result["channels"] and kept not in result["channels"]
        assert (ch / old).exists()  # date dir retained (still holds the pinned slice)

    def test_ref_aware_pins_every_wiring_of_a_referenced_name(
        self, project_dir: Path, monkeypatch: pytest.MonkeyPatch
    ):
        """A wired stream's ``{name}~{tag}_{session8}`` segment belongs to its name and
        session: a run referencing (name, session) pins it, and one that does not is pruned."""
        old = (date.today() - timedelta(days=60)).isoformat()
        ch = project_dir / "channels"
        wired = self._seg(ch, old, "v_sense~0123abcd", "aaaaaaaa")  # name referenced → pinned
        other = self._seg(ch, old, "v_other~0123abcd", "aaaaaaaa")  # name not referenced → pruned
        self._run_linking(project_dir, "v_sense", "aaaaaaaa")
        result = prune_all(project_dir, "30d", data_types=("channels",))
        assert wired.exists()
        assert not other.exists()
        assert other in result["channels"] and wired not in result["channels"]

    def test_a_channel_name_with_a_space_stays_pinned_by_a_run_in_either_folder(
        self, project_dir: Path
    ):
        old = (date.today() - timedelta(days=60)).isoformat()
        ch = project_dir / "channels"
        daemon_run = self._seg(ch, old, "rail voltage", "aaaaaaaa")
        client_run = self._seg(ch, old, "temp (C)", "bbbbbbbb")
        orphan = self._seg(ch, old, "rail voltage", "cccccccc")
        self._run_linking(project_dir, "rail voltage", "aaaaaaaa")
        self._run_linking(project_dir, "temp (C)", "bbbbbbbb", client_folder=True)

        prune_all(project_dir, "30d", data_types=("channels",))

        assert daemon_run.exists() and client_run.exists() and not orphan.exists()

    def test_channels_pruning_reads_the_run_files_not_the_index(
        self, project_dir: Path, monkeypatch: pytest.MonkeyPatch
    ):
        """No runs index exists (a fresh upgrade): the links still pin their segments."""
        old = (date.today() - timedelta(days=60)).isoformat()
        kept = self._seg(project_dir / "channels", old, "scope.ch1", "aaaaaaaa")
        self._run_linking(project_dir, "scope.ch1", "aaaaaaaa")
        monkeypatch.setattr(
            "testerkit.data.run_store.RunStore",
            lambda *a, **k: pytest.fail("the runs index must not be asked"),
        )
        prune_all(project_dir, "30d", data_types=("channels",))
        assert kept.exists()

    def test_an_unreadable_run_stops_channels_pruning_and_is_named(self, project_dir: Path):
        old = (date.today() - timedelta(days=60)).isoformat()
        seg = self._seg(project_dir / "channels", old, "scope.ch1", "aaaaaaaa")
        damaged = self._run_linking(project_dir, "scope.ch1", "aaaaaaaa")
        damaged.write_bytes(b"not a parquet file")
        notes = PruneNotes()

        result = prune_all(project_dir, "30d", data_types=("channels",), notes=notes)

        assert seg.exists() and result["channels"] == []
        assert notes.unreadable_runs == [damaged]

    def test_channels_and_files_pruning_read_the_run_files_once(
        self, project_dir: Path, monkeypatch: pytest.MonkeyPatch
    ):
        self._run_linking(project_dir, "scope.ch1", "aaaaaaaa")
        old = (date.today() - timedelta(days=60)).isoformat()
        self._seg(project_dir / "channels", old, "scope.ch2", "bbbbbbbb")
        blob = project_dir / "files" / old / "s1" / "x.bin"
        blob.parent.mkdir(parents=True)
        blob.write_bytes(b"x")
        reads: list[Path] = []
        real = retention.extract_refs
        monkeypatch.setattr(retention, "extract_refs", lambda p: (reads.append(p), real(p))[1])
        prune_all(project_dir, "30d", data_types=("channels", "files"))
        assert len(reads) == 1

    def test_recent_channels_untouched(self, project_dir: Path):
        recent = (date.today() - timedelta(days=5)).isoformat()
        seg = self._seg(project_dir / "channels", recent, "scope.ch1", "abcdef12")
        result = prune_all(project_dir, "30d", data_types=("channels",))
        assert seg.exists()
        assert result["channels"] == []

    def test_refuses_unowned_dir(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        """Pruning a dir not owned by any project should fail."""
        # chdir to a dir with no testerkit.yaml
        no_project = tmp_path / "no_project"
        no_project.mkdir()
        monkeypatch.chdir(no_project)

        target = tmp_path / "some_random_dir"
        target.mkdir()
        with pytest.raises(PermissionError, match="project-owned"):
            prune_all(target, "30d")


class TestFilesRefAware:
    @pytest.fixture()
    def project_dir(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
        (tmp_path / "testerkit.yaml").write_text(f"name: test\ndata_dir: {tmp_path / 'data'}\n")
        monkeypatch.chdir(tmp_path)
        return tmp_path / "data"

    @pytest.mark.parametrize("root", ["runs", "."], ids=["daemon-layout", "client-layout"])
    def test_pins_referenced_prunes_orphan(self, project_dir: Path, root: str) -> None:
        old = (date.today() - timedelta(days=60)).isoformat()
        sid = "abcdef1234567890"

        # A real-writer run referencing files/{old}/{sid}/kept.bin from its nested outputs:
        # root "runs" writes <data>/runs/runs/<date>, root "." writes <data>/runs/<date>.
        write_run(project_dir / root, {"capture": f"file://{old}/{sid}/kept.bin"})

        fdir = project_dir / "files" / old / sid
        fdir.mkdir(parents=True)
        kept = fdir / "kept.bin"
        kept.write_bytes(b"keep")
        (fdir / "kept.bin.meta.json").write_text("{}")
        orphan = fdir / "orphan.bin"
        orphan.write_bytes(b"gone")
        (fdir / "orphan.bin.meta.json").write_text("{}")

        result = prune_all(project_dir, "30d", data_types=("files",))

        assert kept.exists()  # pinned — a run references it (no copy)
        assert (fdir / "kept.bin.meta.json").exists()
        assert not orphan.exists()  # unreferenced orphan aged out
        assert not (fdir / "orphan.bin.meta.json").exists()  # sidecar went with it
        assert orphan in result["files"]

    @pytest.mark.parametrize("field", ["run_config_uri"])
    def test_a_file_a_run_field_links_is_kept(self, project_dir: Path, field: str) -> None:
        old = (date.today() - timedelta(days=60)).isoformat()
        sid = "abcdef1234567890"
        write_run(project_dir / "runs", {}, run_fields={field: f"file://{old}/{sid}/saved"})
        fdir = project_dir / "files" / old / sid
        fdir.mkdir(parents=True)
        (fdir / "saved").write_bytes(b"keep")
        (fdir / "saved.meta.json").write_text("{}")

        result = prune_all(project_dir, "30d", data_types=("files",))

        assert result["files"] == []
        assert (fdir / "saved").exists()
        assert (fdir / "saved.meta.json").exists()

    def test_the_package_list_of_a_kept_run_is_kept(self, project_dir: Path) -> None:
        """No run links to ``packages.json``; its sidecar names the run."""
        run_file = write_run(project_dir / "runs", {})
        run_id = pq.read_table(run_file, columns=["run_id"]).column("run_id")[0].as_py()
        old = (date.today() - timedelta(days=60)).isoformat()
        fdir = project_dir / "files" / old / "sess"
        fdir.mkdir(parents=True)
        for name, run in (("packages.json", run_id), ("packages_2.json", str(uuid4()))):
            (fdir / name).write_text("{}")
            sidecar = FileArtifactMetadata(
                mime="application/json",
                extension="json",
                size_bytes=2,
                attributes={"kind": PACKAGES_NAME},
                run_id=run,
            )
            (fdir / f"{name}.meta.json").write_text(sidecar.model_dump_json())

        result = prune_all(project_dir, "30d", data_types=("files",))

        assert result["files"] == [fdir / "packages_2.json"]
        assert (fdir / "packages.json").exists()

    def test_recent_files_untouched(self, project_dir: Path) -> None:
        recent = (date.today() - timedelta(days=5)).isoformat()
        fdir = project_dir / "files" / recent / "sess"
        fdir.mkdir(parents=True)
        f = fdir / "x.bin"
        f.write_bytes(b"x")
        result = prune_all(project_dir, "30d", data_types=("files",))
        assert f.exists()
        assert result["files"] == []

    def test_ext_filter_prunes_only_matching_type(self, project_dir: Path) -> None:
        old = (date.today() - timedelta(days=60)).isoformat()
        fdir = project_dir / "files" / old / "sess"
        fdir.mkdir(parents=True)
        tdms = fdir / "raw.tdms"
        tdms.write_bytes(b"raw")
        png = fdir / "shot.png"
        png.write_bytes(b"img")

        # No runs/ → both unreferenced; --ext tdms ages out the raw, keeps the image.
        result = prune_all(project_dir, "30d", data_types=("files",), exts=frozenset({"tdms"}))
        assert not tdms.exists()  # matched the type filter → pruned
        assert png.exists()  # other type → kept (tiered retention)
        assert tdms in result["files"]


class TestInlineLeftovers:
    """Launch-carried files a stopped launcher left behind age out with the files store."""

    @staticmethod
    def _leftover(data_dir: Path, run_id: str, days_old: int) -> Path:
        folder = data_dir / "files" / "_inline" / run_id
        folder.mkdir(parents=True)
        body = folder / "inline.yaml"
        body.write_text("steps: []\n")
        stamp = time.time() - days_old * 86400
        os.utime(folder, (stamp, stamp))
        return body

    @pytest.fixture
    def project_dir(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
        (tmp_path / "testerkit.yaml").write_text("name: t\ndata_dir: data\n")
        monkeypatch.chdir(tmp_path)
        return tmp_path / "data"

    def test_old_leftovers_go_and_recent_ones_stay(self, project_dir: Path) -> None:
        old = self._leftover(project_dir, "old", 60)
        recent = self._leftover(project_dir, "recent", 1)
        assert prune_all(project_dir, "30d", data_types=("files",))["files"] == [old]
        assert not old.parent.exists() and recent.exists()

    def test_dry_run_and_a_type_filter_delete_nothing(self, project_dir: Path) -> None:
        old = self._leftover(project_dir, "old", 60)
        assert prune_all(project_dir, "30d", data_types=("files",), dry_run=True)["files"] == [old]
        only_tdms = frozenset({"tdms"})
        assert prune_all(project_dir, "30d", data_types=("files",), exts=only_tdms)["files"] == []
        assert old.exists()


class TestEventsForwardAwareRetention:
    """docs/36 P2; testerkit-server docs/06 F10 — "a pruned, not-yet-forwarded
    segment is silent loss". Real WAL segments (not the empty-dir shortcut
    the other tests use) + a real forwarder cursor file, in the exact
    on-disk shape ``forward_cmd._save_cursor`` writes."""

    @pytest.fixture()
    def project_dir(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
        (tmp_path / "testerkit.yaml").write_text(f"name: test\ndata_dir: {tmp_path / 'data'}\n")
        monkeypatch.chdir(tmp_path)
        return tmp_path / "data"

    def _wal_segment(
        self, events_dir: Path, date_str: str, *, writer_key: str, offsets: list[int]
    ) -> None:
        from typing import Any

        import pyarrow as pa
        import pyarrow.ipc as ipc

        from testerkit.replication import EVENT_WAL_SCHEMA

        n = len(offsets)
        data: dict[str, list[Any]] = {name: [None] * n for name in EVENT_WAL_SCHEMA.names}
        data["id"] = [f"e{i}" for i in offsets]
        data["event_type"] = ["measurement.recorded"] * n
        data["session_id"] = ["s1"] * n
        data["writer_key"] = [writer_key] * n
        data["event_offset"] = offsets
        data["json"] = ["{}"] * n
        table = pa.table(data, schema=EVENT_WAL_SCHEMA)
        seg_dir = events_dir / date_str
        seg_dir.mkdir(parents=True, exist_ok=True)
        seg = seg_dir / f"seg-{writer_key}.arrow"
        with pa.OSFile(str(seg), "wb") as sink, ipc.new_stream(sink, EVENT_WAL_SCHEMA) as w:
            w.write_table(table)

    def _save_cursor(self, path: Path, cursor: dict[str, int]) -> None:
        import json

        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(cursor))

    def test_unforwarded_date_dir_is_pinned_not_pruned(self, project_dir: Path) -> None:
        old = (date.today() - timedelta(days=60)).isoformat()
        events_dir = project_dir / "events"
        self._wal_segment(events_dir, old, writer_key="w0", offsets=[0, 1, 2])
        # No cursor file at all — the safe default: nothing known-forwarded.

        result = prune_all(project_dir, "30d", data_types=("events",))
        assert result["events"] == []
        assert (events_dir / old).exists()  # pinned

    def test_forwarded_date_dir_is_pruned(self, project_dir: Path) -> None:
        old = (date.today() - timedelta(days=60)).isoformat()
        events_dir = project_dir / "events"
        self._wal_segment(events_dir, old, writer_key="w0", offsets=[0, 1, 2])
        self._save_cursor(events_dir / "_forward_cursor.json", {"w0": 2})  # every offset covered

        result = prune_all(project_dir, "30d", data_types=("events",))
        assert (events_dir / old) in result["events"]
        assert not (events_dir / old).exists()

    def test_partially_forwarded_date_dir_is_pinned(self, project_dir: Path) -> None:
        """The cursor covers offset 0 but the segment goes up to 2 — still
        pinned (F10: never prune ahead of the true high-water mark)."""
        old = (date.today() - timedelta(days=60)).isoformat()
        events_dir = project_dir / "events"
        self._wal_segment(events_dir, old, writer_key="w0", offsets=[0, 1, 2])
        self._save_cursor(events_dir / "_forward_cursor.json", {"w0": 0})

        result = prune_all(project_dir, "30d", data_types=("events",))
        assert result["events"] == []
        assert (events_dir / old).exists()

    def test_multiple_writers_all_must_be_forwarded(self, project_dir: Path) -> None:
        old = (date.today() - timedelta(days=60)).isoformat()
        events_dir = project_dir / "events"
        self._wal_segment(events_dir, old, writer_key="w0", offsets=[0, 1])
        self._wal_segment(events_dir, old, writer_key="w1", offsets=[0])
        # w0 fully forwarded, w1 not mentioned at all in the cursor.
        self._save_cursor(events_dir / "_forward_cursor.json", {"w0": 1})

        result = prune_all(project_dir, "30d", data_types=("events",))
        assert result["events"] == []
        assert (events_dir / old).exists()

        # Now w1 catches up too -> both writers covered -> prunable.
        self._save_cursor(events_dir / "_forward_cursor.json", {"w0": 1, "w1": 0})
        result2 = prune_all(project_dir, "30d", data_types=("events",))
        assert (events_dir / old) in result2["events"]

    def test_recent_unforwarded_date_dir_untouched_regardless(self, project_dir: Path) -> None:
        """A date dir inside the retention window is never pruned anyway —
        the forward-aware guard doesn't change that baseline."""
        recent = date.today().isoformat()
        events_dir = project_dir / "events"
        self._wal_segment(events_dir, recent, writer_key="w0", offsets=[0])

        result = prune_all(project_dir, "30d", data_types=("events",))
        assert result["events"] == []
        assert (events_dir / recent).exists()

    def test_prune_date_dirs_without_skip_unforwarded_ignores_cursor(
        self, project_dir: Path
    ) -> None:
        """Direct `prune_date_dirs` calls (the default `skip_unforwarded=False`)
        behave exactly as before this feature existed — used by non-events
        callers (`channels`/`files`' non-ref-aware fallback, generic
        `data_types` entries) that must never be silently gated by an events
        cursor that has nothing to do with them."""
        from testerkit.data.retention import prune_date_dirs

        old = date.today() - timedelta(days=60)
        events_dir = project_dir / "events"
        self._wal_segment(events_dir, old.isoformat(), writer_key="w0", offsets=[0, 1, 2])
        # No cursor -- would be pinned under skip_unforwarded=True, but the
        # default call here doesn't ask for that.
        removed = prune_date_dirs(events_dir, date.today())
        assert removed == [events_dir / old.isoformat()]
