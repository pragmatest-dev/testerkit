"""``pytest`` records with the project's ``channels:`` settings, as ``connect()`` does."""

from __future__ import annotations

from uuid import uuid4

import pytest

from testerkit.data.data_dir import resolve_data_dir
from tests.test_execution.inner_run import INI, run_pytest


def test_a_pytest_run_uses_the_channel_settings_of_the_project(pytester: pytest.Pytester) -> None:
    channel = f"settings.{uuid4().hex[:8]}"
    data_dir = resolve_data_dir()
    pytester.makeini(INI)
    (pytester.path / "testerkit.yaml").write_text(
        f"name: demo\ndata_dir: {data_dir.as_posix()}\n"
        "channels:\n  writer_flush_threshold: 3\n  writer_flush_interval_seconds: 60\n"
    )
    pytester.makepyfile(
        test_inner=f"""
        from pathlib import Path

        import pyarrow as pa
        import pyarrow.ipc as ipc

        def test_inner(stream):
            for i in range(3):
                stream("{channel}", float(i))
            # The third sample fills the group, so it is on disk already.
            files = Path({str(data_dir)!r}).glob("channels/*/{channel}_*.arrow")
            assert sum(ipc.open_stream(pa.OSFile(str(f))).read_all().num_rows for f in files) == 3
        """
    )
    run_pytest(pytester).assert_outcomes(passed=1)
