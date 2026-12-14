"""Two sites contending for one shared instrument wait for each other, then both proceed.

The instrument is a fake driver class (no hardware) that is not ``mock: true``, so the
orchestrator serves it through the instrument server and the sites reserve it there.
"""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
import time

import yaml

HOLD_SECONDS = 1.5

DRIVER = """
class FakeInstrument:
    def __init__(self, resource=""):
        self.resource = resource

    def connect(self):
        pass

    def disconnect(self):
        pass

    def read(self):
        return 1.0
"""

TEST = f"""
import os
import time


def test_hold(dmm, psu):
    start = time.time()
    dmm.read()
    psu.read()
    time.sleep({HOLD_SECONDS})
    with open(os.environ["HOLD_LOG"], "a") as f:
        f.write(f"{{start}} {{time.time()}}\\n")
"""


def test_two_sites_wait_for_one_shared_instrument(tmp_path):
    (tmp_path / "fakedrv.py").write_text(DRIVER)
    (tmp_path / "test_hold.py").write_text(textwrap.dedent(TEST))
    # Role names sort opposite to their resources: a step must still reserve in resource order.
    station = {
        "name": "Shared",
        "instruments": {
            "dmm": {"type": "dmm", "driver": "fakedrv.FakeInstrument", "resource_name": "ZZZ::2"},
            "psu": {"type": "psu", "driver": "fakedrv.FakeInstrument", "resource_name": "AAA::1"},
        },
    }
    fixture = {
        "connections": {
            "vout": {"instrument_role": "dmm", "instrument_channel": "1"},
            "vin": {"instrument_role": "psu", "instrument_channel": "1"},
        },
        "sites": [{"name": "left"}, {"name": "right"}],
    }
    (tmp_path / "station.yaml").write_text(yaml.safe_dump(station))
    (tmp_path / "fixture.yaml").write_text(yaml.safe_dump(fixture))
    log = tmp_path / "hold.log"
    env = {
        **os.environ,
        "HOLD_LOG": str(log),
        "PYTHONPATH": os.pathsep.join([str(tmp_path), os.environ.get("PYTHONPATH", "")]),
    }
    started = time.monotonic()
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            str(tmp_path / "test_hold.py"),
            f"--fixture={tmp_path / 'fixture.yaml'}",
            f"--station={tmp_path / 'station.yaml'}",
            "--uut-serials=SN-A,SN-B",
            "-p",
            "no:cacheprovider",
        ],
        capture_output=True,
        text=True,
        timeout=120,
        env=env,
    )
    elapsed = time.monotonic() - started
    assert result.returncode == 0, f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    spans = sorted(tuple(map(float, line.split())) for line in log.read_text().splitlines())
    assert len(spans) == 2
    # The second site waited for the first to release: the holds do not overlap.
    assert spans[1][0] >= spans[0][1] - 0.05
    assert elapsed >= 2 * HOLD_SECONDS
