"""Two xdist workers of one launched run record the same channel: nothing is lost (#198)."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path
from uuid import UUID, uuid4

import pyarrow as pa

from testerkit.data.backends.parquet import load_ref
from testerkit.data.channels.client import channel_query_client
from testerkit.data.data_dir import channels_folder, resolve_data_dir
from testerkit.data.event_store import EventStore
from testerkit.data.ref import parse_channel_uri

_TEST = """
import os

from testerkit import channels

NAME = "{name}"


def test_record(observe):
    first = 100 * int(os.environ["PYTEST_XDIST_WORKER"][2:])
    with channels.stream(NAME) as recording:
        observe(NAME, recording)
        for x in range(first, first + 5):
            recording.write(float(x))
"""

_BY_WORKER = [[0.0, 1.0, 2.0, 3.0, 4.0], [100.0, 101.0, 102.0, 103.0, 104.0]]


def test_every_sample_of_both_workers_is_kept(tmp_path: Path) -> None:
    name = f"ch_{uuid4().hex}"
    session_id = str(uuid4())
    (tmp_path / "pytest.ini").write_text("[pytest]\n")
    (tmp_path / "test_record.py").write_text(_TEST.format(name=name))
    # The environment a launcher gives its run: one session for every worker.
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTEST_XDIST_")}
    env["_TESTERKIT_SESSION_ID"] = session_id
    run = subprocess.run(
        [
            sys.executable, "-m", "pytest", "test_record.py", "-n", "2", "--dist", "each",
            f"--data-dir={resolve_data_dir()}", f"--uut-serial-number={uuid4().hex}",
            "-p", "no:cacheprovider", "-p", "no:randomly",
        ],
        cwd=tmp_path, env=env, capture_output=True, text=True, timeout=180,
    )  # fmt: skip
    assert run.returncode == 0, run.stdout + run.stderr

    channels_dir = channels_folder(resolve_data_dir())

    # On disk: each worker's own files, holding all its samples.
    on_disk: dict[str, list[float]] = {}
    for path in sorted(channels_dir.glob(f"*/{name}_*.arrow")):
        with pa.ipc.open_stream(path) as reader:
            table = reader.read_all()
        writer = table.schema.metadata[b"testerkit.writer_key"].decode()
        assert f"-{writer[:8]}_" in path.name
        on_disk.setdefault(writer, []).extend(table["value"].to_pylist())
    assert sorted(sorted(values) for values in on_disk.values()) == _BY_WORKER

    events = EventStore.get_shared()
    links = _wait(
        lambda: [
            e["value"]
            for e in events.events(session_id=UUID(session_id))
            if e["event_type"] == "output.recorded"
            and e["name"] == name
            # The link of the closed recording; the one saved at observe() has no count yet.
            and parse_channel_uri(e["value"]).sample_count is not None
        ],
        2,
    )
    with channel_query_client(channels_dir) as client:
        # In queries: both workers' samples.
        values = _wait(lambda: client.query(name, session_id=session_id)["value"].to_pylist(), 10)
        assert sorted(values) == _BY_WORKER[0] + _BY_WORKER[1]
        # In links: each worker's link names its writer and reads its own samples.
        assert {parse_channel_uri(link).writer_key for link in links} == {
            writer[:8] for writer in on_disk
        }
        linked = [load_ref(link, channel_store=client)["value"].to_pylist() for link in links]
    assert sorted(linked) == _BY_WORKER


def _wait(read, length: int) -> list:
    deadline = time.monotonic() + 20
    while len(result := read()) < length and time.monotonic() < deadline:
        time.sleep(0.05)
    return result
