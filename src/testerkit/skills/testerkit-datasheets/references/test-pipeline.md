---
name: datasheet-to-test
description: Create hardware tests from a part datasheet using TesterKit MCP tools. Guides through spec extraction, station setup, and test generation with step-by-step approval.
---

# Datasheet to Test Workflow

<overview>
Create hardware tests from a part datasheet using TesterKit.

Flow: Datasheet → Part Spec → Station → Tests → Results
         1           2            3         4        5

This is a COLLABORATIVE workflow — the user approves at every gate.
</overview>

<rules>
- Execute every phase in order. No skipping. No reordering.
- STOP and wait for user approval at every gate. Never assume approval.
- Be a guide, not a form. Use contextual, knowledgeable questions specific to what you found — not generic boilerplate.
- Present choices as numbered lists at the END of your message.
- ALWAYS use ask_user_input_v0 (or AskUserQuestion in Claude Code) at approval gates — never present options as text like [A]pprove [E]dit.
- Pass project= to ALL MCP calls after init.
- Part characteristics use the full Capability schema (signals, conditions, controls, attributes). See docs/reference/instruments/schema.md.
</rules>

<tools>
| Tool | Purpose |
|------|---------|
| testerkit_project(action="init", path="...") | Initialize project, returns project_root |
| testerkit_project(action="save", type="...", id="...", content={...}, project=...) | Save part/station/test |
| testerkit_project(action="read", path="...", project=...) | Read files or templates |
| testerkit_match(part_definition, station_definition, project) | Check compatibility |
| testerkit_run(test_path="..." or sequence="...", station_definition="...", uut_serial_number="...", project=...) | Start a run, returns `{run_id, status}` (`test_path` and `sequence` optional) |
| testerkit_run_status(run_id="...") | Status, outcome and progress of any run in the project, however it was started |
| testerkit_open(type="...", id="...") | Get browser URL for viewing/editing |
| testerkit_project(action="lookup_enum", id="FRES") | Resolve datasheet abbreviation to enum value |
| testerkit_project(action="enum_reference") | Full enum abbreviation table (markdown) |
| testerkit_discover() | Scan for VISA instruments |
</tools>

---

<phase id="1" name="Parse Datasheet">

Goal: Extract electrical characteristics, pins, and test conditions from the datasheet.

<step id="1.1">
Ask the user where to create the project — suggest ~/testerkit-<part_number> but let them choose.
</step>

<step id="1.2">
Initialize project: testerkit_project(action="init", path="<user's chosen path>")
</step>

<step id="1.3">
Read the datasheet file the user provides.
</step>

<step id="1.4">
Use testerkit_project(action="lookup_enum", id="...") to resolve datasheet abbreviations
(e.g. "FRES" → resistance_4w, "DCV" → dc_voltage) to correct MeasurementFunction enum values.
</step>

<step id="1.5">
Extract key information:
- Part ID, name, description
- Pin definitions (designator, type, net)
- Electrical characteristics (voltage, current, power, timing)
- Test conditions (temperature, load, input voltage)
- Performance specs with limits (nominal, min, max, tolerance)

Pin types: power (supply/output rails), ground (return/reference),
signal (measured/stimulated, default), reference (voltage ref, not driven).
</step>

<step id="1.6">
Show the user:
1. Part summary with part number, name, datasheet info
2. Pin table (designator, type, net, purpose)
3. Characteristics table (name, function, direction, nominal value, test conditions)
4. Confidence assessment (0-100%, list any ambiguities or uncertain specs)
5. A contextual follow-up question specific to what you found
</step>

<gate id="1">
Present choices to the user via ask_user_input_v0 / AskUserQuestion.
Do NOT proceed until the user responds.
Emit: <gate-result phase="1" action="approved|revised" />
</gate>

</phase>

---

<phase id="2" name="Save Part Spec">

Goal: Save the extracted spec and let user refine it.

<step id="2.1">
Show the draft spec structure (YAML preview).
Highlight any uncertainties or missing fields.
Use ``testerkit_project(action="schema", type="part")`` to fetch the live
part schema (server-side Pydantic). Characteristics use the
Capability schema — same four dicts (signals, conditions, controls,
attributes) and SpecBand matching as catalog entries.
</step>

<step id="2.2">
Save with testerkit_project(action="save", type="part", ...) — schema is validated server-side.
</step>

<step id="2.3">
End with specific observations about the spec — missing guardbands, additional
testable specs you noticed, anything that looks off.
Ask a CONTEXTUAL question, e.g.:
- "I notice the efficiency spec varies with load. Should we test at all three load points?"
- "The thermal limits assume natural convection. Are you adding a heatsink?"
</step>

