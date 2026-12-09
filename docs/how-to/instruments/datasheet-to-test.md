# Datasheet → tests with Claude Code

Walks through the `datasheet-to-test` workflow end-to-end: from a part datasheet PDF to a runnable pytest suite. This flow chains spec extraction, instrument selection, station config, test scaffolding, and a first run into one conversation, with your approval at each step.

For motivation see [why AI integration](../../concepts/overview/ai-integration.md). For the full inventory of what ships, see the [skills reference](../../reference/overview/skills.md).

## Prerequisites

- TesterKit installed (`pip install testerkit`)
- A part datasheet PDF on disk
- Claude Code installed and authenticated, with access to a high-capability model on your plan (the workflow does heavy PDF extraction)
- A project directory to work in. This is the directory you run `testerkit setup claude-code` from and open Claude Code in, and the one you give the workflow when it asks where to create the project (see [Invoke the workflow](#invoke-the-workflow)). Put the instrument definitions you already have in its `instruments/` folder. To start from a template, run [`testerkit instrument new --from generic_dmm`](../../reference/cli.md#testerkit-instrument-new) from that directory: it writes `instruments/<name>.yaml` under the directory you run it in (the shipped templates are `generic_dmm`, `generic_psu`, `generic_oscilloscope`, `generic_eload`, `generic_fgen`, `generic_smu`)

If you don't have Claude Code, swap to any MCP client (GPT-5, Gemini 2.5 Pro and similar models work the same way) — the steps work the same, only the invocation differs. See the [skills reference](../../reference/overview/skills.md#install--cross-tool) for the matrix.

## One-time setup

Register TesterKit's MCP server with Claude Code:

```bash
testerkit setup claude-code
```

This does three things ([full reference](../../reference/overview/skills.md#install--cross-tool)):

1. Registers TesterKit as an MCP server (`claude mcp add testerkit -- <testerkit-bin> mcp serve`)
2. Copies the 12 `testerkit-*` Agent Skills, including [`testerkit-datasheets`](../../reference/overview/skills.md#the-12-skills), into `./.claude/skills/`
3. Writes or merges `./CLAUDE.md` with the TesterKit project instructions

Items 2 and 3 write into the current directory, so run the command from your project directory (the one from the prerequisites), the directory you open Claude Code in. It also installs the skills in the same place as your `instruments/` folder.

Restart Claude Code after `testerkit setup` so it picks up the new server.

Confirm MCP registration:

```bash
claude mcp list
```

TesterKit should appear in the list. If it doesn't, re-run `testerkit setup claude-code` and check the printed error.

## Invoke the workflow

Open Claude Code in your project directory (the directory where you ran `testerkit setup claude-code`). Start a new conversation with this prompt:

```text
Run the datasheet-to-test workflow on this datasheet:
./datasheets/my_part.pdf
```

Claude loads the `datasheet-to-test` workflow from TesterKit. The workflow opens by asking where to create the project: it suggests `~/testerkit-<part_number>` and runs `testerkit_project(action="init", ...)` at the path you choose, which writes `testerkit.yaml`. Every later call passes that project root.

Answer that first question with the directory you prepared, the one holding `.claude/skills/` and `instruments/`, not the suggested default. If you accept the default, the project is a new directory with none of your instrument definitions, and the skills and `CLAUDE.md` stay behind in the other one. An existing project is not required first. Init skips files that already exist rather than overwriting them, and it also adds `pyproject.toml`, `fixtures/`, `reports/` and a git repository where they are missing; run `uv sync` in the project before you run pytest by hand.

## The phases

The workflow has six steps: Phase 1 parses the datasheet, Phase 2 saves the part spec, Phase 2b recommends instruments, Phase 3 creates the station config, Phase 4 generates tests, and Phase 5 runs them and analyzes the results. It STOPS at every gate. You approve, edit, or reject before it moves on.

### Phase 1 — Parse datasheet

Claude reads the PDF, extracts:

- Pin definitions (designator, net, type)
- Electrical characteristics (voltage ranges, current draws, accuracy specs)
- Test conditions (temperature, supply voltage points)

You see a structured summary. Approval gate: "Here's what I extracted, anything missing or wrong?"

Common edits at this gate:
- Renaming pins to match your team's convention
- Adding characteristics the datasheet implies but doesn't tabulate (e.g., quiescent current at no-load)
- Removing characteristics you don't intend to test

### Phase 2 — Save part spec

Claude saves the [part spec](../../concepts/configuration/parts.md) to `parts/<id>.yaml`; `<id>` is the part id Claude proposes, normally the part number, and you can rename it at the gate. The spec uses the same [Capability schema](../../reference/instruments/schema.md) as instrument definitions. TesterKit validates the YAML as it saves; if Claude tries to save something invalid, you'll see it fix the rejected fields and save again.

Approval gate: review the saved YAML. You can edit it directly; Claude re-reads it on the next step.

### Phase 2b — Recommend instruments

Claude calls [`testerkit_match`](../overview/mcp-integration.md#the-mcp-tools)`(part_definition="<id>", project=<root>)`. TesterKit derives the requirements from the part's saved characteristics, so Claude does not build them by hand (see [how capability matching works](../../concepts/configuration/capabilities.md)). It scores the project's stations, not the loose files in `instruments/`: an instrument definition counts only when a station's role points at it. The result lists those stations as compatible, partial or incompatible, each with its coverage and what is missing.

A project the workflow just created has no stations yet; Phase 3 creates the first one. So on a first run the match reports no stations and Claude asks what equipment you have. Your `instruments/` files come into play in Phase 3, when Claude wires them into a station. After Phase 3 you can ask Claude to run the match again to see the coverage of the new station. Three outcomes:

| Outcome | What Claude proposes |
|---|---|
| A station covers the part | The covering stations, with their coverage |
| Only partial matches | The closest stations and what each is missing |
| No stations, or none cover the part | Asks what equipment you have available |

If you have a specific model with no definition yet, Claude offers three paths:

1. **Quick entry (fast, approximate):** ask Claude to write an instrument definition from just the model number using its prior knowledge. The file carries no `datasheet:` key, because Claude did not check it against one. Good for a quick start, not production-accurate.
2. **Template:** `testerkit instrument new --from generic_dmm` copies a shipped template into the `instruments/` folder of the directory you run it in; run it from the project directory. Approximate capabilities, fine for mocked development.
3. **Accurate, for production:** ask Claude to run the `testerkit-datasheets` pipeline on the instrument's datasheet PDF. That pipeline works from the datasheet itself instead of Claude's memory.

Pick whichever fits where you are: a template if you're sketching, quick entry for well-known instruments, the full datasheet for the definition a production station relies on.

### Phase 3 — Create station config

Claude generates [`stations/<id>.yaml`](../../concepts/configuration/stations.md) wiring the selected instruments to roles (`psu`, `dmm`, `uut_load`, etc.). A role is the station's name for an instrument, and each role becomes a pytest fixture in your tests. TesterKit validates the wiring when it saves.

Claude first runs `testerkit_discover` to look for connected instruments. If it finds none, the station uses `mock: true` with simulated readings instead of real addresses. Claude can't know your bench's actual `TCPIP::*::INSTR` VISA resource strings unless discovery finds them or you've already populated them.

Approval gate: review the wiring. Before a real-hardware run, replace the placeholder addresses and mock settings in `stations/<id>.yaml` with the real ones; a real run against placeholder addresses fails to connect.

### Phase 4 — Generate tests

Claude always writes the test file. It also writes a sequence when operators need to edit values; say so before or at the Phase 4 gate. Otherwise the limits live in markers in the test file:

- `tests/test_<part>.py` — pytest-native test code using the TesterKit fixtures [`context`, `verify`, `observe`](../../reference/pytest/fixtures.md), plus [instrument role fixtures](../../reference/pytest/fixtures.md#per-role-auto-fixtures) like `psu`, `dmm` (each hands the test the instrument wired to that role)
- `sequences/<part>.yaml` (optional) — a [sequence](../execution/sequences.md) with `sweeps:`, `limits:`, `mocks:` per step (`mocks:` holds the simulated instrument readings used in mock mode), for operator-editable values

The generated tests use:
- `verify(name, value)` for measurements checked against a limit (pass/fail) — limits resolve from the active part spec / sequence step / [profile](../execution/profiles.md) (see [where limits come from](../execution/limits.md#where-limits-come-from)), and it raises when the value is out of band
- `observe(name, value)` for record-only readouts such as setup readings and characterization
- [`context.changed("vin")`](../execution/test-context.md) in parametrized sweeps to skip expensive reconfig
- Native `@pytest.mark.parametrize` for code-owned sweeps; a step's [`sweeps:`](../execution/vector-expansion.md) for operator-edited sweeps

Approval gate: review both files. Edit directly — pytest and the YAML are the source of truth, not Claude's memory of what it generated.

### Phase 5 — Execute and analyze

Claude first confirms the run parameters with you. Then it calls [`testerkit_run`](../overview/mcp-integration.md#testerkit_run)`(test_path="tests/test_<part>.py", station_definition="<station_id>", uut_serial_number="<UUT-SERIAL>", project=<root>)`, which starts the run in the background; [`testerkit_run_status`](../overview/mcp-integration.md#testerkit_run_status) reports its progress.

That call passes `test_path` and no `sequence`, so it runs the bare test file with no sequence: the sequence's step `limits:` and `mocks:` from Phase 4 do not apply, and a `verify()` resolves its limit from the part spec or the test's own markers. The project's `default_sequence` does not apply either, because a run that names a test path ignores it (see [selecting a sequence](../../reference/configuration.md#selecting-a-sequence)). To run with the sequence from Phase 4, Claude calls `testerkit_run(sequence="<part>", station_definition=..., uut_serial_number=..., project=...)` instead. `test_path` is optional, and with neither `test_path` nor `sequence` the project's `default_sequence` runs. Ask for the sequence form when you want the Phase 4 limits and mocks.

Which instruments are mocked follows the project's mock setting unless you ask Claude to pass `mock_instruments=True` (mock mode) or `False` (real hardware). The run's [test phase](../../reference/configuration.md#phase-requirements) comes from the active profile's `test_phase:`, else the `--test-phase` flag or `TESTERKIT_TEST_PHASE`, else `development`; ask Claude to pass `test_phase=` to name another. TesterKit stamps the run `development` whatever you request when instruments are mocked, auto-confirm is on, or the project has uncommitted changes — a project the workflow just created has uncommitted files, so commit it first if the phase matters. If the run stops for a question to the operator or a required input, the question shows up in `testerkit_dialogs`; ask Claude to answer it, or pass `inputs=` or `auto_confirm=True` when it starts the run.

Claude shows you the results, with measurements as rows and a pass or fail per judged measurement. From here you can ask follow-ups:

- "Why did the load=0.8 row fail at vin=4.5?" → Claude finds the failing run and step via `testerkit_runs` + `testerkit_steps`, which give the failing vector's inputs and outcome; ask for the run's measurements to see the value and limit
- "Open this run in the browser" → `testerkit_open(type="run", id=<run-id>)` returns a [`testerkit serve`](../../reference/cli.md#testerkit-serve) URL
- "Tighten the output_voltage tolerance to ±1%" → Claude edits the sequence's limit and re-runs

## What's saved to your project

After the workflow completes, your project tree has:

```text
my_project/
├── testerkit.yaml                       # written by the project init at the start
├── instruments/                         # your definitions, plus any Phase 2b added
│   └── <instrument>.yaml
├── parts/
│   └── <id>.yaml                        # phase 2
├── stations/
│   └── <station_id>.yaml                # phase 3
├── sequences/
│   └── <part>.yaml                      # phase 4 sequence (if you asked for one)
└── tests/
    └── test_<part>.py                   # phase 4
```

Every file is plain YAML or Python. Git diffs work. Code review works. To drop the AI from the loop, run pytest yourself with the station and sequence Claude used, for example `pytest --station=<station_id> --sequence=<part> --uut-serial=<UUT-SERIAL>` (add `--mock-instruments` with no hardware; the flags are listed in the [pytest-native reference](../../reference/overview/pytest-native.md#command-line-flags)). A bare `pytest tests/` never applies the sequence, because `default_sequence` runs only when the command names no test path; plain `pytest` applies it when `testerkit.yaml` sets `default_sequence`. Without a sequence, run the test file with no `--sequence`: limits then come from markers or the part spec. Check the result with `testerkit runs` or `testerkit show <run_id>`.

## When things go wrong

| Symptom | Cause | Fix |
|---|---|---|
| Claude can't find the workflow | MCP server not registered or Claude not restarted after `testerkit setup` | `claude mcp list` to verify; restart Claude Code |
| Claude loops trying to save an invalid YAML | TesterKit rejected the save because the YAML didn't match the schema | Let it iterate — validation is the feedback signal; or stop it and edit the YAML by hand |
| Steps end `ERRORED` with "`verify('<name>', ...)` has no limit" | Phase 4 generated `verify()` calls without limits, and no sequence / part spec covers them, in a test phase that requires `verify_limit_configured` (the check that every `verify()` has a limit). A run of `tests/test_<part>.py` without `sequence=` does not load the sequence's limits | Run with the sequence (`testerkit_run(sequence="<part>", ...)`), add limits to the sequence's `limits:` block (or a part characteristic), write `<name>: null` under `limits:` to record the value without judging it, or switch the calls to [`measure()`](../../reference/pytest/fixtures.md#measure--function) (it records a value without a pass/fail judgement, for characterization-only). Every built-in phase list requires this (`development` requires only this); see [`verify` with no limit](../execution/limits.md#verify-with-no-limit--the-phase-decides) |
| Instrument match returns nothing | The project has no stations (always true on a fresh project), or none cover the part's characteristics | Continue to Phase 3 so Claude builds a station from your instrument definitions, then ask it to run the match again. If the instruments are missing, copy a template with `testerkit instrument new --from generic_dmm` or run the `testerkit-datasheets` pipeline on their datasheets first. Adding definitions alone does not change the match until a station uses them |
| Claude picks the wrong instrument | The capability match is correct but Claude's preference doesn't match yours | Tell it directly: "I want the Keithley 2400 for the load instead of the eload" — it'll update the station and re-validate |

## Variations

Three ways to use this flow short of the full pipeline:

1. **Just part spec.** Stop after Phase 2. You get a part YAML; do station + tests by hand.
2. **Part + tests, mock instruments.** Before you start, copy the `generic_*` templates into `instruments/` so Phase 3 has definitions to wire into the station. Stop after Phase 4, then run `pytest --station=<station_id> --sequence=<part> --mock-instruments` (simulated readings, no hardware); if you did not ask for a sequence, drop `--sequence` and run the test file. Useful for test-code review before the bench is ready.
3. **Incremental update.** Re-invoke the workflow on a part that already has files. Claude reads the existing YAMLs and proposes diffs rather than from-scratch generation.

## See also

- [Concepts: why AI integration](../../concepts/overview/ai-integration.md) — motivation
- [Reference: skills](../../reference/overview/skills.md) — full inventory of workflows, agents, MCP tools
- [How-to: MCP integration](../overview/mcp-integration.md) — per-client setup detail
- [Reference: instrument definition schema](../../reference/instruments/schema.md) — the shape part spec and instrument definitions share
- [Tutorial step 3: pytest-native tests](../../tutorial/03-fixtures.md) — what the generated test code looks like in context
- [Concepts: capabilities](../../concepts/configuration/capabilities.md) — how Phase 2b matches instruments to the part
- [How-to: mock mode](../configuration/mock-mode.md) — running without hardware
- [How-to: sequences](../execution/sequences.md) and [limits](../execution/limits.md) — editing what Phase 4 generates
- [How-to: writing tests](../execution/writing-tests.md) — the `verify`/`observe`/`context` code Phase 4 generates
- [How-to: configuring stations](../configuration/configuring-stations.md) — the station YAML Phase 3 writes, including VISA addresses
- [Reference: pytest fixtures](../../reference/pytest/fixtures.md) and [CLI](../../reference/cli.md)
