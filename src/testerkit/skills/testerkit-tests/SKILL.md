---
name: testerkit-tests
description: Use whenever a user wants to test, measure, characterize, or log any hardware value with TesterKit — from a single bench reading to a limit-checked production test. Starts simple (one test, inline limit, mock fixtures) and grows only as needed (station, part spec, mock instruments, guardbands, sweeps). The front door for building a TesterKit test solution.
---

# Building a TesterKit test

TesterKit tests are plain `pytest` functions plus TesterKit fixtures. Your job: turn the
user's request into the **smallest correct test**, then grow only as the request
demands. Never scaffold config the request doesn't need.

## 1. Pick the verb (the decision that matters)

Ask: **is this value a Measurement?** (the TestStand distinction)

| The value is… | verb | becomes |
|---|---|---|
| raw evidence / a reading you won't judge / "did X happen" / a capture | `observe(name, value)` | an output |
| a measurement you record but don't limit-check | `measure(name, value)` | a measurement |
| a measurement judged against a limit (a spec parameter) | `verify(name, value, limit=...)` | a judged measurement |
| samples over time (a waveform) | `stream(...)` | a channel → see `testerkit-capture` |

`measure` and `verify` share a signature — start with `measure`, add a limit and
change one word to `verify` when a spec exists. If unsure whether it's judged, ASK.

**`observe` attaches raw data or context to a measurement** — a supporting reading
(a temperature), a captured waveform, an image, a "did X happen" flag. Reach for it
whenever you want to keep evidence alongside a result; it lands as an output on the
run. Want that evidence **live and continuous** — samples over time, not one captured
value? That's `stream(...)`, the live sibling of `observe`; it lands as a channel (see
`testerkit-capture`). The **one** thing NOT to `observe` is an *input*: a sweep param (the
`vin: float` a test takes from `testerkit_sweeps`) or an instrument setpoint is already
recorded as an input automatically, so `observe("vin", vin)` just duplicates it into
the outputs lane.

`context` is the one fixture for recording at every level: `context.configure(name,
value)` records an input and `context.observe(name, value)` an output on the record
you are in (step or vector). `level="run"` is the only other value and writes the run
record. Run-level values use `context` with `level="run"`. Depth: `tests/inputs-and-outputs`.

## 2. Write the smallest test — zero config

No station, no YAML. The limit is inline, either as the `limit=` argument:

```python
def test_rail_voltage(verify):
    verify("rail_voltage", 3.31, limit={"low": 3.2, "high": 3.4, "unit": "V"})
```

or as a `testerkit_limits` marker, which is what `testerkit init --tier bringup` writes:

```python
import pytest

@pytest.mark.testerkit_limits(v_rail={"low": 3.2, "high": 3.4, "nominal": 3.3, "unit": "V"})
def test_rail_within_spec(dmm, verify) -> None:
    verify("v_rail", float(dmm.measure_dc_voltage()))
```

`dmm` comes from the mock fixtures in the `tests/conftest.py` that
`testerkit init <name> --tier bringup` writes (`MagicMock` mocks of `dmm`
and `psu`, with `mock_instruments: true` in `testerkit.yaml`). `pytest` passes
on that scaffold with no hardware.

Record-only (no limit needed):

```python
def test_rail_readout(observe):
    observe("rail_voltage", 3.31)
```

Scaffold a starting file with `testerkit test new <name>` (writes
`tests/test_<name>.py` with a `context, <roles>, verify` signature), or just write
it directly. `verify` with no limit judges nothing: the reading is saved as `done`, with a
warning, and in a phase that requires limits the step is an error. Always supply one
(inline, or from a part spec below).

## 3. Where does the limit live? (right-size the config)

Climb only as far as the request needs — stop at the lowest rung that works:

| Rung | You write | You add |
|---|---|---|
| 0 | `verify("v", x, limit={...})` or `@pytest.mark.testerkit_limits(v={...})` | nothing |
| 1 | `test(psu, dmm)` + `--mock-instruments` | mock fixtures (`testerkit init --tier bringup`) or a station → `testerkit-stations`, `testerkit-mocks` |
| 2 | `verify("rail_3v3", x)` (limit from spec) | a part spec with a characteristic of that name; `testerkit_limits(rail_3v3={"tolerance_pct": 2})` for a tolerance → `testerkit-parts` |
| 3 | `--test-profile` / `--test-phase` | profiles → `testerkit-profiles` |
| 4 | `pytest --sequence <id>` | a sequence `sequences/<id>.yaml`: when an operator or a second product needs to change limits/sweeps without code |

