---
name: instrument-quick-entry
description: Quickly create an instrument definition from Claude's knowledge of common instruments. No datasheet needed for well-known models.
---

# Instrument Quick Entry

<overview>
Create a basic instrument definition for a known instrument using Claude's existing knowledge.
This is a FAST path for common instruments - no PDF parsing, no multi-phase extraction.

Use this when:
- Discovered an instrument with no definition in the project's `instruments/` folder
- Need to get started quickly
- Instrument is well-known (Keysight, Tektronix, Rigol, Fluke, etc.)

Use the catalog pipeline (`references/catalog-pipeline.md`) instead when:
- Instrument is obscure or specialized
- You need exact accuracy specifications
- You need full condition matrices
</overview>

<inputs>
| Input | Required | Description |
|-------|----------|-------------|
| manufacturer | Yes | Instrument manufacturer (e.g., "Keysight") |
| model | Yes | Model number (e.g., "34461A") |
| project | Yes | Project root path |
</inputs>

<rules>
- Use your knowledge of the instrument - do NOT hallucinate specs you're unsure of
- If you don't know the instrument well, say so and suggest the catalog pipeline (`references/catalog-pipeline.md`)
- Do NOT add `datasheet:` - that key means the definition was checked against a datasheet, and a quick entry was not. Add it later, after checking
- Use conservative/approximate ranges - better to understate than overstate
- Include only capabilities you're confident about
</rules>

---

<phase id="1" name="Identify Instrument">

<step id="1.1">
Confirm you know this instrument. State:
- What type of instrument it is (DMM, PSU, oscilloscope, etc.)
- Key capabilities you know it has
- Confidence level (high/medium/low)

If confidence is LOW, recommend the catalog pipeline (`references/catalog-pipeline.md`) instead and stop.
</step>

<step id="1.2">
Ask the user to confirm the instrument type if there's any ambiguity.
</step>

</phase>

---

<phase id="2" name="Generate Instrument Definition">

<step id="2.1">
Pick the matching generic template for reference. The generic definitions are templates, not run-time lookups; copy one into the project with
`testerkit instrument new [NAME] --from <generic>`:
- DMM: `testerkit instrument new --from generic_dmm`
- PSU: `testerkit instrument new --from generic_psu`
- Oscilloscope: `testerkit instrument new --from generic_oscilloscope`
- Electronic Load: `testerkit instrument new --from generic_eload`
- Function Generator: `testerkit instrument new --from generic_fgen`
- SMU: `testerkit instrument new --from generic_smu`

A definition's `base:` resolves only to a definition inside the project's `instruments/` folder, so copy the template first.
</step>

<step id="2.2">
Generate the instrument YAML with:

```yaml
manufacturer: {Manufacturer}
model: {Model}
name: {Manufacturer} {Model} {brief description}
description: {One-line description of the instrument}
type: {dmm|psu|oscilloscope|function_generator|electronic_load|smu}

channels:
  # Based on your knowledge of this model

capabilities:
  # Only capabilities you're confident about
  # Use approximate ranges - round to common values
  # Include function, direction, signals with ranges
```

Key rules for quick entries:
- `type` must be a canonical instrument type name (oscilloscope, function_generator, electronic_load, psu, dmm, smu) - never scope, fgen, eload or power_supply
- Do not write `scaffold: true` - that key is a load error ("delete it; add `datasheet:` when the definition was checked against one")
- The optional keys are `datasheet:` (path or URL, set when the definition was checked against a datasheet) and `revision:`
- Ranges should be CONSERVATIVE (understate rather than overstate)
- Only include capabilities you're confident about
- Channel count should match your knowledge of the model
</step>

<step id="2.3">
Show the draft to the user for approval before saving.
</step>

</phase>

---

<phase id="3" name="Save Definition">

<step id="3.1">
Save to: instruments/{manufacturer}/{manufacturer}_{model}.yaml

Create the manufacturer directory if it doesn't exist.
</step>

<step id="3.2">
Validate with:
```bash
uv run python -c "from pathlib import Path; from testerkit.store import load_catalog_entry; load_catalog_entry(Path('instruments/{manufacturer}/{manufacturer}_{model}.yaml'))"
```
</step>

<step id="3.3">
Report success and remind user:
- Ranges are approximate; the definition has no `datasheet:` key because it was not checked against one
- Run the catalog pipeline (`references/catalog-pipeline.md`) later for exact specs if needed
</step>

</phase>

---

<examples>

**Example 1: Well-known DMM**
```
User: quick entry Keysight 34461A

Claude: I know this instrument well (high confidence):
- 6.5 digit digital multimeter
- DC/AC voltage, DC/AC current, 2/4-wire resistance
- Frequency, period, capacitance, temperature
- Single channel

[Generates instrument definition with conservative ranges]
```

**Example 2: Unknown instrument**
```
User: quick entry Acme XYZ-9000

Claude: I don't have reliable information about the Acme XYZ-9000.
I recommend using the catalog pipeline (`references/catalog-pipeline.md`) with the part datasheet
to ensure accurate specifications.
```

</examples>