<gate id="2">
Present choices to the user via ask_user_input_v0 / AskUserQuestion.
Do NOT proceed until the user responds.
Emit: <gate-result phase="2" action="approved|revised" />
</gate>

</phase>

---

<phase id="2b" name="Recommend Instruments">

Goal: Find catalog instruments that can measure/source the extracted characteristics.

<step id="2b.1">
Consider passive components first: Not every UUT pin needs a programmable instrument.
A power resistor or voltage divider may suffice for fixed operating points.
Only recommend programmable instruments when the test needs dynamic control.
</step>

<step id="2b.2">
Call testerkit_match(part_definition="<part_id>", project=project_root) —
the platform derives requirements from the saved part characteristics automatically.
Do NOT build requirements manually.
</step>

<step id="2b.3">
With only `part_definition`, testerkit_match returns the project's stations in three buckets
(`compatible`, `partial`, `incompatible`), each row with its `coverage` and what is `missing`.
Present the stations that cover the part, or the `missing` list of the closest ones.
If the project has no stations, or none cover the part, ask the user what instruments they have:

"What test equipment do you have available?"

Handle responses:
- **Specific model** (e.g., "Keysight 34461A") → Use the quick-entry path (`references/quick-entry.md`) to create entry
- **Generic type** (e.g., "some DMM", "a power supply") → Copy a generic template into the project: `testerkit instrument new --from generic_dmm` (or generic_psu, etc.)
- **Nothing yet** → Copy generic templates for all required types, explain this is for planning/mocking

The generic definitions (generic_dmm, generic_psu, generic_oscilloscope, generic_eload, generic_fgen, generic_smu) are templates. Each is copied into the project's `instruments/` folder with `testerkit instrument new [NAME] --from generic_dmm`; they are not looked up at run time.

Once copied, they provide baseline capabilities sufficient for mocked testing and test development.
Real instruments can be added later.
</step>

