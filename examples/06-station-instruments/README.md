# Stage 6 — Station YAML + catalog + fixture connections

The bench moves from code to config: instruments are declared once in
``stations/bench_01.yaml``, capability metadata lives under
``instruments/``, and pin↔channel routing is in
``fixtures/buck_3v3_bench.yaml``. Tests iterate ``context.connections``
instead of naming an instrument explicitly per measurement; spec
limits from stage 5 still apply.

## Diff from stage 5

- Deleted ``conftest.py`` — no more hand-written ``psu`` / ``dmm``
  fixtures. The plugin builds them from the station + catalog at
  session start.
- Added ``instruments/`` — ``bench_dmm`` and ``bench_psu``, each a
  ``base:`` of a shipped generic definition (referenced from stations).
- Added ``assets/generic_psu_SIM-PSU-001.yaml`` — one physical power
  supply: its serial number and calibration dates. On real hardware the
  plugin finds it by definition and serial at connect (``bench_psu``
  builds on ``generic_psu``); a mocked run never looks it up, so this
  chapter's mock run does not read it. ``testerkit validate`` checks the
  file, and a test connects a stand-in driver that reports serial
  ``SIM-PSU-001`` to show the asset being found.
- Added ``stations/bench_01.yaml`` — a specific bench, wiring driver
  class → catalog entry → mock values.
- Added ``fixtures/buck_3v3_bench.yaml`` — connections that route UUT
  pins to station instrument channels.
- Tests gained ``for connection in context.connections:`` loops; the
  sequence steps added ``characteristics: [rail_3v3]`` so the resolver
  auto-derives the right connections.
- ``testerkit.yaml`` adds ``default_station: bench_01`` and
  ``default_fixture: buck_3v3_bench``.

## Run it

```bash
cd examples/06-station-instruments
TESTERKIT_USE_AUTO_ANSWERS=1 uv run pytest -v
```

The ``TESTERKIT_USE_AUTO_ANSWERS=1`` env var lets the
operator-prompt demo run without a tty (confirms are pressed
Continue; the choice prompt is answered by the step's
auto answer in ``auto_answers``). Drop it for an interactive bench run.

## Why station + catalog + fixture together

Three things click into place in this single chapter:

1. **One station, many tests.** Change the PSU model once in
   ``stations/bench_01.yaml``; every test that uses ``psu`` follows.
2. **Bring your own driver.** TesterKit doesn't ship instrument drivers.
   Point ``driver:`` at your PyVISA / PyMeasure / vendor class; the
   catalog describes *what* the instrument can do, the driver class
   describes *how* to talk to it.
3. **Connection iteration is config-driven.** ``context.connections``
   walks every fixture connection that matches the test's
   characteristic. Single-pin characteristics iterate once; multi-pin
   ones iterate per pin — same loop shape either way. The body passes
   ``connection.instrument_channel`` to ``connection.instrument``; which
   instrument and channel that is comes from the fixture.

Fixture connections live where they belong (next to the bench), so
test code becomes portable across benches that declare the same roles.

## ``mocks`` — per-test override

The station's ``mock_config`` declares a default return for each
instrument method. Right shape for the happy path; useless for
exercising fault paths. The ``mocks`` field patches one or more
methods on a fixture for one test:

```python
@pytest.mark.testerkit_mocks([{"target": "dmm.measure_dc_voltage", "return_value": 4.5}])
def test_ovp_path_inline(verify, psu, dmm):
    psu.set_voltage(5.0)
    verify("v_overvoltage", dmm.measure_dc_voltage())   # 4.5, not 3.31
```

Sequence form (same effect; the ``ovp_path`` step of
``sequences/rail.yaml`` runs ``test_ovp_path``):

```yaml
  - name: ovp_path
    test: tests/test_rail.py::test_ovp_path
    mocks:
      - {target: dmm.measure_dc_voltage, return_value: 4.5}
```

The ``v_overvoltage`` band (``{low: 4.0, high: 5.0}``) is what makes
this demo *prove itself*: without the override the test sees the
bench default 3.31 V, fails the low limit, and you know the marker
didn't fire. The marker forwards every kwarg except ``target``
straight to ``unittest.mock.patch.object``, so ``side_effect``,
``wraps``, ``spec``, ``autospec``, ``new_callable``, etc. all work.

## ``prompts`` — operator in the loop

Hardware test routinely needs a human in the loop: confirm the UUT
is seated, pick a fixture variant, acknowledge a high-voltage step.
The ``prompt`` fixture resolves named entries declared by ``prompts``
fields (sequence step) or ``@pytest.mark.testerkit_prompts`` decorators
(inline) anywhere in scope:

```python
@pytest.mark.testerkit_prompts(
    pick_fixture={
        "message": "Pick a fixture variant",
        "prompt_type": "choice",
        "choices": ["bench_01", "bench_02"],
    }
)
def test_operator_choice_inline(measure, prompt, psu, dmm):
    chosen = prompt("pick_fixture")
    assert chosen == "bench_01"          # CI answers with the sequence form's auto answer below
    psu.set_voltage(5.0)
    measure("rail_3v3", dmm.measure_dc_voltage())  # no limit → DONE
```

Sequence form (same effect; the ``operator_choice`` step):

```yaml
  - name: operator_choice
    test: tests/test_rail.py::test_operator_choice
    prompts:
      pick_fixture:
        message: "Pick a fixture variant"
        prompt_type: choice
        choices: [bench_01, bench_02]
    auto_answers: {pick_fixture: bench_01}
```

``auto_answers`` holds the auto answer CI runs with under
``--use-auto-answers`` (or ``TESTERKIT_USE_AUTO_ANSWERS=1``); an operator is
asked instead when the switch is off.

Each entry is a ``PromptConfig``: ``message``, optional
``prompt_type`` (``confirm`` / ``choice`` / ``text`` / ``number``), ``choices``,
``timeout_seconds``, ``unit`` and ``limit``. CI runs use ``TESTERKIT_USE_AUTO_ANSWERS=1``;
bench operators see a tty prompt; UI runners install their own
handler.

## The gap this stage leaves

One sequence's worth of limits (the defaults) might fit dev bringup,
but real manufacturing separates dev / characterization / production
phases with different tolerances. Putting all three in one sequence
with ``when:`` blocks works but forces every engineer editing a test
to read every scenario's bands. Stage 7 introduces **profiles** — one
file per scenario, with ``extends:`` chains for shared bases, plus
a ``stations`` list that restricts which stations a phase accepts, and a
``fixture`` entry that selects its wiring, along with its limits.
