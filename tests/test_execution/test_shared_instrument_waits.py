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
from pathlib import Path
from typing import NamedTuple
from uuid import uuid4

import pytest
import yaml

pytestmark = pytest.mark.xdist_group("test_shared_instrument_waits")

HOLD_SECONDS = 1.5

DRIVER = """
class FakeInstrument:
    def __init__(self, resource=""):
        self.resource = resource

    def connect(self):
        pass

    def disconnect(self):
        pass

    def reset_mock_state(self):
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


# Resource order is dmm, psu. The class holds psu and its test then takes dmm.
CLASS_HOLD_TEST = """
import time
import pytest

@pytest.mark.usefixtures("psu")
class TestHold:
    def test_method(self, dmm):
        time.sleep(1)

def test_both(dmm, psu):
    time.sleep(1)
"""


class _TwoSiteRun(NamedTuple):
    result: subprocess.CompletedProcess[str]
    log: Path
    elapsed: float


@pytest.fixture(scope="module")
def two_site_run(tmp_path_factory: pytest.TempPathFactory) -> _TwoSiteRun:
    """One run of two sites over one shared dmm and psu: the first test holds both for a
    while, the others hold the psu in a class and then take the dmm."""
    tmp_path = tmp_path_factory.mktemp("two_site_run")
    (tmp_path / "fakedrv.py").write_text(DRIVER)
    (tmp_path / "test_hold.py").write_text(textwrap.dedent(TEST))
    (tmp_path / "test_class_hold.py").write_text(CLASS_HOLD_TEST)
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
    try:
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                str(tmp_path / "test_hold.py"),
                str(tmp_path / "test_class_hold.py"),
                f"--fixture-definition={tmp_path / 'fixture.yaml'}",
                f"--station-definition={tmp_path / 'station.yaml'}",
                f"--uut-serial-numbers=SN-{uuid4().hex[:8]}-A,SN-{uuid4().hex[:8]}-B",
                "-p",
                "no:cacheprovider",
            ],
            capture_output=True,
            text=True,
            timeout=120,
            env=env,
        )
    except subprocess.TimeoutExpired:
        pytest.fail("the two sites wait on each other")
    return _TwoSiteRun(result, log, time.monotonic() - started)


def test_two_sites_wait_for_one_shared_instrument(two_site_run: _TwoSiteRun) -> None:
    result, log, elapsed = two_site_run
    assert result.returncode == 0, f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    spans = sorted(tuple(map(float, line.split())) for line in log.read_text().splitlines())
    assert len(spans) == 2
    # The second site waited for the first to release: the holds do not overlap.
    assert spans[1][0] >= spans[0][1] - 0.05
    assert elapsed >= 2 * HOLD_SECONDS


def test_two_sites_do_not_deadlock_on_a_class_hold(two_site_run: _TwoSiteRun) -> None:
    """Two real site processes share both instruments and both finish."""
    text = two_site_run.result.stdout
    assert two_site_run.result.returncode == 0, text
    assert "site[0]: PASS" in text and "site[1]: PASS" in text, text
