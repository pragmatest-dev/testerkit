# Datasheet → tests with Claude Code

Walks through the `datasheet-to-test` workflow end-to-end: from a part datasheet PDF to a runnable pytest suite, with operator approval at every step. This flow chains spec extraction, instrument selection, station config, and test scaffolding into one conversation, with an approval gate at each step.

For motivation see [why AI integration](../../concepts/overview/ai-integration.md). For the full inventory of what ships, see the [skills reference](../../reference/overview/skills.md).

## Prerequisites

- TesterKit installed (`pip install testerkit`)
- A part datasheet PDF on disk
- Claude Code installed and authenticated, with access to a high-capability model on your plan (Opus, GPT-5 / o-series, Gemini 2.5 Pro, or equivalent — the workflow does heavy PDF extraction)
- Instrument definitions in your project's `instruments/` folder. Phase 2b recommends from those files only. To start from a template, copy one in: `testerkit instrument new --from generic_dmm` (the shipped templates are `generic_dmm`, `generic_psu`, `generic_oscilloscope`, `generic_eload`, `generic_fgen`, `generic_smu`)

If you don't have Claude Code, swap to any client that supports MCP — the steps work the same, only the invocation differs. See the [skills reference](../../reference/overview/skills.md#install--cross-tool) for the matrix.

## One-time setup

Register TesterKit's MCP server with Claude Code:

```bash
testerkit setup claude-code
```

