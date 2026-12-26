# Outcomes

Every measurement, vector, step, and run carries an `Outcome` — one of seven values — or `None` if no verdict was ever rendered. This page explains what each value means, how a worse outcome on a child rolls up to the parent, and where each value gets stamped.

For the column-by-column shape of how outcomes land in parquet, see [parquet schema → outcome values](../../reference/data/parquet-schema.md). For the level hierarchy (measurement → vector → step → run) the cascade walks, see [step hierarchy](step-hierarchy.md).

## The severity ladder

Outcomes are ordered by severity. When a parent has multiple children, the parent's outcome is the worst child's outcome — and once a parent reaches a given level, a less-severe later child doesn't weaken it.

| Severity | Value | One-liner |
|---:|---|---|
| 7 | `ABORTED` | Process died, or was ended with `Ctrl-\`, before cleanup; rig state is unknown. |
| 6 | `TERMINATED` | Someone stopped the run; cleanup was attempted. It says nothing about whether cleanup worked. |
| 5 | `ERRORED` | Code blew up (not an assertion). |
| 4 | `FAILED` | A verdict ran and was violated. |
| 3 | `PASSED` | A verdict ran and was satisfied. |
| 2 | `DONE` | Code ran cleanly with no verdict — "I logged data". |
| 1 | `SKIPPED` | Explicit skip; the body didn't run. |
| — | `None` | Never judged at all. Treated as severity `-1` by the cascade. |

### Cascade rule

The cascade returns the higher-severity of the two. **Ties favor the current outcome** — once a parent reaches FAILED, an incoming FAILED leaves it unchanged. This matters when interpreting timestamps: the first FAILED stamp is the one that survives.

`None` participates with severity `-1`, so any real outcome wins against `None`.

## Verdict intent — what separates PASSED from DONE

The difference between PASSED and DONE on a step that ran cleanly: did the body *try* to judge?

A step has **verdict intent** if either fires during the test:

- A passing `assert` ran in the test body.
- A measurement with a `low` or `high` limit was recorded, by `verify` or by `measure`.

At step end, the plugin picks PASSED if the step had any verdict intent, DONE if not.

`measure` does not compare its value with the limit, but a `low` or `high` limit on it still counts as verdict intent. So `measure("v_rail", 9.9, limit={"low": 3.2, "high": 3.4, "unit": "V"})` records a DONE measurement, and the step is PASSED although the value is outside the limit. A limit from a sequence, a profile, a marker or the part spec counts in the same way. Use `verify` for a value that must be in range.

A prompt step in a sequence follows the same rule: its `limit:` is the verdict. With a `limit:` the step is PASSED when the operator's answer meets it and FAILED when it misses; a number is judged against `low` and `high`, a text or choice answer against a text `nominal`. Without a `limit:` the step is DONE, because the answer was recorded and nothing judged it. An operator Stop, cancel or timeout at a prompt lands TERMINATED. A test step with `retry:` whose test asks a prompt is not retried after a Stop, cancel or timeout.

An `action:` step in a sequence follows the same rule. It is not meant to judge, so it is DONE when nothing judged. When its code does judge (it takes `verify`, or an `assert` runs), the verdict counts as it does for a test step, and a warning, once per step, says to use `test:`.

So:

- Test body exits cleanly **with** verdict intent → **PASSED**.
- Test body exits cleanly **without** verdict intent → **DONE**.
- Test body raises `AssertionError` → **FAILED**.
- Test body raises anything else → **ERRORED**.
- Test body raises `pytest.skip.Exception` → **SKIPPED**.

## Setup and cleanup steps

The steps in a sequence's `setup:` and `cleanup:` lists get outcomes like any step, and they count in the run's outcome by the [severity ladder](#the-severity-ladder). A cleanup step that breaks makes the run ERRORED, and one that fails an assertion makes it FAILED.

- A setup step that fails or errors skips the setup steps after it and every step in `steps:`; they are recorded SKIPPED with the reason. The failed setup step's own outcome is what the run shows.
- Every cleanup step runs after a failure, an `on_fail: stop`, `pytest -x`, an operator stop or Ctrl-C, so a stopped run still records how its cleanup went. The steps in `steps:` that had not started stay not started.
- A cleanup step cannot say `on_fail: stop` or `requires:`; the file does not load.

How-to: [Set up and clean up](../../how-to/execution/sequences.md#set-up-and-clean-up).

## Three limit states for a `verify`

Whether a measurement is judged depends on its limit, and a `verify` can find one of three states:

| State | The value is | Outcome |
|---|---|---|
| A limit is configured | Judged against it | `PASSED` or `FAILED` |
| `name: null` under `limits:`, with or without a limit below it | Recorded, not judged, in every phase | `DONE` |
| Nothing is set | Decided by the run's phase | `ERRORED`, or `DONE` with one warning per measurement name for the run |

"Nothing is set" is `ERRORED` when the run's phase requires `verify_limit_configured` (on by default in every phase except `development`; `phases.<phase>.verify_limit_configured` in `testerkit.yaml` sets it), because a `verify` with no limit is a configuration mistake, not a unit that failed. The error names the measurement, the phase and the requirement, and says how to fix it. The yield views count an `ERRORED` run against yield today. A planned change leaves out a run that errored with nothing failed, and shows the number of such units beside the yield. In a phase that does not require it, the value is recorded and the step is `DONE`. See [`verify` with no limit](../../how-to/execution/limits.md#verify-with-no-limit--the-phase-decides) and [Phase requirements](../../reference/configuration.md#phase-requirements).

`measure` always records and never judges, so its measurement is `DONE` whatever the phase. Its step can still be PASSED (see [verdict intent](#verdict-intent--what-separates-passed-from-done)). A prompt step without a `limit:` is `DONE`, and a run where nothing was judged rolls up `DONE`.

## Empty readings and NaN

An empty reading (`None`) given to `verify` cannot be judged, with a limit, without one, or with `name: null`. The measurement is recorded `ERRORED` and `verify` raises, so the step is `ERRORED`, pytest reports the test as failed, and the step's message names the measurement and says what to check. It is an error, not a missed limit: `when: errored` retries it and `on_error` decides what a sequence does next. In a `for v in vectors:` loop it ends the loop, as any other error does, whatever `on_fail` says; the limits missed before it are still listed. `measure` records an empty reading as `DONE`. The results API for other test software records it as `ERRORED` when it has limits, and raises nothing.

`NaN` is a number that says there is no valid result, such as the rise time of a rail that never rises. It is `FAILED` against every limit, `NE` included, and `in limits[...]` is false for it. Infinity is compared as a number. Saved results keep `NaN` and infinity as numbers, and statistics leave them out. JSON that TesterKit sends writes them as the words `"NaN"`, `"Infinity"` and `"-Infinity"`; `null` means an empty reading.

## Work that did not run

```yaml
# sequences/flow.yaml
limits:
  v_rail: {low: 3.2, high: 3.4, unit: V}
