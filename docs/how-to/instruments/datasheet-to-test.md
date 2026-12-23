# Datasheet → tests with Claude Code

Walks through the `datasheet-to-test` workflow end-to-end: from a part datasheet PDF to a runnable pytest suite. The flow starts with one runnable test and climbs a ladder (sequence, part spec, station and instrument definitions, profiles), stopping where you need, with your approval at each step.

For motivation see [why AI integration](../../concepts/overview/ai-integration.md). For the full inventory of what ships, see the [skills reference](../../reference/overview/skills.md).

## Prerequisites

- TesterKit installed (`pip install testerkit`)
- A part datasheet PDF on disk
- Claude Code installed and authenticated, with access to a high-capability model on your plan (the workflow does heavy PDF extraction)
- A project directory to work in. This is the directory you run `testerkit setup claude-code` from and open Claude Code in, and the one you give the workflow when it asks where to create the project (see [Invoke the workflow](#invoke-the-workflow)). Put the instrument definitions you already have in its `instruments/` folder. To start from a template, ask Claude to copy one (it calls `testerkit_project(action="new", type="instrument", template="generic_dmm")`), or run [`testerkit instrument new --from generic_dmm`](../../reference/cli.md#testerkit-instrument-new) from that directory: either writes `instruments/<name>.yaml` under the project (the shipped templates are `generic_dmm`, `generic_psu`, `generic_oscilloscope`, `generic_eload`, `generic_fgen`, `generic_smu`)

If you don't have Claude Code, use any other MCP client: the steps are the same, only the invocation differs. See the [skills reference](../../reference/overview/skills.md#install--cross-tool) for the matrix.

## One-time setup

Register TesterKit's [MCP server](../overview/mcp-integration.md) with Claude Code (`testerkit` must be on the `PATH` Claude Code sees):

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

Claude loads the `datasheet-to-test` workflow from TesterKit. The workflow uses a project that is already there: if the current folder, or one above it, has a `testerkit.yaml`, it uses that project and says so. Otherwise it asks where to create one, suggesting `~/testerkit-<part_number>`, and runs `testerkit_project(action="init", ...)` at the path you choose, which writes `testerkit.yaml`. A client with no current folder (Claude Desktop, for example) always asks. Every later call passes that project root.

If it asks, answer with the directory you prepared, the one holding `.claude/skills/` and `instruments/`, not the suggested default. If you accept the default, the project is a new directory with none of your instrument definitions, and the skills and `CLAUDE.md` stay behind in the other one. An existing project is not required first. Init skips files that already exist rather than overwriting them, and it also adds `pyproject.toml`, `fixtures/`, `reports/` and a git repository where they are missing; run `uv sync` in the project before you run pytest by hand.

The workflow is one text, the `testerkit-datasheets` skill's test pipeline. The MCP prompt `datasheet-to-test` returns that same file, so a client without skills follows the same steps. Every step is an MCP tool call.

## The ladder

The workflow climbs the same ladder as the `examples/` chapters. Rung 1 always runs; after it, Claude offers each later rung in order and you stop where you have what you need. It STOPS at every gate: you approve, edit, or reject before it moves on.

### Phase 1: parse the datasheet

Claude picks the project (see above), reads the PDF and extracts the pin definitions (designator, net, type), the electrical characteristics (voltage ranges, current draws, accuracy specs) and the test conditions (temperature, supply voltage points). It resolves datasheet abbreviations to measurement functions with `testerkit_project(action="lookup_enum")`. You see a structured summary and approve it, rename pins to your team's convention, add characteristics the datasheet implies but does not tabulate, or drop ones you will not test.

### Rung 1: one test with inline limits

Claude writes `tests/conftest.py` with mock instrument fixtures (`psu`, `dmm`, ...) and `tests/test_<part>.py`, a pytest-native test using the TesterKit fixtures [`context`, `verify`, `observe`](../../reference/pytest/fixtures.md) with its limits in `testerkit_limits` markers. After you approve the files it runs the test on the mock instruments with [`testerkit_run`](../overview/mcp-integration.md#testerkit_run)`(test_path=..., no_sequence=true, uut_serial_number=..., project=<root>)`, which starts the run in the background; [`testerkit_run_status`](../overview/mcp-integration.md#testerkit_run_status) reports its progress. It shows the results, then asks whether to stop or continue. Those fixtures are mocks, so this run is mocked whatever the project's `mock_instruments:` says; a passing run lists each `verify` as passed, and `pytest tests/test_<part>.py --no-sequence` in the project folder gives the same result with no Claude involved.

The generated tests use:
- `verify(name, value)` for measurements checked against a limit (pass/fail); it raises when the value is out of band
- `observe(name, value)` for record-only readouts such as setup readings and characterization
- [`context.changed("vin")`](../execution/test-context.md) in parametrized sweeps to skip expensive reconfig
- Native `@pytest.mark.parametrize` for code-owned sweeps

### Rung 2 (optional): limits in a sequence

Claude moves the limits and sweeps into `sequences/<part>.yaml`, a [sequence](../execution/sequences.md) with `sweeps:`, `limits:` and `mocks:` per step, so operators can edit them without touching code. It checks the file with `testerkit_project(action="validate", ...)` and runs it with `testerkit_run(sequence="<part>", ...)`. When `testerkit.yaml` sets `default_sequence`, a run that names no `sequence` applies that one, also when it names a `test_path`; `no_sequence=true` (`--no-sequence`) runs the tests without it (see [selecting a sequence](../../reference/configuration.md#selecting-a-sequence)). Without a sequence, limits come from markers or the part spec.

### Rung 3 (optional): part spec

Claude saves the [part spec](../../concepts/configuration/parts.md) to `parts/<id>.yaml`; `<id>` is the part id Claude proposes, the part number, and you can rename it at the gate. The spec uses the same [Capability schema](../../reference/instruments/schema.md) as instrument definitions. TesterKit validates the YAML as it saves; if Claude tries to save something invalid, you will see it fix the rejected fields and save again. With a part spec, a sequence's limits can reference a characteristic (`{characteristic: <id>, tolerance_pct: <n>}`).

### Rung 4 (optional): station and instrument definitions

For real hardware. Instrument matching and a quick entry for a missing instrument happen here, once definitions exist.

Claude lists the project's `instruments/` and `stations/` and runs `testerkit_discover` for connected instruments. For each instrument the part needs:

1. **Quick entry (fast, approximate):** Claude writes an instrument definition from the model number using its prior knowledge and saves it as `instruments/{manufacturer}_{model}.yaml`. The file carries no `datasheet:` key, because Claude did not check it against one. Good for a quick start, not production-accurate.
2. **Template:** Claude copies a shipped generic definition with `testerkit_project(action="new", type="instrument", template="generic_dmm")`, which writes `instruments/<name>.yaml`. Approximate capabilities, fine for mocked development.
3. **Accurate, for production:** Claude runs the `testerkit-datasheets` catalog pipeline on the instrument's datasheet PDF. That pipeline works from the datasheet itself instead of Claude's memory.

Every definition is one flat file, `instruments/<id>.yaml`, the same rule as every definition folder; you can regroup them into subfolders later.

Then Claude calls [`testerkit_match`](../overview/mcp-integration.md#the-mcp-tools)`(part_definition="<id>", project=<root>)`. TesterKit derives the requirements from the part's saved characteristics, so Claude does not build them by hand (see [how capability matching works](../../concepts/configuration/capabilities.md)). It scores the project's stations, not the loose files in `instruments/`: an instrument definition counts only when a station's role points at it. The result lists those stations as compatible, partial or incompatible, each with its coverage and what is missing. A project with no stations yet reports none, and Claude asks what equipment you have.

Claude then generates [`stations/<id>.yaml`](../../concepts/configuration/stations.md) wiring the instruments to roles (`psu`, `dmm`, `uut_load`, etc.). A role is the station's name for an instrument, and each role becomes a pytest fixture in your tests. If discovery finds nothing, the station uses `mock: true` with simulated readings instead of real addresses; Claude cannot know your bench's `TCPIP::*::INSTR` VISA resource strings unless discovery finds them or you have already populated them. Before a real-hardware run, replace the placeholder addresses and mock settings in `stations/<id>.yaml` with the real ones; a real run against placeholder addresses fails to connect. After the station exists you can ask Claude to run the match again to see its coverage.

Claude confirms the run parameters with you, then calls `testerkit_run(..., station_definition="<station_id>", ...)`. Which instruments are mocked follows `mock_instruments:` in `testerkit.yaml` (false when unset) unless you ask Claude to pass `mock_instruments=True` (mock mode) or `False` (real hardware). The run's [test phase](../../reference/configuration.md#phase-requirements) comes from the active profile's `test_phase:`, else the `--test-phase` flag or `TESTERKIT_TEST_PHASE`, else `development`; ask Claude to pass `test_phase=` to name another. TesterKit records the run as `development` whatever you request when instruments are mocked, auto-confirm is on, or the project has uncommitted changes; a project the workflow just created has uncommitted files, so commit it first if the phase matters. If the run stops for a question to the operator or a required input, the question shows up in `testerkit_dialogs`; ask Claude to answer it, or pass `inputs=` or `auto_confirm=True` when it starts the run.

Claude shows you the results, with measurements as rows and a pass or fail per judged measurement. From here you can ask follow-ups:

- "Why did the load=0.8 row fail at vin=4.5?" → Claude finds the failing run and step via `testerkit_runs` + `testerkit_steps`, which give the failing vector's inputs and outcome; ask for the run's measurements to see the value and limit
- "Open this run in the browser" → `testerkit_open(type="run", id=<run-id>)` returns a [`testerkit serve`](../../reference/cli.md#testerkit-serve) URL
- "Tighten the output_voltage tolerance to ±1%" → Claude edits the sequence's limit and re-runs

### Rung 5 (optional): profiles

Claude shows the [profile](../execution/profiles.md) shape from the shipped docs (`testerkit_project(action="read", path="docs:how-to/execution/profiles")`). On your approval it saves the profile with `testerkit_project(action="save", type="profile", ...)`, then validates it with `testerkit_project(action="validate", path="profiles/<name>.yaml")`.

## What's saved to your project

After the workflow completes, your project tree has:

```text
my_project/
├── testerkit.yaml                       # written by the project init at the start
├── instruments/                         # your definitions, plus any rung 4 added (flat)
│   └── <instrument>.yaml
├── parts/
│   └── <id>.yaml                        # rung 3
├── stations/
│   └── <station_id>.yaml                # rung 4
├── sequences/
│   └── <part>.yaml                      # rung 2
└── tests/
    └── test_<part>.py                   # rung 1
```

Every file is plain YAML or Python. Git diffs work. Code review works. To drop the AI from the loop, run pytest yourself with the station and sequence Claude used, for example `pytest --station=<station_id> --sequence=<part> --uut-serial=<UUT-SERIAL>` (add `--mock-instruments` with no hardware; the flags are listed in the [pytest-native reference](../../reference/overview/pytest-native.md#command-line-flags)). Check the result with `testerkit runs` or `testerkit show <run_id>`.

## When things go wrong

| Symptom | Cause | Fix |
|---|---|---|
| Claude can't find the workflow | MCP server not registered or Claude not restarted after `testerkit setup` | `claude mcp list` to verify; restart Claude Code |
| Claude loops trying to save an invalid YAML | TesterKit rejected the save because the YAML didn't match the schema | Let it iterate — validation is the feedback signal; or stop it and edit the YAML by hand |
| Steps end `ERRORED` with "`verify('<name>', ...)` has no limit" | The test has `verify()` calls without limits, and no sequence / part spec covers them, in a test phase that requires `verify_limit_configured` (the check that every `verify()` has a limit). A run of `tests/test_<part>.py` loads the sequence's limits only with `sequence=`, or when that sequence is the project's `default_sequence` | Run with the sequence (`testerkit_run(sequence="<part>", ...)`), add limits to the sequence's `limits:` block (or a part characteristic), write `<name>: null` under `limits:` to record the value without judging it, or switch the calls to [`measure()`](../../reference/pytest/fixtures.md#measure--function) (it records a value without a pass/fail judgement, for characterization-only). Every built-in phase list requires this (`development` requires only this); see [`verify` with no limit](../execution/limits.md#verify-with-no-limit--the-phase-decides) |
| Instrument match returns nothing | The project has no stations (always true on a fresh project), or none cover the part's characteristics | Continue to rung 4's station step so Claude builds a station from your instrument definitions, then ask it to run the match again. If the instruments are missing, ask Claude to copy a template (`testerkit_project(action="new", ...)`, or `testerkit instrument new --from generic_dmm` in a shell) or run the `testerkit-datasheets` catalog pipeline on their datasheets first. Adding definitions alone does not change the match until a station uses them |
| Claude picks the wrong instrument | The capability match is correct but Claude's preference doesn't match yours | Tell it directly: "I want the Keithley 2400 for the load instead of the eload" — it'll update the station and re-validate |

## Variations

Three ways to use this flow short of the full ladder:

1. **Just one test.** Stop after rung 1. You get a runnable test with inline limits; add sequences, a part spec and a station by hand later.
2. **Part spec.** Stop after rung 3. You get a part YAML; do station and tests by hand.
3. **Incremental update.** Re-invoke the workflow on a part that already has files. Claude reads the existing YAMLs and proposes diffs rather than from-scratch generation.

## See also

- [Concepts: why AI integration](../../concepts/overview/ai-integration.md) — motivation
- [Reference: skills](../../reference/overview/skills.md) — full inventory of workflows, agents, MCP tools
- [How-to: MCP integration](../overview/mcp-integration.md) — per-client setup detail
- [Reference: instrument definition schema](../../reference/instruments/schema.md) — the shape part spec and instrument definitions share
- [Tutorial step 3: pytest-native tests](../../tutorial/03-fixtures.md) — what the generated test code looks like in context
- [Concepts: capabilities](../../concepts/configuration/capabilities.md) — how rung 4 matches instruments to the part
- [How-to: mock mode](../configuration/mock-mode.md) — running without hardware
- [How-to: sequences](../execution/sequences.md) and [limits](../execution/limits.md) — editing what rungs 1 and 2 generate
- [How-to: writing tests](../execution/writing-tests.md) — the `verify`/`observe`/`context` code rung 1 generates
- [How-to: configuring stations](../configuration/configuring-stations.md) — the station YAML rung 4 writes, including VISA addresses
- [Reference: pytest fixtures](../../reference/pytest/fixtures.md) and [CLI](../../reference/cli.md)