A limit in the call or in a marker is a default: a sequence or profile that sets a
limit for the same name replaces it, and `null` there removes it.

A sequence lists the tests a run executes as steps; each step carries its own
`limits`, `sweeps`, `params`, `mocks`, `retry`, `prompts`. The tests stay plain
pytest functions. `parts: [<part file>]` at the top names the products it is for, as in a fixture:
another part is refused (a part built on a listed one with `base:` passes), and left out means any.
Depth: `testerkit docs show sequences/write-a-sequence`.

**Flow in a sequence** (all YAML, no test code): a step is `test:`, `action:` (code that
does something and is not meant to judge; same keys as `test:` except `limits:`; a check such
as "all outputs are off" is a `test:` step of its own, because an `assert` or `verify` in an
action gives a warning on every run),
`prompt:` (asks the operator) or `sequence: <id>` (runs another sequence file as a group).
`setup:` runs before `main:` and `cleanup:` after it (`steps:` means the same as `main:`; write
`steps:` when it is the only list), and a step name is unique across the
three. Every cleanup step is attempted, after a failure, `on_fail: stop`, `on_error: stop`, `-x` or an operator
stop too; a failed or errored setup step skips the rest of setup and `main:`; `on_fail: stop`, `on_error: stop` and
`requires:` on a cleanup step are load errors; Ctrl-C and SIGTERM never skip
cleanup, however often they come. For one test or class, a `yield` fixture is the tool, not these lists.
A supply that a setup step or class fixture leaves on must be wired directly: a `route:` opens after each step or test.
TesterKit closes no route by itself: use a routed pin inside `with routes.for_pin("TP_VOUT"):`.
`requires: [step, ...]` skips a step whose prerequisite did not pass (only PASSED or
DONE counts as passed); `on_fail: stop` (step or top of file) ends the run after that
step fails (a check that does not hold: a missed limit, a failed `assert`, `pytest.fail()`, or `pytest.raises` with nothing raised; a protection check that must stop needs it), `on_error: stop` (the default) ends it when
the step errors (any other exception, an empty reading, a timeout), so a crashing step stops a
sequence unless it says `on_error: continue`; `{output: prompt_step}` in `params:` hands an operator's answer to a test.
A prompt waits until answered; `timeout_seconds` inside `prompt:` caps the wait only when you set it.
`timeout_seconds` limits what it is written on. At the top of a sequence it is the time for the
whole sequence, setup and all sweeps and retries included (never cleanup); on a call step, for one
pass of the called sequence (before the callee's own top value); at the top of a profile it replaces
the run sequence's. It is no default for the steps. When it runs out the running step is ERRORED
naming the sequence, the rest never runs, and the call step (or the run) is ERRORED.
`timeout_seconds: N` on a `test:` or `action:` step ends
a step whose body runs longer than N seconds (not its fixtures, instrument wait or prompts): the
step is ERRORED, with a message naming the step and the limit, and `on_error` decides. The test is
interrupted once: its `finally:` blocks run to their end with no second limit, so cleanup that must
have a limit belongs in a `cleanup:` step with its own `timeout_seconds`. A prompt step
refuses it on the step (it has one inside `prompt:`), and `marks: [{timeout: N}]` is refused.
`pytest --sequence <id> --use-auto-answers` runs prompt steps without an operator, using
each prompt's `auto_answer:`, only in a phase with `require_operator_answers: false`, as
`development` is by default. Pages: `sequences/control-the-flow`,
`sequences/called-sequences`, `tests/automatic-answers`.

A **call step** (`sequence: <id>`) carries only `name`, `description`, `on_fail`,
`on_error`, `requires`, `params`, `sweeps` and `roles`. `params:`/`sweeps:` keys must be params
the callee declares; `limits`, `retry`, `prompts`, `mocks` and the other test-step keys
are a load error (set them in the called sequence). A call follows its result: a failed
call uses `on_fail` (`continue` by default) and an errored one `on_error` (`stop` by default); a
`stop` inside the callee ends only the callee. To vary a callee's limits per call, declare `params:`
in the callee and write `{param: name}` in its limit.

**Roles:** a step's `roles: {dmm: meter_b}` points every request for `dmm` in that step
(test argument or `instrument("dmm")`) at the station's `meter_b`. A sequence may
declare `roles: [...]` for the roles it works with; when it does, a step's `roles:` target
must be one of them.

## 4. Limits & guardbands (accuracy matters)

A **part-spec characteristic** is the documented datasheet spec. A **test limit** is
usually *tighter*, set with a guardband. Emit the guardband form — never a hardcoded
band that silently detaches from the spec:

```python
# test limit = the datasheet nominal, tightened by 5%
@pytest.mark.testerkit_limits(rail_voltage={"characteristic": "rail_voltage", "guardband_pct": 5.0})
def test_rail(verify, dmm): ...
```

The same entry goes under `limits:` in a sequence (top of the file or on a step):

```yaml
limits:
  rail_voltage: {characteristic: rail_voltage, guardband_pct: 5}
```

- direct `{low, high, unit}` — test-owned, unrelated to the spec.
- `{characteristic: X, guardband_pct: N}` (or `tolerance_pct` / `tolerance_abs`) —
  derived off the spec nominal, tighter → use this for "tighter than datasheet".
- `guardband_abs: N` in place of `guardband_pct` is a margin in the limit's unit, off each
  end (a known measurement uncertainty); one limit takes only one of the two.
- reference the characteristic with no band → inherits the spec band 1:1.
- under `bands:`, every band is a complete limit. Of the fields beside `bands` only `unit`
  holds for a band too; they apply as a limit of their own when no band fits,
  and have to be able to judge (or be `unit` alone).
  `{unit: V, low: 3.2, high: 3.4, bands: [{when: {temperature: 85}, high: 3.5}]}` has no
  `low` at 85.
- in a sequence, `low`, `high`, `nominal` and `characteristic:` can be
  `{param: name}`, reading a param declared under the sequence's `params:`
  (`v_rail: {low: {param: vmin}, high: {param: vmax}, unit: V}`).

Defining the characteristic itself is a `testerkit-parts` job.

## 5. Sweeps

Outer is the default — one vector per pytest item:

```python
import pytest

@pytest.mark.parametrize("vin", [4.5, 5.0, 5.5])
def test_line_reg(verify, vin): ...
```

or `@pytest.mark.testerkit_sweeps([{"vin": [4.5, 5.0, 5.5]}])`. Inner looping (the `vectors`
fixture inside the body) is an optimization for expensive setup — teach outer first.
Operator-editable sweeps go in a sequence step: `sweeps: [{vin: [4.5, 5.0, 5.5]}]`
(see `tests/sweeps`).

## 6. Run it, then validate

```bash
pytest                     # zero-config tests; the bringup scaffold mocks via testerkit.yaml
pytest --mock-instruments  # force mock mode (a station's instruments mock too)
testerkit validate            # check any YAML you emitted
```

Run the test, and if you emitted any station / part YAML, `testerkit
validate` it before declaring done — correct by construction.

While you build, run only the test you are changing (`pytest tests/test_rail.py::test_line_reg`, or
`-k line_reg`). Run the whole suite when the parts work, once per station.

## 7. A test that will judge many units

One run cannot tell a bad unit from a bench that is drifting: both miss the same limit, and
instruments that agree with each other do not rule the bench out. So:

- **Do not claim more than the run shows.** A failed limit means "this unit failed on this bench".
  Do not print or document a verdict such as "bad part" from one run.
- **A failure is confirmed on another station**, or, with only one, by running a known-good unit
  on the same station. Failing twice on the same bench confirms nothing. Write this in the
  instructions you leave the operator, before any step that scraps a unit.
- **Keep a known-good unit** and tell the operator to run it on every station from time to time and
  after a failure. Its readings are what shows a bench moving while units still pass.
- **Record what could differ between runs**: serial, lot, station, fixture serial and anything
  about the surroundings the limits depend on. A cause nobody recorded cannot be found later.

## Best-practice defaults
- **Right-size:** smallest artifact for the request; no station/part YAML for a one-off.
- **Verb by the Measurement test;** `measure`→`verify` is a one-word upgrade.
- **Guardband off the spec;** never hardcode a band that should track the datasheet.
- **Outer sweeps** by default.

## Deeper
Read the docs:
```bash
testerkit docs show get-started/tutorial/index
testerkit docs show tests/write-a-test
testerkit docs show limits/set-a-limit
testerkit docs show sequences/write-a-sequence
testerkit docs show limits/derive-limits
testerkit docs show tests/context
```
Sibling skills: `testerkit-mocks`, `testerkit-stations`, `testerkit-parts`, `testerkit-profiles`,
`testerkit-sites`, `testerkit-capture`, `testerkit-data`, `testerkit-analysis`, `testerkit-debug`, `testerkit-interactive`.