This does three things ([full reference](../../reference/overview/skills.md#install--cross-tool)):

1. Registers TesterKit as an MCP server (`claude mcp add testerkit -- <testerkit-bin> mcp serve`)
2. Copies the 12 `testerkit-*` Agent Skills, including `testerkit-datasheets`, into `./.claude/skills/`
3. Writes or merges `./CLAUDE.md` with the TesterKit project instructions

Restart Claude Code after `testerkit setup` so it picks up the new server.

Confirm MCP registration:

```bash
claude mcp list
```

TesterKit should appear in the list. If it doesn't, re-run `testerkit setup claude-code` and check the printed error.

## Invoke the workflow

Open Claude Code in your project directory. Start a new conversation with this prompt:

```text
Run the datasheet-to-test workflow on this datasheet:
./datasheets/my_part.pdf
```

Claude fetches the workflow prompt via MCP (`prompts/get datasheet-to-test`) and begins **Phase 1**.

## The phases

The workflow STOPS at every gate. You approve, edit, or reject before it moves on.

### Phase 1 — Parse datasheet

Claude reads the PDF, extracts:

- Pin definitions (names, types, signal directions)
- Electrical characteristics (voltage ranges, current draws, accuracy specs)
- Test conditions (temperature, supply voltage points)

You see a structured summary. Approval gate: "Here's what I extracted, anything missing or wrong?"

Common edits at this gate:
- Renaming pins to match your team's convention
- Adding characteristics the datasheet implies but doesn't tabulate (e.g., quiescent current at no-load)
- Removing characteristics you don't intend to test

### Phase 2 — Save part spec

Claude saves the spec to `parts/<id>.yaml`. The spec uses the same [Capability schema](../../reference/instruments/schema.md) as instrument definitions. TesterKit validates the YAML as it saves; you'll see Claude correct shape errors in-flight if it tries to save something invalid.

Approval gate: review the saved YAML. Edit directly if you want — the agent re-reads on the next step.

### Phase 2b — Recommend instruments

Claude calls `testerkit_match(requirements=[...])` with one requirement per characteristic (`function`, `direction`, and `low` / `high` / `unit`) and proposes instruments that cover the part's specs (see [how capability matching works](../../concepts/configuration/capabilities.md)). It reads the definitions in your project's `instruments/` folder only. Three outcomes:

| Outcome | What Claude proposes |
|---|---|
| Your definitions have matches | Shortlist of matched definitions with capability coverage |
| No definitions / no matches | Asks what equipment you have available |
| Mixed | Matches for some, asks about gaps |

If you have a specific model with no definition yet, Claude offers three paths:

1. **Quick entry (fast, approximate):** ask Claude to write an instrument definition from just the model number using its prior knowledge. The file carries no `datasheet:` key, because it was not checked against one. Good for a quick start, not production-accurate.
2. **Template:** `testerkit instrument new --from generic_dmm` copies a shipped template into `instruments/`. Approximate capabilities, fine for mocked development.
3. **Accurate, for production:** ask Claude to run the `testerkit-datasheets` pipeline on the instrument's datasheet PDF. The definition is correct to the datasheet and carries `datasheet:`.

Pick whichever fits where you are: a template if you're sketching, quick entry for well-known instruments, the full datasheet for the definition a production station relies on.

### Phase 3 — Create station config

Claude generates `stations/<id>.yaml` wiring the selected instruments to roles (`psu`, `dmm`, `uut_load`, etc.) with realistic mock values. TesterKit validates the wiring when it saves.

Approval gate: review the wiring. Most edits here are around VISA resource strings (the agent has no way to discover your bench's actual `TCPIP::*::INSTR` addresses unless you've already populated them or it can call `testerkit_discover` against a live bench).

### Phase 4 — Generate tests

Two files generated:

- `tests/test_<part>.py` — pytest-native test code using the TesterKit fixtures (`context`, `verify`, `measure`, plus instrument role fixtures like `psu`, `dmm`)
- `sequences/<part>.yaml` — a [sequence](../execution/sequences.md) with `sweeps:`, `limits:`, `mocks:` per step for operator-editable values (saved with `testerkit_project(action="save", type="sequence", ...)`)

The generated tests use:
- `verify(name, value)` for judgment-bearing measurements — limits resolve from the active part spec / sequence step / profile, raises on out-of-band
- `measure(name, value)` for record-only setup readouts
- `context.changed("vin")` in parametrized sweeps to skip expensive reconfig
- Native `@pytest.mark.parametrize` for code-owned sweeps; a step's `sweeps:` for operator-edited sweeps

Approval gate: review both files. Edit directly — pytest and the YAML are the source of truth, not Claude's memory of what it generated.

### Phase 5 — Execute and analyze

Claude calls `testerkit_run(test_path="tests/test_<id>.py", station_definition="<station_id>", uut_serial_number="<UUT-SERIAL>", mock_instruments=True, project=<root>)`, which starts the run and returns `{run_id, status}` at once; `testerkit_run_status` reports its progress. To run the sequence from phase 4 instead of the bare test file, Claude calls `testerkit_run(sequence="<part>", station_definition=..., uut_serial_number=..., project=...)`; `test_path` is optional, and with neither `test_path` nor `sequence` the project's `default_sequence` runs.

Claude shows you the results table — rows are measurements, columns are sweep axes, cells colored pass/fail/skip. From here you can ask follow-ups:

- "Why did the load=0.8 row fail at vin=4.5?" → Claude pulls the measurement detail via `testerkit_runs` + `testerkit_steps`
- "Open this run in the browser" → `testerkit_open(type="run", id=<run-id>)` returns a `testerkit serve` URL
- "Tighten the output_voltage tolerance to ±1%" → Claude edits the sequence's limit and re-runs

## What's actually saved to your project

After the workflow completes, your project tree has:

```text
my_project/
├── testerkit.yaml                          # set by testerkit_project init
├── parts/
│   └── <id>.yaml                        # phase 2
├── stations/
│   └── <station_id>.yaml                # phase 3
├── sequences/
│   └── <part>.yaml                   # phase 4 sequence
├── tests/
│   └── test_<part>.py                # phase 4
└── instruments/                         # only if Phase 2b added an instrument definition
    └── <instrument>.yaml
```

Every file is plain YAML or Python. Git diffs work. Code review works. If you want to delete the AI from the loop, `pytest tests/` still runs the test.

## When things go wrong

| Symptom | Cause | Fix |
|---|---|---|
| Claude can't find the workflow | MCP server not registered or Claude not restarted after `testerkit setup` | `claude mcp list` to verify; restart Claude Code |
| Agent loops trying to save an invalid YAML | The save was rejected because the YAML didn't match the schema | Let it iterate — validation is the feedback signal; or stop it and edit the YAML by hand |
| Steps end `ERRORED` with "`verify('<name>', ...)` has no limit" | Phase 4 generated `verify()` calls without limits, and no sequence / part spec covers them, in a phase that requires `verify_limit_configured` | Add limits to the sequence's `limits:` block (or a part characteristic), write `<name>: null` under `limits:` to record the value without judging it, or switch the calls to `measure()` for characterization-only. Every built-in phase list requires this (`development` requires only this); see [`verify` with no limit](../execution/limits.md#verify-with-no-limit--the-phase-decides) |
| Instrument match returns nothing | `instruments/` is empty or the requirements aren't covered | Copy a template with `testerkit instrument new --from generic_dmm`, or run the `testerkit-datasheets` pipeline on the datasheets of the missing instruments |
| Agent picks the wrong instrument | The capability match is correct but the agent's preference doesn't match yours | Tell it directly: "I want the Keithley 2400 for the load instead of the eload" — it'll update the station and re-validate |

## Variations

Three ways to use this flow short of the full pipeline:

1. **Just part spec.** Stop after Phase 2. You get a part YAML; do station + tests by hand.
2. **Part + tests, mock instruments.** Stop after Phase 4, copy the `generic_*` templates into `instruments/` for Phase 2b, run `pytest --mock-instruments`. No real hardware needed; useful for test-code review before the bench is ready.
3. **Incremental update.** Re-invoke the workflow on a part that already has files. The agent reads the existing YAMLs and proposes diffs rather than from-scratch generation.

## See also

- [Concepts: why AI integration](../../concepts/overview/ai-integration.md) — motivation
- [Reference: skills](../../reference/overview/skills.md) — full inventory of workflows, agents, MCP tools
- [How-to: MCP integration](../overview/mcp-integration.md) — per-client setup detail
- [Reference: instrument definition schema](../../reference/instruments/schema.md) — the shape part spec and instrument definitions share
- [Tutorial step 3: pytest-native tests](../../tutorial/03-fixtures.md) — what the generated test code looks like in context
