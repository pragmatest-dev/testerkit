# Your own test runner

You have a program of your own that decides what to test: a production system, a LabVIEW front panel or a Python script. This page shows how it can work with TesterKit without giving up its place.

> **Draft note, remove before publishing.** Run on 0.7.2 (main `87c5dabd`), 2026-12-23. WAITS: fixes branch (issue 9).

## Choose how much to hand over

| You want | Use |
|---|---|
| Your program to start tests written for TesterKit | [The HTTP request](#start-tests-from-your-program), from any language |
| Your program to run the test, with TesterKit's bench and results | [`connect()` and the results client](#run-the-test-yourself), in Python |
| Only to save results you already have | [Results from LabVIEW, TestStand and scripts](results-from-other-tools.md) |

If you are starting fresh, take the first. You keep limits, sequences, prompts, cleanup and live screens, and your program only says when and for which unit.

## Start tests from your program

Start `testerkit serve` in the project folder. Then send:

```bash
curl -X POST http://127.0.0.1:8000/api/runs \
  -H "Content-Type: application/json" \
  -d '{"uut_serial_number": "PB-0021", "sequence": "power_board"}'
```

```text
{"run_id": "764be443-20a4-4d7b-8065-bf34277fda76", "status": "running", "live_url": "http://127.0.0.1:8000/live/764be443-…"}
```

The answer comes at once. The run goes on, so ask until it has ended:

```bash
curl http://127.0.0.1:8000/api/runs/764be443-20a4-4d7b-8065-bf34277fda76/status
```

```text
{"status": "ended", "outcome": "passed", "message": null, "progress_pct": 100, "current_step": "power_off", …}
```

The readings are at `/api/runs/<run_id>/measurements`.

> **Check for `"outcome": "passed"`, not for `"ended"`.** A run that never started has ended too. Its outcome is `null`:

```text
{"status": "ended", "outcome": null, "message": "launch ended before a run started: pytest exit 4 (usage error)", …}
```

A misspelled field is refused, so it can't be lost without notice: `serial: Extra inputs are not permitted`. All fields are in the [HTTP reference](../reference/runtime/api.md).

## Run the test yourself

In Python, [`connect()`](../run-and-operate/interactive-sessions.md) gives you the instruments, and the results client judges and saves the readings:

```python
# scripts/own_runner.py
from testerkit import TesterKitClient, connect

client = TesterKitClient()

with connect("bench_1") as station:
    psu, dmm = station.instrument("psu"), station.instrument("dmm")
    run = client.start_run(uut_serial="PB-0030", station_definition="bench_1")
    try:
        with run.step("output_voltage") as step:
            for vin in (4.0, 5.0, 5.5):
                psu.set_voltage(vin)
                psu.enable_output()
                with step.vector(vin=vin) as vector:
                    vector.measure("output_voltage", dmm.measure_dc_voltage(), unit="V", low=3.2, high=3.4)
    finally:
        psu.disable_output()
        result = run.finish()

print(result.outcome, result.id)
```

```bash
PYTHONPATH=. python scripts/own_runner.py
testerkit show ab952a77-3a4c
```

```text
  UUT Serial: PB-0030
  Outcome: failed

Measurements:
  output_voltage: 3.29 V [passed]  limit 3.2 to 3.4  at vin=5.5
  output_voltage: 3.29 V [passed]  limit 3.2 to 3.4  at vin=5
  output_voltage: 2.99 V [failed]  limit 3.2 to 3.4  at vin=4
```

Everything else is now your program's work: the order of steps, retries, prompts and stopping.

## Good to know

- **There is no bridge to OpenHTF.** Move its tests over, or save its results with the client.
- **Give the runs that count a [phase](../fundamentals/phases.md).** Without `test_phase`, a run is saved as `development` and stays out of production numbers. For real units write `start_run(..., test_phase="production")`, and declare that name in `testerkit.yaml`.
- **Your own runner isn't checked.** Phase rules, calibration and the instrument's identity against production needs are checked when pytest runs the test, not here.
- **Only one program can use an instrument at a time.** Leave the `with` block before you start a TesterKit run on the same bench.
- **Your program and TesterKit on different PCs?** Read [Who can reach TesterKit](../run-and-operate/who-can-reach-testerkit.md) first. The request has no password.

OPEN: the published docs also describe the test harness, a class that runs a function over a list of vectors. Outside pytest it needs about 25 lines of event code before anything is saved, and the saved run has no project or phase. Leave it out here, or make it simpler first?

WAITS: phases. Today a run sent without a phase has none, and counts in the metrics unless you filter.
