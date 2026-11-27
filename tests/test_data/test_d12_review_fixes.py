"""Phase-D review fixes: null resource names, batch-save ``profile_id``, ``InstrumentView``."""

from __future__ import annotations

import importlib
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest
from click.testing import CliRunner

from testerkit.api.schemas import _instruments_from_step_rows
from testerkit.cli import data_cmd
from testerkit.cli.root import main
from testerkit.data.backends._row_helpers import build_run_metadata
from testerkit.data.channels.models import ChannelDescriptor
from testerkit.data.files.models import FileArtifactMetadata
from testerkit.data.live_channels import descriptor_from_registry
from testerkit.data.models import UUT, TestRun
from testerkit.data.schema_dispatch import SchemaVersionRefused, dispatch
from testerkit.data.schema_versions import SchemaStore
from testerkit.grafana.server import _IPC_STAMPS, _read_ipc_files, create_connection


def test_no_instrument_source_is_null_not_empty() -> None:
    assert ChannelDescriptor(channel_id="c").instrument_resource_name is None
    meta = FileArtifactMetadata(mime="text/plain", extension="txt", size_bytes=1)
    assert meta.instrument_resource_name is None
    live = descriptor_from_registry(
        {"channel_id": "c", "session_id": "s", "instrument_resource_name": ""}
    )
    assert live.instrument_resource_name is None


def test_batch_save_sets_profile_id_from_the_run_profile() -> None:
    run = TestRun(uut=UUT(serial="SN1"), profile="bench_a")
    assert build_run_metadata(run)["profile_id"] == "bench_a"
    assert build_run_metadata(TestRun(uut=UUT(serial="SN2")))["profile_id"] is None


def test_instrument_view_exposes_the_new_instrument_fields() -> None:
    (view,) = _instruments_from_step_rows(
        [
            {
                "instruments": [
                    {
                        "role": "dmm",
                        "connected": True,
                        "identity_source": "declared",
                        "cal_source": "instrument",
                    }
                ]
            }
        ]
    )
    assert view.connected is True
    assert view.identity_source == "declared"
    assert view.cal_source == "instrument"


# ── Older-epoch readers refuse ──────────────────────────────────────────────

GOLDEN = Path(__file__).parent / "golden"


def test_data_promote_refuses_a_0_1_run_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = tmp_path / "proj" / "data" / "runs" / "runs" / "2026-07-02"
    runs.mkdir(parents=True)
    shutil.copy(GOLDEN / "schema_v0_1" / "runs.parquet", runs / "old.parquet")
    shutil.copy(GOLDEN / "schema_v0_2" / "runs.parquet", runs / "new.parquet")
    project = SimpleNamespace(data_dir="data")
    monkeypatch.setattr(
        importlib.import_module("testerkit.connect"),
        "_find_project_config",
        lambda: (tmp_path / "proj", project),
    )
    monkeypatch.setattr(data_cmd, "_global_data_dir", lambda: tmp_path / "global")

    result = CliRunner().invoke(main, ["data", "promote", "--dry-run"])

    assert result.exit_code == 0, result.output
    assert "old.parquet: refused" in result.output
    assert "unsupported schema version" in result.output
    assert "1 run(s) refused" in result.output
    assert "new.parquet" not in result.output


def test_grafana_reads_only_current_stamp_files(tmp_path: Path) -> None:
    runs = tmp_path / "runs" / "2026-07-02"
    runs.mkdir(parents=True)
    shutil.copy(GOLDEN / "schema_v0_1" / "runs.parquet", runs / "old.parquet")
    shutil.copy(GOLDEN / "schema_v0_2" / "runs.parquet", runs / "new.parquet")

    with pytest.warns(UserWarning, match="old.parquet"):
        conn = create_connection(tmp_path)
    try:
        columns = {d[0] for d in conn.execute("SELECT * FROM measurements LIMIT 0").description}
    finally:
        conn.close()
    # A 0.1 file would union its old columns into the view.
    assert "part_definition" in columns
    assert "station_id" not in columns


def test_grafana_skips_0_1_event_files(tmp_path: Path) -> None:
    events = tmp_path / "events"
    events.mkdir()
    shutil.copy(GOLDEN / "schema_v0_1" / "events.arrow", events / "old.arrow")
    shutil.copy(GOLDEN / "schema_v0_2" / "events.arrow", events / "new.arrow")

    with pytest.warns(UserWarning, match="old.arrow"):
        table = _read_ipc_files(events, _IPC_STAMPS["events"])

    assert table is not None
    assert table.num_rows == 110  # the 0.2 golden only; the 0.1 file adds none


def test_envelope_0_1_is_refused() -> None:
    with pytest.raises(SchemaVersionRefused):
        dispatch(SchemaStore.EVENTS_ENVELOPE, "0.1")
    dispatch(SchemaStore.EVENTS_ENVELOPE, "0.2")