<step id="2b.4">
For any instruments not in catalog, present options:
1. Use the quick-entry path (`references/quick-entry.md`) (fast, uses Claude's knowledge of common instruments)
2. Copy a generic_{type} template with `testerkit instrument new --from generic_{type}` (fastest, approximate capabilities)
3. Use the catalog pipeline (`references/catalog-pipeline.md`) with PDF (thorough, for exact specs)

Recommend option 1 for well-known instruments, option 2 for unknowns or "just get started".
</step>

<gate id="2b">
Let the user pick instruments before generating station config.
Present choices via ask_user_input_v0 / AskUserQuestion.
Do NOT proceed until the user responds.
Emit: <gate-result phase="2b" action="approved|revised" />
</gate>

</phase>

---

<phase id="3" name="Create Station Config">

Goal: Configure the test station with instruments and mock values.

<step id="3.1">
Use the instruments selected in Phase 2b, or use testerkit_discover().
</step>

<step id="3.2">
Build station config with realistic mock values — schema is
validated server-side. Use ``testerkit_project(action="schema", type="station")``
for the live shape.
</step>

<step id="3.3">
Show config for approval.
</step>

<gate id="3">
Present choices via ask_user_input_v0 / AskUserQuestion.
Do NOT proceed until the user responds.
Emit: <gate-result phase="3" action="approved|revised" />
</gate>

</phase>

---

<phase id="4" name="Generate Tests">

Goal: Create pytest test code that exercises all characteristics.

<step id="4.1">
Generate **pytest-native** test code. Tests are plain pytest — no decorator, no base class. Use the TesterKit fixtures (`context`, `verify`, `observe`) and the single `testerkit_limits` marker for inline limits. Sweeps use native `@pytest.mark.parametrize` or the `testerkit_sweeps` marker; see the project's `examples/` chapters for full patterns.

Skeleton to follow:

```python
# tests/test_<part>.py
import pytest

class TestRails:
    @pytest.mark.parametrize("load", [0.1, 0.4])
    @pytest.mark.parametrize("vin", [4.5, 5.0, 5.5])
    def test_output_voltage(self, vin, load, context, verify, psu, dmm):
        if context.changed("vin"):
            psu.set_voltage(vin)
        # set the load for this vector through the station's load instrument role
        for _ in context.connections:
            verify("output_voltage", dmm.measure_dc_voltage())
```

Take only fixtures the station provides (instrument roles such as `psu` and `dmm`, plus the TesterKit fixtures). A test argument that is neither a fixture nor a sweep or param value is a load error when the sequence runs. When a limit is `{characteristic: ...}`, the part's fixture declares connections and the test must iterate `context.connections`, as above.

Notes for good generation:
- Use `verify(name, v)` for judgment-bearing measurements — limits resolve from active part/sequence/profile; raises `LimitFailure` on out-of-band, with no limit configured the step is ERRORED when the phase requires `verify_limit_configured` (else DONE plus a warning)
- Use `observe(name, v)` for record-only measurements and evidence (setup readouts, characterization, captures) — no judgment, never raises. Routes by shape: scalars land inline, arrays / `Waveform` go to ChannelStore, blobs / images go to FileStore as a `file://` artifact auto-linked from the run
- Use `stream(name, sample)` to push one time-series sample to ChannelStore across a sweep (e.g. a rail logged under increasing load)
- `observe` / `verify` / `stream` are the three test-author verbs — see `testerkit docs show concepts/data/three-verbs`
- Use `context.changed(k)` in parametrized sweeps to skip expensive reconfig
- Prefer native `@pytest.mark.parametrize` for code-owned sweeps; use a sequence step's `sweeps:` for operator-edited sweeps
</step>

<step id="4.2">
When operators need to edit limits or sweeps without touching code, create a **sequence** (`sequences/<part>.yaml`; see `testerkit docs show how-to/execution/sequences`). Each step names a test (`path.py::function` or `path.py::TestClass::method`) and carries any combination of `sweeps:`, `limits:`, `mocks:`, `characteristics:`. A sequence is for operator-editable values; inline markers are for values that belong with the code. Limit shapes: `{low, high, unit, nominal?, comparator?}` for an explicit band, or `{characteristic: <id>, tolerance_pct: <n>}` to bind to a part characteristic.

A `@pytest.mark.parametrize` on the step's test is honoured: its values become the step's sweeps. A step that states `sweeps:` for the same argument names replaces them.

Example (the step runs the class method from step 4.1; its `sweeps:` replace the method's `parametrize` values):

```yaml
# sequences/<part>.yaml
limits:
  efficiency:     {low: 55, high: 100, unit: "%"}
  output_voltage: {characteristic: "output_voltage"}    # delegates to part spec

steps:
  - name: output_voltage_sweep
    test: tests/test_<part>.py::TestRails::test_output_voltage
    sweeps:
      - {vin: [4.5, 5.0, 5.5]}
      - {load: [0.1, 0.4, 0.8]}
    mocks:
      - target: dmm.measure_dc_voltage
        return_value: 3.3
```

Check the YAML with `testerkit validate sequences/<part>.yaml` (it does not check the test's fixtures or arguments; `pytest --sequence` does that when it collects), then run it with `pytest --sequence <part>`.
</step>

<step id="4.3">
Show the files for review: the test `.py`, plus the sequence `.yaml` when the user asked for operator-editable values (otherwise all config lives in markers).
</step>

<gate id="4">
Present choices via ask_user_input_v0 / AskUserQuestion.
Do NOT proceed until the user responds.
Emit: <gate-result phase="4" action="approved|revised" />
</gate>

</phase>

---

<phase id="5" name="Execute and Analyze">

Goal: Run the tests and help analyze results.

<step id="5.1">
Confirm test execution parameters with user.
</step>

<gate id="5-pre">
Present run parameters via ask_user_input_v0 / AskUserQuestion.
Do NOT execute until the user confirms.
Emit: <gate-result phase="5-pre" action="confirmed" />
</gate>

<step id="5.2">
Run the bare test file with testerkit_run(test_path="tests/test_x.py", station_definition="station_id", uut_serial_number="SERIAL", project=project_root), or run the sequence from step 4.2 with testerkit_run(sequence="<part>", station_definition="station_id", uut_serial_number="SERIAL", project=project_root). `testerkit_run` returns `{run_id, status}` at once: poll testerkit_run_status(run_id=...), then read the stored run with testerkit_runs. `test_path` is optional; with neither `test_path` nor `sequence` the project's `default_sequence` runs.
</step>

<step id="5.3">
Show results table, analyze, suggest next steps.
</step>

<checkpoint phase="5">
Emit: <phase-complete id="5" />
</checkpoint>

</phase>

---

<reference name="Key Rules">
- mock_config keys are method names (e.g., measure_voltage, measure_current)
- Standard Python math: Instruments return float. Use standard arithmetic.
- Characteristics: use ``testerkit_project(action="schema", type="capability")`` to discover valid MeasurementFunction values. Set `function:` + `direction:` (input/output).
- Instrument fixtures are auto-registered from the active station's `instruments:` dict — no conftest.py boilerplate. Tests use role names (e.g. `dmm`, `psu`) as fixture parameters directly.
</reference>
