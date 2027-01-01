---
name: datasheet-to-test
description: Create hardware tests from a part datasheet using TesterKit MCP tools. Climbs a ladder from one runnable test to sequences, a part spec, a station with instrument definitions, and profiles, and stops where the user needs, with approval at every step.
---

# Datasheet to Test Workflow

<overview>
Create hardware tests from a part datasheet using TesterKit.

The workflow climbs the same ladder as the `examples/` chapters and stops where the user needs:

1. datasheet → one test with inline limits, runnable with mock instruments (examples/03-inline-limits)

Then it offers each of these, optional and in order:

2. move the limits into a sequence (examples/04-sequence)
3. a part spec from the datasheet (examples/05-part-spec)
4. for real hardware: a station and instrument definitions (examples/06-station-instruments)
5. profiles (examples/07-profiles)

This is a collaborative workflow — the user approves at every gate. After rung 1 and after each offered rung, ask whether to continue to the next one or stop.
</overview>

<rules>
- Execute every phase you start in order. No reordering. A rung the user declines is skipped, and every later rung is still offered.
- STOP and wait for user approval at every gate. Never assume approval.
- Be a guide, not a form. Use contextual, knowledgeable questions specific to what you found — not generic boilerplate.
- Present choices as numbered lists at the END of your message.
- ALWAYS use ask_user_input_v0 (or AskUserQuestion in Claude Code) at approval gates — never present options as text like [A]pprove [E]dit.
- Pass project= to ALL MCP calls after init.
- Every step below is an MCP tool call. Read a schema with testerkit_schema before saving YAML of that kind.
- Part characteristics use the full Capability schema (signals, conditions, controls, attributes) and their own `bands:`. Limits come from `bands:`, and testerkit_match compares them too, with their `when:`. Write the values in `bands:` with the keys `low`, `high`, `nominal`, `typical` and `accuracy`, each copied from the datasheet's column of that name (no `value`, `range` or `qualifier` in a part file's bands, and no `qualifier` anywhere in it). Read the schema with testerkit_project(action="read", path="docs:reference/part-file").
- When `validate` reports a file with status `failed`, show the user its errors, fix the file and validate again before moving to the next step.
- A sequence is written only at rung 2. Instrument matching (testerkit_match) runs only once definitions exist, at rung 4.
</rules>

<tools>
| Tool | Purpose |
|------|---------|
| testerkit_project(action="init", path="...") | Initialize project, returns project_root |
| testerkit_project(action="save", type="part\|station\|sequence\|instrument\|test", id="...", content={...}, project=...) | Save a definition or test file |
| testerkit_project(action="list", type="instrument\|part\|station", project=...) | See what the project already defines |
| testerkit_project(action="get", type="...", id="...", project=...) | Read a definition and the `version` a save over it needs (`save` with `version=`; `content` holds only what changes, `preview=True` shows the diff) |
| testerkit_project(action="read", path="...", project=...) | Read a project file or `template:` |
| testerkit_project(action="read", path="docs:<page>") | Read a shipped docs page (e.g. `docs:sequences/write-a-sequence`) |
| testerkit_project(action="new", type="instrument", id="<name>", template="generic_dmm", project=...) | Copy a shipped generic instrument definition to `instruments/<name>.yaml` |
| testerkit_project(action="validate", path="<file or folder>", project=...) | Validate a file as `testerkit validate --json` does: `{files: [{file, status, errors, warnings, notes}], passed, failed}` |
| testerkit_project(action="lookup_enum", id="FRES") | Resolve datasheet abbreviation to enum value |
| testerkit_project(action="enum_reference") | Full enum abbreviation table (markdown) |
| testerkit_schema(yaml_type="part\|station\|instrument\|sequence\|fixture") | JSON Schema for a YAML kind |
| testerkit_discover() | Scan for connected instruments |
| testerkit_match(part_definition="...", project=...) | Check part against the project's stations |
| testerkit_run(project=..., test_path="..." or sequence="...", station_definition="...", uut_serial_number="...", relayed=[...]) | Start a run, returns `{run_id, status}` |
| testerkit_run_status(run_id="...") | Status, outcome and progress of any run in the project |
| testerkit_open(type="...", id="...") | Get browser URL for viewing |
</tools>

---

<phase id="1" name="Project and Datasheet">

Goal: Pick the project and extract electrical characteristics, pins, and test conditions from the datasheet.

