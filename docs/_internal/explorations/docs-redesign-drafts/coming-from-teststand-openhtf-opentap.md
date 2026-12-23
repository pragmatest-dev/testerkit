# Coming from TestStand, OpenHTF or OpenTAP

You already have tests that work. This page translates your words into TesterKit's, says what you'd miss, and gives an order for moving that keeps the line running.

> **Draft note, remove before publishing.** Checked against main `87c5dabd` (TesterKit 0.7.2), run 2026-12-23. Outputs are trimmed to the lines that matter. The other tools were not run. What is said about them comes from the linked public pages, opened on 2026-12-23.

## Your words here

| TesterKit | TestStand | OpenHTF | OpenTAP |
|---|---|---|---|
| [sequence](../build-tests/sequences.md), a YAML file | sequence file | `Test` with its phases | test plan |
| step, a pytest test | step and its code module | phase | test step |
| `verify` with a limit | step with limits | measurement with a validator | a verdict set by the step |
| `psu`, `dmm` from the [station file](../set-up-the-bench/stations.md) | your code or a driver session | plug | instrument |
| UUT | UUT | DUT | DUT |
| [site](../fundamentals/sessions-and-runs.md#test-several-units-at-once) | test socket | | |
| [profile](../build-tests/profiles.md) | | | external parameters come closest |
| saved for you, or [exported](../reference/cli.md) | report and database options | output callbacks | result listener |

Three words mean something else here:

- **Phase.** In OpenHTF a phase is one block of a test. Here that's a step, and a [phase](../fundamentals/phases.md) says what the run is for, such as `production`.
- **Station.** In OpenHTF it's a group of tests with the same name. Here it's the bench with its instruments.
- **Fixture.** Here it's either what holds the board or a pytest argument. See [Parts, stations and fixtures](../fundamentals/parts-stations-and-fixtures.md).

## What they do better

- **TestStand** is a finished product with a [vendor behind it](https://www.ni.com/en/shop/electronic-test-instrumentation/application-software-for-electronic-test-and-instrumentation-category/what-is-teststand.html). It runs LabVIEW, C/C++, .NET and Python code side by side, has operator screens, and packs a whole system into one installer. Its [user groups](https://download.ni.com/support/manuals/373436f.pdf) (chapter 7) decide who may run a sequence and who may change it.
- **OpenHTF** is a [small Python library](https://github.com/google/openhtf). A test is one Python program, with no files to learn beside it.
- **OpenTAP** has [graphical editors](https://doc.opentap.io/User%20Guide/Editors/Readme.html) for test plans, and a package manager that installs [versioned plugins](https://doc.opentap.io/User%20Guide/Introduction/Readme.html). Plugins can be written in C# or Python.

TesterKit is younger than all three and still [alpha](what-testerkit-is.md).

## What has no equal here

| You may be used to | Here |
|---|---|
| A graphical sequence editor | You edit YAML in a text editor. |
| Operator, technician and developer accounts | None. Everyone who can open the screens can do everything. Git decides who changes a limit. |
| A tool that builds an installer | None. A station gets the project with git and TesterKit with `pip`. |
| A stop button in the operator UI | None yet. Cancel a prompt, or see [Stop a run safely](../run-and-operate/stop-a-run-safely.md). |
| A check that the unit passed the previous station | None. If your line needs it, ask your own system from a test before the first measurement. |
| LabVIEW VIs as steps | None. A step is a Python function. |

If one of these is a must, stay where you are for now, or use TesterKit for the results only.

## Keep your old tests running

You don't have to move everything, or anything at once. A few lines of Python send a result from any other program to TesterKit. Then old and new stations are in one list:

```python
# send.py
from testerkit import TesterKitClient

client = TesterKitClient()
run = client.start_run(uut_serial="PB-0042", station_definition="old_bench")
with run.step("output_voltage") as step:
    step.measure("v_rail", 3.31, unit="V", low=3.2, high=3.4)
run.finish()
```

```text
  UUT Serial: PB-0042
  Station: old_bench
  Outcome: passed

Measurements:
  v_rail: 3.31 V [passed]  limit 3.2 to 3.4
```

- **From OpenHTF,** call it where you handle the finished test record. There is no ready-made adapter.
- **From LabVIEW, TestStand or OpenTAP,** start such a script after each unit and hand it the results.
- **From a spreadsheet,** read the rows with Python and send one run for each unit. `testerkit show <run_id> -f csv` gives the readings back as a spreadsheet. `testerkit export` doesn't work for runs sent this way.

TesterKit judges the value against the limits you send. It doesn't run or check the old test.

## An order that works

1. **Send results from the old tests.** Nothing on the line changes, and you learn whether the operator UI helps you.
2. **Pick one short test that changes often.** Not the largest one.
3. **Bring your drivers.** A Python class that talks to the instrument can be used as it is: name it in the [station file](../set-up-the-bench/stations.md). An OpenHTF plug or a PyVISA script is most of the way there.
4. **Write the measurement as a pytest test** with `verify`, and use the same names for the readings as before.
5. **Put the limits in a sequence,** so people who don't write Python can change them.
6. **Run old and new on the same units.** Compare the readings, not only passed and failed. Move on when they agree.
7. **Then declare [production](../run-and-operate/production-runs.md),** and retire the old test.

## Good to know

- **A failed limit ends that step.** The code after the failing `verify` doesn't run. Whether the next step runs is [your choice](../build-tests/order-dependencies-and-stopping.md).
- **Order isn't implied by a result.** If a later step needs an earlier one to pass, you say so in the sequence.
- **Failed and errored are separate,** as in OpenHTF and OpenTAP: a broken test isn't a bad unit. See [Outcomes](../fundamentals/outcomes.md).

## Open

- OPEN: Results sent with `TesterKitClient` don't appear in the list while TesterKit's background service is running (issue 4), and a step that raises an error is saved as passed (issue 126). Step 1 of the order needs both fixed.
- OPEN: The TestStand user groups are cited from NI's 2012 manual, the newest one that could be read. NI's current online help didn't load. Check before publishing.
- WAITS: `testerkit stop <run>` (decided 2026-12-19; issue 124). The table then says: "None yet. Cancel a prompt, or use `testerkit stop <run>` in any terminal."
- OPEN: Does the operator UI get a Stop button? No ruling was found.

## Next

[Quickstart](quickstart.md)
