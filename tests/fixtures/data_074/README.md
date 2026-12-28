# A data folder written by testerkit 0.7.4

`data/` was saved by the released testerkit 0.7.4 (from PyPI).
`tests/test_data/test_upgrade_from_074.py` opens a copy of it with today's code. Do not edit the
files or write them again with a newer release: their point is that 0.7.4 wrote them.

It holds a pytest run of one board (`SN-A1`), a two-site pytest launch (`SN-B1`, `SN-B2`) and a
run saved with `TesterKitClient` (`SN-C1`): passing and failing limits, a sweep, a channel
recorded in three segment files, operator prompts, observed and saved files.

## Left out

Only files TesterKit builds again or that belong to a running daemon: the DuckDB indexes and
their `.wal` files, `_epochs.json`, and the daemons' lock, pid, port, state and log files.
The pre-commit hook added a final newline to each `*.meta.json`; nothing else differs from
what was saved.

0.7.4 saves no run configuration file, so there is none here.

## How it was made

The files hold no path, user, time zone or host of the machine that made them: everything ran in
its own mount and hostname namespaces, on a made-up path (`/srv/bench`) and hostname
(`bench-pc`), in UTC. Saved runs record the operating system release, so a `sitecustomize.py`
in the throwaway environment gave a made-up one (`6.0.0`).

Put the files below in `$SRC/proj`, save this as `gen.sh` with `SRC` set to that folder, and run
`unshare -Urm -u bash gen.sh` from `$SRC` (Linux; `uv` on the `PATH`):

```bash
set -e
mount -t tmpfs none /srv
mkdir /srv/bench
mount --bind "$SRC" /srv/bench
hostname bench-pc
export TZ=UTC
W=/srv/bench
mkdir -p $W/home $W/tmp
cd $W
uv venv $W/.venv -q
uv pip install -q --python $W/.venv/bin/python testerkit==0.7.4 pytest-xdist
echo 'import platform; platform.release = lambda: "6.0.0"' > "$(echo $W/.venv/lib/python*/site-packages)/sitecustomize.py"
cd $W/proj
R="env -i PATH=$W/.venv/bin:/usr/bin:/bin HOME=$W/home TESTERKIT_HOME=$W/home TMPDIR=$W/tmp TZ=UTC CI=true"
T="$W/.venv/bin/python -m pytest -p no:cacheprovider tests --station=stations/bench.yaml --mock-instruments --operator demo --test-phase production --auto-confirm"
$R $T --fixture=single --uut-serial SN-A1 || true    # one test fails on purpose
$R $T --fixture=dual --uut-serials 0=SN-B1,1=SN-B2 || true
$R $W/.venv/bin/python report.py
sleep 8
$R $W/.venv/bin/testerkit daemon stop
```

Then `events/`, `channels/`, `files/` and `runs/` were copied from `$SRC/proj/data`, without the
files listed under "Left out".

`testerkit.yaml`:

```yaml
name: fixture-074
data_dir: data
channels:
  writer_flush_threshold: 10
```

`stations/bench.yaml`:

```yaml
name: Bench
instruments:
  dmm:
    type: dmm
    mock: true
    mock_config:
      measure_voltage: 3.31
```

`fixtures/single.yaml`:

```yaml
connections:
  vout: {instrument_role: dmm, instrument_channel: "1", uut_pin: VOUT}
```

`fixtures/dual.yaml`:

```yaml
connections:
  vout: {instrument_role: dmm, instrument_channel: "1", uut_pin: VOUT}
sites:
  - name: left
  - name: right
    connections:
      vout: {instrument_channel: "2"}
```

`tests/test_board.py`:

```python
import time

import numpy as np
import pytest

from testerkit import Waveform, files
from testerkit.models.test_config import PromptConfig
from testerkit.prompts.core import ask


def test_setup(context, observe):
    context.configure("ambient", 23.0)
    assert ask(PromptConfig(message="Board seated?", prompt_type="confirm"))
    lux = ask(PromptConfig(message="Lux?", prompt_type="text"), stand_in="420")
    observe("lux", lux)


def test_rail_pass(dmm, verify):
    verify("vout", dmm.measure_voltage(), limit={"low": 3.135, "high": 3.465, "unit": "V"})


def test_ripple_fail(verify):
    verify("ripple", 0.120, limit={"high": 0.050, "unit": "V", "comparator": "LE"})


@pytest.mark.testerkit_sweeps([{"vin": [4.5, 5.0, 5.5]}])
def test_line_regulation(vin, measure, verify):
    measure("iin", vin / 50.0, limit={"high": 0.2, "unit": "A", "comparator": "LE"})
    verify("vout_line", 3.3 + (vin - 5.0) / 100, limit={"low": 3.2, "high": 3.4, "unit": "V"})


def test_capture(stream, observe):
    for i in range(15):
        if i in (5, 10):
            time.sleep(1.3)  # idle flush: a new channel segment file
        uri = stream("rail.current", i / 100.0, unit="A")
    observe("rail_current", uri)
    observe("scope", Waveform(Y=[0.0, 1.0, 0.0, -1.0] * 4, dt=1e-3))


def test_files(observe, tmp_path):
    report = tmp_path / "boot.txt"
    report.write_text("boot ok\n")
    observe("boot_log", report)
    observe("eeprom", b"\x01\x02\x03\x04")
    files.write("calibration", np.array([1.002, -0.004]))
```

`report.py`:

```python
from testerkit.client import TesterKitClient

run = TesterKitClient().start_run(
    uut_serial="SN-C1", station_definition="bench", operator="demo", test_phase="production"
)
with run.step("rail") as step:
    step.measure("vout", 3.29, unit="V", low=3.135, high=3.465)
    with step.vector(load=0.5) as vector:
        vector.measure("vdrop", 0.2, unit="V", high=0.1, comparator="LE")
run.finish()
```

0.7.4 under pytest does not apply the `channels:` setting above; the `time.sleep` calls are what
split the channel into three files.
