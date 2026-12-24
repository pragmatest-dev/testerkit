# Stage 4 — Sequence

Test config moved out of Python into a sequence file,
`sequences/rail.yaml`. Same vocabulary as the pytest markers of stage 3
(`limits`, `sweeps`, `retry`) with no `testerkit_` prefix, written as
fields of a step.

## Diff from stage 3

- Deleted every `@pytest.mark.*` decorator from `test_rail.py`, the
  `linear` import, `import pytest` and stage 3's `tests/test_sequence.py`
- Added `test_intermittent_glitch` and the `TestIdle` class; the `vin`
  sweep is now the list `[3.3, 5.0, 5.5]` in the sequence
- Added `sequences/rail.yaml`
- Added `default_sequence: rail` to `testerkit.yaml`, so a bare `pytest`
  runs the sequence

## Run it

```bash
cd examples/04-sequence
uv run pytest -v
```

The session header names the sequence and why it was chosen:
`sequence:  rail   (default_sequence)`. `uv run pytest --sequence rail`
selects it explicitly. `--no-sequence` runs the test files bare, and the run
fails: the limits, the `vin` sweep and the retry live only in the sequence,
so `verify` finds no limit, `test_rail_holds_across_input` has no `vin`
(a collection error) and `test_intermittent_glitch` is not retried.

## The sequence file

```yaml
limits:                                   # sequence-level: every step inherits
  v_rail: {low: 3.2, high: 3.4, unit: V}

steps:
  - name: rail_holds_across_input
    test: tests/test_rail.py::test_rail_holds_across_input
    sweeps:
      - {vin: [3.3, 5.0, 5.5]}            # one vector per vin

  - name: intermittent_glitch
    test: tests/test_rail.py::test_intermittent_glitch
    retry: {max_retries: 2, delay: 0.05}

  - name: idle_current
    test: tests/test_rail.py::TestIdle::test_idle_current
    limits:                               # adds i_idle to the inherited v_rail
      i_idle: {low: 0.0, high: 0.1, unit: A}
```

- `limits:` at the top applies to every step. A step's own `limits:` add
  to them; a name the step repeats replaces the inherited entry.
- `sweeps:` on a step is the same list of layers as
  `@pytest.mark.testerkit_sweeps`. The test takes `vin` as an argument.
- `retry:` on a step is the YAML form of `testerkit_retry`.
- `test:` is `path/file.py::function` or `path/file.py::TestClass::method`
  (the `idle_current` step runs a method of `TestIdle`). The same test can be a step twice
  under different `name:` values.

Limits and vectors are **configuration**. Keeping them in YAML separates
*what a test does* (Python) from *what values it runs with or checks
against* (YAML). Ops teams can tune limits without touching code, and
reviewers read a one-file diff for a tolerance change.

`testerkit validate sequences/rail.yaml` checks the file and prints a
vector preview for each step that loops.

## Flow control

`sequences/flow.yaml` adds the steps that are not tests: a prompt step
that asks the operator, a number prompt judged against a limit,
`requires:`, `on_fail: stop` and a call step that runs `rail.yaml` as a
group.

```bash
uv run pytest --sequence flow --auto-confirm
```

`--auto-confirm` presses Continue on the confirm and answers the number
prompt with its `auto_answer`, so the run needs no operator. Without
the flag the operator is asked. Stand-in answers are allowed in
`development` only: in any other phase the run does not start. See
[How-to → Sequences](../../docs/how-to/execution/sequences.md#flow-control).

## Classes and sequences

A pytest test class is a group of checks that run together, written in
Python. A sequence file is the same idea written in YAML, so an operator
can edit or reorder the list without a code change. See
[Concepts → Sequences](../../docs/concepts/execution/sequences.md) and
[How-to → Sequences](../../docs/how-to/execution/sequences.md).

## The gap this stage leaves

Instrument fixtures are still hand-written in `conftest.py` — every
chapter so far branches on `mock_instruments` to choose `Mock(cls,
...)` vs `cls(resource=...)`. Adding a third instrument means
copying that branch a third time. Stage 5 replaces `conftest.py`
with a **station YAML** — declare your bench once, instrument
fixtures materialize automatically with the same `--mock-instruments`
flag flipping the whole rig into mocked mode for bringup.