<step id="1.1">
Choose the project folder.
- If the current folder, or a folder above it, has a `testerkit.yaml`, use that project and say so: `testerkit_project(action="init", path="<that folder>")` returns its `project_root`.
- Otherwise ask the user where to create it, suggesting `~/testerkit-<part_number>`, then call `testerkit_project(action="init", path="<user's chosen path>")`.
- A client with no current folder (Claude Desktop, for example) always asks.
</step>

<step id="1.2">
Read the datasheet file the user provides.
</step>

<step id="1.3">
Use testerkit_project(action="lookup_enum", id="...") to resolve datasheet abbreviations
(e.g. "FRES" → resistance_4w, "DCV" → dc_voltage) to correct MeasurementFunction enum values.
</step>

<step id="1.4">
Extract key information:
- Part number, name, description
- Pin definitions (designator, type, net)
- Electrical characteristics (voltage, current, power, timing)
- Test conditions (temperature, load, input voltage)
- Performance specs with limits (nominal, min, max, tolerance)

Pin types: power (supply/output rails), ground (return/reference),
signal (measured/stimulated, default), reference (voltage ref, not driven).
</step>

<step id="1.5">
Show the user:
1. Part summary with part number, name, datasheet info
2. Pin table (designator, type, net, purpose)
3. Characteristics table (name, function, direction, nominal value, test conditions)
4. Confidence assessment (0-100%, list any ambiguities or uncertain specs)
5. A contextual follow-up question specific to what you found
</step>

<gate id="1">
Present choices to the user via ask_user_input_v0 / AskUserQuestion.
Do NOT proceed until the user answers.
Emit: <gate-result phase="1" action="approved|revised" />
</gate>

</phase>

---

<phase id="2" name="Rung 1: One Test with Inline Limits">

Goal: a runnable test whose limits sit in the test file, running on mock instruments.

<step id="2.1">
Read the pattern: testerkit_project(action="read", path="template:test", project=project_root), and `testerkit_project(action="read", path="docs:tests/record-a-value")` for `verify` / `observe` / `stream`.
</step>

<step id="2.2">
Draft mock instrument fixtures for the roles the test uses (examples/03-inline-limits does the same). The draft replaces the scaffold's `tests/conftest.py` and is saved after gate 2, in step 2.5. Use the roles and return values that fit this part's datasheet.
</step>

<step id="2.3">
Generate **pytest-native** test code. Tests are plain pytest — no decorator, no base class. Use the TesterKit fixtures (`context`, `verify`, `observe`) and the `testerkit_limits` marker for inline limits. Sweeps use native `@pytest.mark.parametrize` or the `testerkit_sweeps` marker.

```python
# tests/test_<part>.py
import pytest


@pytest.mark.testerkit_limits(v_rail={"low": 3.2, "high": 3.4, "unit": "V"})
@pytest.mark.parametrize("vin", [4.5, 5.0, 5.5])
def test_rail_within_spec(vin, verify, psu, dmm):
    psu.set_voltage(vin)
    psu.enable_output()
    verify("v_rail", dmm.measure_dc_voltage())
```