steps:
  - {name: ok, test: tests/test_s.py::test_after}
  - name: wiring
    test: tests/test_s.py::test_wiring
    on_fail: stop                    # the run ends here when wiring fails
  - name: sweep
    test: tests/test_s.py::test_sweep
    sweeps: [{vin: [3.3, 5.0, 12.0]}]
  - {name: later, test: tests/test_s.py::test_after}
```

`wiring` fails its limit. The run row ends FAILED with `run_message` = ``run stopped after `wiring` failed (on_fail: stop)``, and every step and vector that never started still gets a record:

| Record | Outcome | Message |
|---|---|---|
| `ok` (step) | `passed` | none |
| `wiring` (step) | `failed` | none: a limit failure states no reason |
| `sweep` (step) | none | ``not started: run stopped after `wiring` failed (on_fail: stop)`` |
| `sweep` (vector, one per `vin`) | none | the same `not started: ...` text; `inputs` hold `vin` = 3.3, 5.0, 12.0 |
| `later` (step) | none | the same `not started: ...` text |

A record that never started has no outcome and no start time; the operator UI shows it as "Never Ran" ([step manifest](step-manifest.md#what-is-derived-from-the-plan)). A run that ends with no stated reason gives `not started: the run ended before it started`. While the run is still open the message is empty.

A step that is skipped is different: it has an outcome, `SKIPPED`, and a message that says why.

| Why it was skipped | Message |
|---|---|
| `pytest.skip("no golden unit on the bench")` | `no golden unit on the bench` |
| `@pytest.mark.skip(reason="no golden unit")` on the test | `no golden unit` |
| `skip: true` or `skip: "<reason>"` on a step in a sequence | `skipped by sequence buck` or `skipped by sequence buck: no load fitted` |
| `skip:` on a profile's `steps:` entry | `skipped by profile prod` or `skipped by profile prod: bench has no load` |
| `-k`, `-m` or a test path narrowed the step away | `not selected (narrowed by -k later)` |
| a step it `requires:` did not pass | `step 'after_wiring' requires 'wiring', which failed` |
| a step it `requires:` was skipped by a `skip:` of the sequence or profile | `step 'after_wiring' requires 'wiring', which was skipped` |

`requires:` is met only by `PASSED` or `DONE`. A requirement that is `FAILED`, `ERRORED`, `SKIPPED`, `TERMINATED` or never ran skips the step, and the message names the requirement and how it ended (`which failed`, `which errored`, `which was skipped`, `which was terminated`, `which did not run`). A narrowed-away step is decided before the run starts and records no vectors; a swept step skipped this way has one `SKIPPED` step record and no vector placeholders. The columns that carry these records are in the [parquet schema](../../reference/data/parquet-schema.md#records-for-work-that-did-not-run).

## The message on a record

Every step, vector and run record carries a nullable message (`step_message`, `vector_message`, `run_message`; `message` on `StepEnded`, `VectorEnded` and `RunEnded`). A record keeps a reason when one was stated, whatever its outcome:

| What ended the record | Message |
|---|---|
| `pytest.skip(...)`, `@pytest.mark.skip(reason=...)`, a `skip:` of a sequence or profile, a narrowed-away step, an unmet `requires:` | the skip text (above) |
| `assert x, "relay K3 did not close"` | the assertion's text, as pytest renders it (`relay K3 did not close` followed by `assert 1 == 2`) |
| any other exception | `ExcType: message`, with no traceback (`ValueError: bad reading`) |
| a cancelled or timed-out prompt | the cancel text |
| an instrument reached by name that is the wrong one or cannot connect | the mismatch or connect error text, as written |
| a step that never started | `not started: <run message>` |
| a measurement that missed its limit | none |
| a prompt step whose text or choice `limit:` the answer missed | the prompt's own text (`choice: answer 'green' is not as required (EQ 'red')`) |

A measurement that misses its limit has no message: the measurement and its limit are the explanation. TesterKit never writes a reason the code did not state.

For a swept step, an exception in one variant puts its message on that variant's vector record (`RuntimeError: supply tripped` on the `vin` = 5.0 vector); the step record has none.

The run record carries a message only when the run ends abnormally: operator Stop, a stop from outside (`stopped with Ctrl-C`, `stopped: the terminal was closed`, and the others in [When whatever started the run is gone](../../how-to/execution/multi-uut-testing.md#when-whatever-started-the-run-is-gone)), a crash outside any step, an `on_fail: stop` (``run stopped after `<step>` failed (on_fail: stop)``; `errored` in place of `failed` when the step errored), or an instrument reached by name (`instrument("dmm")`, pins, routes) that is not the one its role declares, or that cannot connect (unreachable, bad address, driver error): that step is errored, later steps are not started, and the run message names the role and the error. The step message carries the same text as written, with no `ExcType:` prefix. A run whose steps merely fail or error has none.

## A swept step's outcome

A swept step records one step row and one vector row per variant. The step's outcome is the worst of its variants, by the [severity ladder](#the-severity-ladder): a sweep of `PASSED`, `FAILED`, `PASSED` is `FAILED`; `PASSED`, `ERRORED`, `PASSED` is `ERRORED`. Each variant keeps its own outcome on its vector row. The step row and the vector rows carry the same `step_target`, without the `[vin=5.0]` variant id; the variant is identified by the vector's `inputs`.

## How `on_fail:` changes outcomes

`on_fail:` never changes an outcome. It decides what happens to the steps that come next.

| Setting | A failing or erroring step... |
|---|---|
| `continue` (default) | is recorded as it ended; every later step runs. |
| `stop` | is recorded as it ended (a swept step stops at its first failing variant; the rest are not started); teardown runs; every later step and vector is recorded as not started, with the run's message. The run ends with the worst outcome seen. |

A skipped step never triggers `stop`. A call step is a step whose result is the called sequence's result, and each level decides from its own steps:

- Inside the call, only the callee's own steps (and the callee's top-level `on_fail:`) decide. A `stop` ends the call (the call's remaining steps are not started, with the reason that ended it), and the call returns `FAILED`. The caller's top-level `on_fail:` never reaches inside.
- The call step's own `on_fail:` (`continue` or `stop`) acts on that result like any step's:

| Call step | A call that ended `FAILED` or `ERRORED`... |
|---|---|
| `continue` (default) | is recorded as it ended; the calling sequence goes on. |
| `stop` | ends the calling sequence. If that sequence is itself called, it returns `FAILED` to its caller, whose call step decides in turn, up to the run. |

The run's message names the call and how it ended: ``run stopped after `inner_call` failed (on_fail: stop)``, or ``… errored …`` when the call ended `ERRORED`.

The call's own row (`inner_call`) rolls up from its steps, so it reads `FAILED` in both cases. Under `continue`, a step that `requires:` the failed call is SKIPPED (`step 'dep' requires 'inner_call', which failed`); under `stop` the calling sequence has ended, so that step is not started, with the message that says why. For the YAML, see [Flow control](../../how-to/execution/sequences.md#flow-control).

## What each outcome means

### `PASSED` — a verdict ran and was satisfied

- **Measurement-level**: value was checked against a limit and was in range (`value in limit` returned `True`).
- **Step-level**: the test body exited cleanly AND verdict intent fired at least once.
- **Run-level**: rolls up from PASSED steps with nothing worse anywhere.

### `FAILED` — a verdict ran and was violated

- **Measurement-level**: value was checked and `value in limit` returned `False`.
- **Step-level**: the test body raised `AssertionError` (rewritten or bare), OR a contained measurement landed FAILED and cascaded up.
- **Run-level**: rolls up from any FAILED step.

### `DONE` — clean run, no verdict

The "I logged data" outcome. Not a "good" outcome and not a "bad" one — judgment never happened.

- **Measurement-level**: a value was recorded and not judged: by `measure`, with or without a limit, or by a `verify` with no limit to check against.
- **Step-level**: the body exited cleanly AND no verdict intent fired.
- **Run-level**: rolls up from DONE steps with nothing worse.

### `SKIPPED` — explicit skip

- **Step-level**: `pytest.skip(...)`, `@pytest.mark.skip`, `@pytest.mark.skipif`, or a setup-phase skip exception. The test body either didn't run or stopped early. In a [sequence](sequences.md), a step is also SKIPPED when a step it `requires:` was not PASSED or DONE, or when `-k`, `-m` or a test path narrowed it away; it is skipped before its own fixtures set up (only the run-recording fixtures do), so an autouse fixture does not run for it.
- **Run-level**: cascade rollup where the only contained outcomes were SKIPPED. A sequence run whose steps are all skipped (by `skip:` or an unmet `requires:`), and a plain profile run whose tests the profile all skips, still records a run: every step SKIPPED with its reason, the run SKIPPED, exit code 0.
- **Vector-level**: `VectorBuilder.skip(...)` on the `TesterKitClient` builder path explicitly stamps SKIPPED. Not produced by the runtime cascade.

### `ERRORED` — unhandled exception

These paths land here, and they're not interchangeable:

- **Step-level**: the test body (or setup / teardown) raised any non-`AssertionError`, non-skip exception. A `ValueError`, `RuntimeError`, `pyvisa.VisaIOError`, etc. **No `Measurement` row is recorded for the broken call** — the step is ERRORED, not the (non-existent) measurement.
- **Measurement-level**: the row exists, with `value=None`. Happens when:
  - `verify("vout", instr.measure_voltage())` was called and `measure_voltage()` *returned* None (broken driver, mock not configured, swallowed timeout). `verify` then raises; see [empty readings and NaN](#empty-readings-and-nan).
- **A `verify` with no limit** in a phase that requires `verify_limit_configured` (see [Three limit states](#three-limit-states-for-a-verify)) is a step-level ERRORED: a `ConfigError` is raised, so no measurement row is recorded.

Exceptions do not produce ERRORED measurements — they produce a step-level ERRORED with no measurement row.

- **Run-level**: rolls up from any ERRORED step or measurement. A run is also ERRORED when pytest itself crashes partway (a broken `conftest.py` hook or plugin): the run's message says `pytest crashed: ...`, fixtures are torn down, and the tests that did not run are listed as never run. A sequence whose `cleanup:` steps did not run is ABORTED instead.

### `TERMINATED` — someone stopped the run

The operator stopped the run (Ctrl-C or SIGTERM), or what started it is gone (the terminal, `testerkit serve`, an assistant: see [When whatever started the run is gone](../../how-to/execution/multi-uut-testing.md#when-whatever-started-the-run-is-gone)), or the operator pressed Stop or Cancel on an operator prompt, or let a prompt's `timeout_seconds` run out. At a prompt, the step that asked is TERMINATED, its teardown runs, and nothing else starts. Cleanup was attempted: fixture teardowns ran and results were saved. A teardown that raised does not change the outcome. A multi-site run waits for every site's cleanup before it ends, however often Ctrl-C is pressed; `Ctrl-\` (not on Windows, where a stop already ends the sites without cleanup) ends the sites without it and records them `ABORTED`; under pytest-xdist a worker is ended 10 seconds after a stop and its run is recorded at the stop, see [Stopping a multi-site run](../../how-to/execution/multi-uut-testing.md#stopping-a-multi-site-run).

In a sequence with a `cleanup:` list, every cleanup step was attempted (a first stop that arrives during cleanup lets it finish). TERMINATED records that a person ended the run; it does not say the rig is safe. A cleanup step that errored or failed does not change it: TERMINATED outranks ERRORED and FAILED, so the run stays TERMINATED, the run's message names each cleanup step that broke after the reason for the stop (`stopped with Ctrl-C; cleanup step 'power_off' errored`), and the end of the run prints them. Read whether cleanup worked from the cleanup steps' own outcomes, not from the run's. A run nobody stopped whose cleanup breaks is ERRORED, with the same message and printout.

### `ABORTED` — process died before cleanup

The runs daemon was asked to write a run that never saw a `RunEnded` event. The teardown chain didn't complete — the run never finalized.

- The process was killed mid-flight (SIGKILL, segfault, OOM kill, host shutdown).
- An exception bypassed teardown before finalization could run.

The rig state is **unknown**. When a run is killed before it finalizes, TesterKit records the unfinished run as ABORTED automatically — so a process that dies mid-run is never silently lost. A non-pytest runner can also mark a run ABORTED through the results API; see the [client reference](../../reference/runtime/client.md).

Ctrl-C and SIGTERM never skip a sequence's `cleanup:`, however often they come: each further one prints which cleanup step is running. A run whose cleanup was cut short is ABORTED, because the rig may not be safe. On Windows a multi-site run ends its sites without their cleanup on a stop.

ABORTED on a parquet row means the run never closed cleanly — downstream tooling and operator runbooks should treat the rig as "physically inspect required."

### `None` — never judged, never finalized

The row exists (it was collected, or a step was opened) but no outcome was ever set.

- A pytest test that pytest collected but never ran — earlier failure aborted the session, or `--exitfirst` cut things short.
- A sequence step, or a vector of a swept step, that never started because an earlier step with `on_fail: stop` failed or the run was stopped. Its record carries a `not started: ...` message; see [work that did not run](#work-that-did-not-run).
- A vector that ran but recorded nothing and didn't raise.

A finalized run whose row has no outcome simply never reached a verdict. The operator UI shows these as "Never Ran" — see [step manifest](step-manifest.md#what-is-derived-from-the-plan).

## Where each outcome gets stamped

The tables below list what triggers each outcome at each level, worst → least severe.

### Measurement level

A measurement gets its outcome when it is recorded: `verify` judges the value, `measure` does not.

| Outcome | Triggering conditions |
|---|---|
| `ABORTED` | *(never produced at this level)* |
| `TERMINATED` | *(never produced at this level)* |
| `ERRORED` | A `None` value reached the check — typically a driver returned `None` (e.g. `verify("vout", None)`) |
| `FAILED` | Value checked against its limit and out of range |
| `PASSED` | Value checked against its limit and in range |
| `DONE` | Value recorded and not judged: any `measure(...)`, with or without a limit, or a `verify` with no limit to judge against |
| `SKIPPED` | *(never produced at this level)* |
| `None` | Default; row constructed but limit check not invoked |

An exception in a called function (e.g. driver raises a VISA timeout) does **not** produce an ERRORED measurement — it produces no measurement record at all, and the enclosing step lands ERRORED instead.

### Vector level

`TestVector.outcome` defaults to `None`.

| Outcome | Triggering conditions |
|---|---|
| `ABORTED` | The vector was running when its run was aborted |
| `TERMINATED` | *(never produced at this level)* |
| `ERRORED` | Rolls up from an ERRORED measurement; or the vector body raised a non-`AssertionError` exception |
| `FAILED` | Rolls up from a FAILED measurement; or the vector body raised `AssertionError`; or `VectorBuilder.fail(...)` was called (results-API path) |
| `PASSED` | Rolls up from a PASSED measurement |
| `DONE` | Rolls up from a recorded-but-unjudged measurement |
| `SKIPPED` | `VectorBuilder.skip(...)` explicit call (`TesterKitClient` builder path only — not produced by the runtime cascade) |
| `None` | Default; vector ran but recorded nothing and didn't raise |

### Step level

A step's outcome rolls up from its measurements and from how the test body ended; once a worse outcome is set, a less-severe later result doesn't weaken it. A fixture that raises in teardown, after the step has ended, makes a PASSED or DONE step ERRORED; a FAILED step stays FAILED. The run is ERRORED in both cases.

| Outcome | Triggering conditions |
|---|---|
| `ABORTED` | The step was running when its run was aborted (a killed process, `Ctrl-\`, or `run.abort()` in the client). It keeps its readings and has no end time |
| `TERMINATED` | Operator stopped the run (Ctrl-C or SIGTERM), or what started it is gone; operator Stop, cancel or timeout at a prompt |
| `ERRORED` | Test body raised any non-`AssertionError`, non-skip exception; setup or teardown raised any non-skip exception; or rolls up from an ERRORED measurement or vector |
| `FAILED` | Test body raised `AssertionError`; or rolls up from a FAILED measurement or vector; or `StepBuilder.fail(...)` was called (results-API path) |
| `PASSED` | Test body exited cleanly AND verdict intent was recorded for this step; or rolls up from a PASSED measurement with nothing worse |
| `DONE` | Test body exited cleanly with **no** verdict intent (no asserts ran, no measurements with a `low` or `high` limit) |
| `SKIPPED` | Test body raised `pytest.skip.Exception` (`pytest.skip(...)`, `@pytest.mark.skip`, `skipif`); setup-phase skip exception (e.g. `skipif` from a fixture); `StepBuilder.skip(...)` explicit call |
| `None` | Default; the step opened but never ran (e.g. an upstream failure stopped the session, or an earlier sequence step with `on_fail: stop` failed) |

### Run level

A run's outcome rolls up through every measurement and step; it's written to the run's saved record when the run ends.

| Outcome | Triggering conditions |
|---|---|
| `ABORTED` | The run was killed before it finalized; TesterKit records the unfinished run as ABORTED automatically. A non-pytest runner can also mark a run ABORTED via the results API. |
| `TERMINATED` | Rolls up from any step that landed TERMINATED |
| `ERRORED` | Rolls up from any ERRORED step or measurement |
| `FAILED` | Rolls up from any FAILED step or measurement |
| `PASSED` | Rolls up from PASSED step(s) with nothing worse anywhere |
| `DONE` | Rolls up from step(s) that ran cleanly without verdict intent |
| `SKIPPED` | Cascade rollup where the only contained outcomes were SKIPPED |
| `None` | Default; a run that ended without any outcome being set. A run killed before it finalizes is recorded as ABORTED instead (see top row). |

### Multi-UUT site orchestrator

In a multi-UUT run, each site (one DUT) gets its own result; the session's overall result is the worst across sites.

| Site result | Triggering condition |
|---|---|
| `errored` | The site's run never finished cleanly (killed, orphaned) |
| `failed` | The site's run finished with a failure |
| `passed` | The site's run finished clean |

Each DUT still records its own detailed outcome from the per-run tables above. For the operational guide, see [multi-UUT testing](../../how-to/execution/multi-uut-testing.md).

## See also

- [Step hierarchy](step-hierarchy.md) — the measurement / vector / step / run levels the cascade walks
- [Step manifest](step-manifest.md) — how `outcome IS NULL` rows show as "Never Ran" in finalized runs
- [Event log](../data/event-log.md) — `RunEnded` / `StepEnded` events that carry the cascade-derived outcome
- [Multi-UUT testing](../../how-to/execution/multi-uut-testing.md) — site orchestrator outcomes in practice
- [Limits](../../how-to/execution/limits.md) — how a measurement gets a limit attached (the trigger for measurement-level PASSED/FAILED and for step-level verdict intent)
- [Models reference](../../reference/data/models.md) — `Outcome` enum source-of-truth and field tables for `Measurement` / `TestVector` / `TestStep` / `TestRun`
- [Parquet schema](../../reference/data/parquet-schema.md) — column-level definitions of `run_outcome`, `step_outcome`, `measurement_outcome`
