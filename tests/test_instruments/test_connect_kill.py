"""``kill`` on a script that uses ``connect()`` stops it as Ctrl-C does (Y301)."""

from __future__ import annotations

import subprocess
import sys
import textwrap
import time
from pathlib import Path
from uuid import uuid4

import pytest

from testerkit.data.data_dir import resolve_data_dir

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="Windows has no kill signal")

DRIVER = """
def log(line):
    with open("calls.log", "a") as out:
        out.write(line + "\\n")

class Psu:
    def __init__(self, resource=None, **kwargs):
        pass

    def on(self):
        log("on")

    def off(self):
        log("off")

    def disconnect(self):
        log("disconnect")
"""

WITH_BLOCK = """
with testerkit.connect("bench", data_dir=DATA) as station:
    psu = station.instrument("psu")
    psu.on()
    try:
        ready()
    finally:
        psu.off()
log("went on")
"""

WITHOUT_WITH = """
station = testerkit.connect("bench", data_dir=DATA)
psu = station.instrument("psu")
psu.on()
try:
    ready()
finally:
    psu.off()
log("went on")
"""


@pytest.mark.parametrize("body", [WITH_BLOCK, WITHOUT_WITH], ids=["with", "without_with"])
def test_kill_runs_the_scripts_finally_before_the_instrument_closes(
    tmp_path: Path, body: str
) -> None:
    (tmp_path / "testerkit.yaml").write_text("name: demo\n")
    (tmp_path / "stations").mkdir()
    (tmp_path / "stations" / "bench.yaml").write_text(
        "name: bench\ninstruments:\n"
        f"  psu: {{type: psu, driver: sim_{tmp_path.name}.Psu, resource_name: 'SIM::{uuid4()}'}}\n"
    )
    (tmp_path / f"sim_{tmp_path.name}.py").write_text(DRIVER)
    header = textwrap.dedent(
        f"""
        import pathlib, time
        import testerkit
        from sim_{tmp_path.name} import log

        DATA = pathlib.Path({str(resolve_data_dir())!r})

        def ready():
            pathlib.Path("ready").write_text("x")
            time.sleep(30)
        """
    )
    (tmp_path / "script.py").write_text(header + body)

    script = subprocess.Popen([sys.executable, "script.py"], cwd=tmp_path)
    try:
        deadline = time.monotonic() + 30
        while not (tmp_path / "ready").exists():
            assert script.poll() is None and time.monotonic() < deadline
            time.sleep(0.05)
        script.terminate()
        code = script.wait(timeout=30)
    finally:
        if script.poll() is None:
            script.kill()
            script.wait()

    assert (tmp_path / "calls.log").read_text().split() == ["on", "off", "disconnect"]
    assert code != 0


def test_a_handler_the_script_set_first_stays_in_charge(tmp_path: Path) -> None:
    (tmp_path / "script.py").write_text(
        textwrap.dedent(
            """
            import signal
            from testerkit.signals import register_cleanup

            signal.signal(signal.SIGTERM, lambda *_: print("mine"))
            register_cleanup("s", lambda: print("closed"))
            signal.raise_signal(signal.SIGTERM)
            print("went on")
            """
        )
    )
    done = subprocess.run(
        [sys.executable, "script.py"], cwd=tmp_path, capture_output=True, text=True, timeout=30
    )
    assert done.stdout.split() == ["mine", "went", "on", "closed"]