Notes for good generation:
- Use `verify(name, v)` for judgment-bearing measurements — limits resolve by name from the marker, sequence or profile; raises `LimitFailure` on out-of-band
- Use `observe(name, v)` for record-only measurements and evidence — no judgment, never raises
- Use `stream(name, sample)` to push one time-series sample across a sweep
- Skip expensive reconfig in sweeps by asking the instrument; use `context.changed(k)` only for a setting that cannot be read back
- Take only fixtures that exist (the roles saved in step 2.2, plus the TesterKit fixtures and the sweep's argument names)
</step>

<step id="2.4">
Draft `tests/test_<part>.py` as the `content` of a save. Show it and the step 2.2 fixtures for review.
</step>

<gate id="2">
Present choices via ask_user_input_v0 / AskUserQuestion.
Do NOT proceed until the user answers.
Emit: <gate-result phase="2" action="approved|revised" />
</gate>

<step id="2.5">
Save the fixtures, replacing the scaffold's `tests/conftest.py`, then the test:

```python
testerkit_project(action="save", type="test", id="tests/conftest.py", content={"code": """
from unittest.mock import MagicMock

import pytest


@pytest.fixture
def dmm() -> MagicMock:
    inst = MagicMock()
    inst.measure_dc_voltage.return_value = 3.3
    return inst


@pytest.fixture
def psu() -> MagicMock:
    inst = MagicMock()
    inst.measure_voltage.return_value = 5.0
    return inst
"""}, project=project_root)
```

testerkit_project(action="save", type="test", id="tests/test_<part>.py", content={"code": "..."}, project=project_root).
</step>

<step id="2.6">
Run it on the mock instruments: testerkit_run(project=project_root, test_path="tests/test_<part>.py", no_sequence=True, uut_serial_number="TEST001", relayed=[]), poll testerkit_run_status(run_id=...), then show the results table and suggest next steps. The fixtures from step 2.2 are mocks, so no hardware is needed.
</step>

<gate id="2-run">
Show the results. Ask whether to stop here or continue to rung 2 (sequence), rung 3 (part spec), rung 4 (station and instrument definitions for real hardware), or rung 5 (profiles).
Emit: <gate-result phase="2-run" action="stop|continue" />
</gate>

</phase>

---

<phase id="3" name="Rung 2 (optional): Limits in a Sequence">

Goal: operators edit limits and sweeps without touching code.

<step id="3.1">
Read testerkit_project(action="read", path="docs:sequences/write-a-sequence"). Move the inline limits and sweeps into `sequences/<part>.yaml`. Each step names a test (`path.py::function` or `path.py::TestClass::method`) and carries any combination of `sweeps:`, `limits:`, `mocks:`, `characteristics:`. Limit shapes: `{low, high, unit, nominal?, comparator?}` for an explicit band, or, to bind to a part characteristic (needs rung 3), `<id>: {tolerance_pct: <n>}` for a measurement named after it (give a measurement its own name, with `characteristic: <id>` in the limit, only where one characteristic is measured more than once). A limit adds no pins to a loop: a step that loops over connections lists `characteristics:`, or the test uses `for_characteristic`.

```yaml
# sequences/<part>.yaml
limits:
  v_rail: {low: 3.2, high: 3.4, unit: V}

steps:
  - name: rail_within_spec
    test: tests/test_<part>.py::test_rail_within_spec
    sweeps:
      - {vin: [4.5, 5.0, 5.5]}
```

A `@pytest.mark.parametrize` on the step's test is honoured; a step that states `sweeps:` for the same argument names replaces it. Remove the marker limits the sequence now carries from the test.
</step>

<step id="3.2">
testerkit_schema(yaml_type="sequence"). Draft the sequence (`content={...}`) from the schema.
</step>

<gate id="3">
Present the sequence via ask_user_input_v0 / AskUserQuestion.
Do NOT proceed until the user answers.
Emit: <gate-result phase="3" action="approved|revised" />
</gate>

<step id="3.3">
Save it: testerkit_project(action="save", type="sequence", id="<part>", content={...}, project=project_root). Check it: testerkit_project(action="validate", path="sequences/<part>.yaml", project=project_root). Validation does not check the test's fixtures or arguments; running does.
</step>

<step id="3.4">
Run it: testerkit_run(project=project_root, sequence="<part>", uut_serial_number="TEST001", relayed=[]), poll testerkit_run_status(run_id=...), show results. Then ask whether to continue to the next rung.
</step>

</phase>

---

<phase id="4" name="Rung 3 (optional): Part Spec">

Goal: save the datasheet's characteristics as a part spec so limits can bind to them.

<step id="4.1">
testerkit_schema(yaml_type="part"). Show the draft spec (YAML preview) built from the phase 1 extraction. Highlight any uncertainties or missing fields. Characteristics use the Capability schema — the same four dicts (signals, conditions, controls, attributes) and `when:` matching as instrument definitions. In the characteristic's `bands:`, for limits, write the datasheet's minimum and maximum as `low` and `high`, or its nominal value and deviation as `nominal` and `accuracy`; a typical value goes in `typical` and never judges. Matching stations at rung 4 reads the bands too; a `signals:` entry is only for a range that no band states.
</step>

<step id="4.3">
End with specific observations about the spec — missing guardbands, additional testable specs you noticed, anything that looks off. Ask a CONTEXTUAL question, e.g.:
- "I notice the efficiency spec varies with load. Should we test at all three load points?"
- "The thermal limits assume natural convection. Are you adding a heatsink?"

If a sequence exists (rung 2), offer to bind its limits to the characteristics: rename each measurement to its characteristic and state `<id>: {tolerance_pct: <n>}`.
</step>

<gate id="4">
Present choices via ask_user_input_v0 / AskUserQuestion.
Do NOT proceed until the user answers.
Emit: <gate-result phase="4" action="approved|revised" />
</gate>

<step id="4.4">
Save with testerkit_project(action="save", type="part", id="<part_id>", content={...}, project=project_root) — the schema is validated server-side.
</step>

</phase>

---

<phase id="5" name="Rung 4 (optional): Station and Instrument Definitions">

Goal: for real hardware, define the instruments and the station that holds them. Instrument matching and quick entry for a missing instrument happen here.

<step id="5.1">
Consider passive components first: not every UUT pin needs a programmable instrument. A power resistor or voltage divider suffices for fixed operating points. Recommend programmable instruments only when the test needs dynamic control.
</step>

<step id="5.2">
See what the project has: testerkit_project(action="list", type="instrument", project=project_root), testerkit_project(action="list", type="station", project=project_root), and testerkit_discover() for connected hardware.
</step>

<step id="5.3">
For each instrument the part needs, ask what test equipment the user has:
- **Specific model** (e.g. "Keysight 34461A") with no definition in the project → the quick-entry path (`references/quick-entry.md`); it saves `instruments/{manufacturer}_{model}.yaml`
- **Exact specs wanted** → the catalog pipeline (`references/catalog-pipeline.md`) with the instrument's PDF
- **Generic type** (e.g. "some DMM") or **nothing yet** → copy a shipped generic definition: testerkit_project(action="new", type="instrument", id="<name>", template="generic_dmm", project=project_root). Templates: generic_dmm, generic_psu, generic_oscilloscope, generic_eload, generic_fgen, generic_smu. They give baseline capabilities for mocked testing; real instruments can replace them later.

Every instrument definition is one flat file, `instruments/<id>.yaml` (the file name is the id). Users can regroup them into subfolders later.

Check each saved file: testerkit_project(action="validate", path="instruments/<id>.yaml", project=project_root).
</step>

<step id="5.4">
With definitions in the project, testerkit_match(part_definition="<part_id>", project=project_root) returns the project's stations in three buckets (`compatible`, `partial`, `incompatible`), each row with its `coverage` and what is `missing`. Needs the part spec (rung 3). Present the stations that cover the part, or the `missing` list of the closest ones. Do NOT build requirements manually.
</step>

<step id="5.5">
testerkit_schema(yaml_type="station"). Build the station with each role's `definition:` naming an instrument id, a `resource_name` for real hardware, or `mock: true` with `mock_config` keys that are method names (e.g. measure_voltage, measure_current). Show it for approval.
</step>

<gate id="5">
Present choices via ask_user_input_v0 / AskUserQuestion.
Do NOT proceed until the user answers.
Emit: <gate-result phase="5" action="approved|revised" />
</gate>

<step id="5.6">
Save with testerkit_project(action="save", type="station", id="<station_id>", content={...}, project=project_root). The instrument fixtures are registered from the station's `instruments:` roles; tests take role names (`dmm`, `psu`) as arguments, so remove the mock fixtures from `tests/conftest.py` (step 2.2) once the station provides them.
</step>

<step id="5.7">
Confirm run parameters with the user, then testerkit_run(project=project_root, test_path=... or sequence=..., station_definition="<station_id>", uut_serial_number="SERIAL", relayed=["uut_serial_number"]). Name in `relayed` only what the user named or said yes to (`[]` if you chose it). Poll testerkit_run_status(run_id=...), then read the stored run with testerkit_runs. With no `sequence` the project's `default_sequence` runs, and `test_path` narrows it; `no_sequence=True` runs the path without a sequence. Show results and suggest next steps.
</step>

</phase>

---

<phase id="6" name="Rung 5 (optional): Profiles">

Goal: one sequence, different limits and sweeps per test phase (development, characterization, production).

<step id="6.1">
Read testerkit_project(action="read", path="docs:profiles/write-a-profile") and show the user the profile shape. Profiles live in `profiles/<name>.yaml`; list existing ones with testerkit_project(action="list", type="profile", project=project_root).
</step>

<step id="6.2">
Show the user the profile you propose, and on approval save it: testerkit_project(action="save", type="profile", id="<name>", content={...}, project=project_root). `content` is the profile's fields (no `id`; the file name is the name). Then check it: testerkit_project(action="validate", path="profiles/<name>.yaml", project=project_root).
</step>

<checkpoint phase="6">
Emit: <phase-complete id="6" />
</checkpoint>

</phase>

---

<reference name="Key Rules">
- mock_config keys are method names (e.g., measure_voltage, measure_current)
- Standard Python math: Instruments return float. Use standard arithmetic.
- Characteristics: set `function:` + `direction:` (input/output); valid MeasurementFunction values are in testerkit_schema(yaml_type="part").
- Instrument fixtures are auto-registered from the active station's `instruments:` dict — no conftest.py boilerplate once a station exists. Tests use role names (e.g. `dmm`, `psu`) as fixture parameters directly.
- Instrument definitions are saved flat: `instruments/<id>.yaml`.
</reference>
