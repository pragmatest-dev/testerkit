"""Synthetic data folders for the scale suite, written by the official writers.

Runs go through ``ParquetBackend.save_test_run``, events through ``EventLog``,
channel samples through ``ChannelStore`` (no daemon) and artifacts through
``FileStore``. A dataset is generated once and cached under ``.tmp/scale-data``
(never the repo's ``data/``); at most ``MAX_WORKERS`` processes write at a time.
"""

from __future__ import annotations

import json
import multiprocessing as mp
import os
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

REPO = Path(__file__).resolve().parents[2]  # tests/scale/dataset.py -> repo root
ROOT = Path(os.environ.get("TESTERKIT_SCALE_DIR", REPO / ".tmp" / "scale-data"))
MAX_WORKERS = 4  # owner load limit: never more than 4 processes
RUNS_PER_SESSION = 50
RUNS_PER_DAY = 100  # constant density: a 7-day window holds ~700 runs at every size
LAYOUT = 3  # bump to regenerate cached folders when the generator changes
PARTS = [f"part_{i:02d}" for i in range(20)]
STATIONS = [f"bench_{i:02d}" for i in range(5)]


def dataset_dir(label: str) -> Path:
    return ROOT / label


def run_uuid(i: int) -> UUID:
    # ``i`` in the leading 32 bits: the 8-char id prefix the UI matches on is unique per run.
    return UUID(int=(i << 96) | 0x5CA1E)


def started_at(i: int, total: int) -> datetime:
    """Run ``i`` of ``total``: ``RUNS_PER_DAY`` runs a day, the last one ending today."""
    seconds_per_run = 86400 / RUNS_PER_DAY
    end = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    return end - timedelta(seconds=(total - i) * seconds_per_run)


def build_run(i: int, total: int, session: UUID | None = None):
    from testerkit.data.models import UUT, Measurement, Outcome, TestRun, TestStep, TestVector

    start = started_at(i, total)
    failed = i % 17 == 0
    outcome = Outcome.FAILED if failed else Outcome.PASSED

    def meas(name: str, value: float, lo: float, hi: float) -> Measurement:
        ok = lo <= value <= hi
        return Measurement(
            name=name,
            value=value,
            unit="V",
            limit_low=lo,
            limit_high=hi,
            outcome=Outcome.PASSED if ok else Outcome.FAILED,
        )

    v = 3.3 + ((i % 11) - 5) * 0.004 + (0.5 if failed else 0.0)
    return TestRun(
        run_id=run_uuid(i),
        session_id=session or uuid4(),
        started_at=start,
        ended_at=start + timedelta(seconds=45),
        uut=UUT(uut_serial_number=f"SN{i:07d}", uut_part_number=PARTS[i % len(PARTS)]),
        station_definition=STATIONS[i % len(STATIONS)],
        part_definition=PARTS[i % len(PARTS)],
        test_phase="production",
        outcome=outcome,
        steps=[
            TestStep(
                name="power",
                outcome=outcome,
                vectors=[
                    TestVector(
                        index=0,
                        outcome=outcome,
                        measurements=[
                            meas("vout", v, 3.0, 3.6),
                            meas("ripple", 0.01 + (i % 5) * 0.002, 0.0, 0.05),
                        ],
                    )
                ],
            ),
            TestStep(
                name="load",
                outcome=Outcome.PASSED,
                vectors=[
                    TestVector(
                        index=0,
                        outcome=Outcome.PASSED,
                        measurements=[meas("iout", 1.0 + (i % 9) * 0.05, 0.0, 2.0)],
                    )
                ],
            ),
        ],
    )


def _write_slice(args: tuple[str, int, int, int]) -> int:
    """One worker: runs, events, channel samples and a file for ``[start, stop)``."""
    data_dir_s, start, stop, total = args
    from testerkit.data.backends.parquet import ParquetBackend
    from testerkit.data.channels.store import ChannelStore
    from testerkit.data.event_log import EventLog
    from testerkit.data.events import (
        RunEnded,
        RunMaterialized,
        RunStarted,
        SessionEnded,
        SessionStarted,
    )
    from testerkit.data.files.store import FileStore

    data_dir = Path(data_dir_s)
    backend = ParquetBackend(data_dir=data_dir)
    first = start - start % RUNS_PER_SESSION
    for s0 in range(first, stop, RUNS_PER_SESSION):
        lo, hi = max(s0, start), min(s0 + RUNS_PER_SESSION, stop)
        if lo >= hi:
            continue
        session = uuid4()
        log = EventLog(data_dir / "events", session)
        channels = ChannelStore(data_dir, session, flush_threshold=100)
        channels.open()
        log.emit(SessionStarted(session_id=session))
        for i in range(lo, hi):
            run = build_run(i, total, session)
            backend.save_test_run(run)
            rid = run.run_id
            log.emit(
                RunStarted(
                    session_id=session, run_id=rid, station_definition=run.station_definition
                )
            )
            log.emit(
                RunEnded(
                    session_id=session,
                    run_id=rid,
                    outcome=str(run.outcome.value if run.outcome else "passed"),
                )
            )
            log.emit(
                RunMaterialized(
                    session_id=session,
                    run_id=rid,
                    materializer="parquet",
                    destination="",
                    derived=True,
                )
            )
            channels.write_many("scale.vout", [3.3 + 0.001 * k for k in range(5)])
        log.emit(SessionEnded(session_id=session))
        log.close()
        channels.close()
        with FileStore(_data_dir=data_dir) as files:
            files.write("trace", b"x" * 256, session_id=str(session))
    return stop - start


def ensure_dataset(label: str, n: int, workers: int = MAX_WORKERS) -> Path:
    """Generate (once) and return the data dir holding ``n`` runs."""
    root = dataset_dir(label)
    data_dir = root / "data"
    marker = root / "generated.json"
    if marker.exists():
        made = json.loads(marker.read_text())
        if made.get("runs") == n and made.get("layout") == LAYOUT:
            return data_dir
    shutil.rmtree(root, ignore_errors=True)  # an interrupted generation: start clean
    data_dir.mkdir(parents=True, exist_ok=True)
    chunk = max(RUNS_PER_SESSION, (n // (workers * 8)) // RUNS_PER_SESSION * RUNS_PER_SESSION)
    jobs = [(str(data_dir), s, min(s + chunk, n), n) for s in range(0, n, chunk)]
    ctx = mp.get_context("spawn")
    with ctx.Pool(min(workers, MAX_WORKERS)) as pool:
        done = sum(pool.imap_unordered(_write_slice, jobs))
    assert done == n, (done, n)
    marker.write_text(
        json.dumps({"runs": n, "layout": LAYOUT, "generated_at": datetime.now(UTC).isoformat()})
    )
    return data_dir
