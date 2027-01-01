---
name: instrument-quick-entry
description: Quickly create an instrument definition from Claude's knowledge of common instruments. No datasheet needed for well-known models.
---

# Instrument Quick Entry

<overview>
Create a basic instrument definition for a known instrument using Claude's existing knowledge.
This path needs no PDF parsing and no multi-phase extraction; use it for common instruments.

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
| project | Yes | Project root path (has `testerkit.yaml` and an `instruments/` folder). Pass it as `project=` in every call below |
</inputs>

<rules>
- Use your knowledge of the instrument - do NOT hallucinate specs you're unsure of
- If you don't know the instrument well, say so and suggest the catalog pipeline (`references/catalog-pipeline.md`)
- Do NOT add `datasheet:` - that key means the definition was checked against a datasheet, and a quick entry was not. Add it later, after you or the user check the definition against the instrument's datasheet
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

<step id="1.3">
Check the project does not already define this instrument: call `testerkit_project(action="list", type="instrument", project=project)` and look for the manufacturer and model. If a definition exists, tell the user and stop; do not create a second file with the same id (two files with one id fail to load).
</step>

</phase>

---

<phase id="2" name="Generate Instrument Definition">

<step id="2.1">
TesterKit ships six generic definitions as templates, one per type: DMM (`generic_dmm`), PSU (`generic_psu`), oscilloscope (`generic_oscilloscope`), electronic load (`generic_eload`), function generator (`generic_fgen`) and SMU (`generic_smu`). The template ids use short forms; the `type:` value you write in step 2.2 must use the full canonical name (`electronic_load`, `function_generator`).

You do not need a template to write the quick entry: the YAML in step 2.2 is complete on its own, and a template is not read during a run. To see a template's shape first, read the shipped file. Copy it only after the user approves the draft in step 2.3, because the call writes the file immediately:

```python
testerkit_project(action="new", type="instrument", id="<NAME>", template="<template id>", project=project)
```

(the CLI equivalent is `testerkit instrument new [NAME] --from <template id>`). This call writes the file immediately, to `instruments/<NAME>.yaml` (`NAME` defaults to the template id; it takes letters, digits, `_` and `-` only). That file is a separate definition from the one you save in Phase 3 (`instruments/{manufacturer}_{model}.yaml`): the copy has an empty `model:` and stays in `instruments/` until the user deletes it. Only copy a template with the user's agreement, and give a `NAME` that differs from the Phase 3 id (`{manufacturer}_{model}`): two files with the same id break the instrument list.

If the command fails with "the instrument definition already exists", `instruments/<NAME>.yaml` is already there: pass a different `NAME`, or use the existing file. The command never overwrites.

A variant definition (an option code on a base instrument) can name a `base:` definition inside the project's `instruments/` folder, only there. A quick entry does not set `base:`; for `base:` see `testerkit_project(action="read", path="docs:configuration/base-definitions")`.

If the instrument's type is not one of these six (a spectrum analyzer, DAQ, LCR meter, counter, power meter and so on), there is no template. Write step 2.2's YAML with that type's canonical name, taken from the `InstrumentType` list (`testerkit_project(action="read", path="docs:reference/value-lists")`), and use the channel and capability shapes from the instrument schema reference (`testerkit_project(action="read", path="docs:reference/instrument-file")`). If you are not confident about the type's capabilities, recommend the catalog pipeline and stop.
</step>

<step id="2.2">
Generate the instrument YAML with:

```yaml
manufacturer: {Manufacturer}
model: "{Model}"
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

Each `capabilities:` entry has `function`, `direction` and `signals` (a range per signal, with a unit); the full shape and the `channels:` shape are in `testerkit_project(action="read", path="docs:reference/instrument-file")`, sections "Capabilities" and "Channels", and the allowed `function` values in `testerkit_project(action="read", path="docs:reference/value-lists")`, section "Functions". Follow that page when you write the entries; a made-up `function` name fails to load.

Key rules for quick entries:
- Quote `model`: a model that is all digits (a Keithley "2400") fails to load unquoted
- If you list nothing under `channels:` or `capabilities:`, delete the key (or write `{}` / `[]`); a key left with only comments fails to load
- `type` is a canonical instrument type name (the six above, or another name from the `InstrumentType` list; `type` is advisory, so an unknown name such as `lcr` loads as written with no warning — check the spelling against the list); a synonym such as `scope` or `power_supply` loads with a warning and is stored under the canonical name, so write the canonical name
- Do not write `scaffold: true` or `id:`; both are load errors (the file name is the id)
- Optional provenance keys: `datasheet:` (path or URL, set only when the definition was checked against a datasheet) and `revision:` (the datasheet or hardware revision the definition describes)
- Ranges should be conservative (understate rather than overstate)
- Channel count should match your knowledge of the model
</step>

<step id="2.3">
Show the draft to the user for approval before saving.
</step>

</phase>

---

<phase id="3" name="Save Definition">

<step id="3.1">
Save flat, with `testerkit_project(action="save", type="instrument", id="{manufacturer}_{model}", content={...}, project=project)`: it writes `instruments/{manufacturer}_{model}.yaml` (for example `instruments/keysight_34461a.yaml`). Use lowercase letters, digits and `_` in the id. The file name stem is the definition's id, which a station's `definition:` and another definition's `base:` refer to. Users can regroup definitions into subfolders later (a variant moves with its base). If the file already exists the save is refused: `get` it and pass its `version` to change it.
</step>

<step id="3.2">
Validate with `testerkit_project(action="validate", path="instruments/{manufacturer}_{model}.yaml", project=project)`; it returns `{files: [{file, status, errors, warnings, notes}], passed, failed}`. If it reports errors, fix the file and validate again. Then call `testerkit_project(action="list", type="instrument", project=project)`: it names each file that did not load, including two files that share an id, which validating one file does not catch. Only then report success.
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
I recommend using the catalog pipeline (`references/catalog-pipeline.md`) with the instrument's datasheet
to ensure accurate specifications.
```

</examples>

<see_also>
- `../SKILL.md` - routing between the pipelines
- `testerkit_project(action="read", path="docs:reference/instrument-file")` - the definition YAML shape
- `testerkit_project(action="read", path="docs:reference/capability-cookbook")` - worked recipes
- the `testerkit-stations` skill - how a station uses the definition
</see_also>
