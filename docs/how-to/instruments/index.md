# How-To — Instrument definitions

Getting instrument definitions ([`instruments/*.yaml`](../../reference/instruments/schema.md) in your project) in place, and the AI-assisted workflow that turns a part datasheet PDF into part YAML, station config and tests, with your approval at every step. The walkthrough starts from a part datasheet and assumes you already have instrument definitions in `instruments/`; it covers writing one only as an optional side path.

- [Datasheet → tests with Claude Code](datasheet-to-test.md) — end-to-end walkthrough of the `datasheet-to-test` workflow: part datasheet PDF to part spec, instrument picks, station config and a runnable pytest suite. Needs Claude Code (or another [MCP client](../overview/mcp-integration.md)) and a part datasheet PDF.

## Getting an instrument definition

TesterKit looks for definitions only in the project's `instruments/` folder. The shipped `generic_*` files are templates to copy, not a lookup location. Three ways to get one, covered in [rung 4 of the walkthrough](datasheet-to-test.md#rung-4-optional-station-and-instrument-definitions):

- **Template, no AI client needed:** [`testerkit instrument new [NAME] --from generic_dmm`](../../reference/cli.md#testerkit-instrument-new) copies a shipped template (`generic_dmm`, `generic_psu`, `generic_oscilloscope`, `generic_eload`, `generic_fgen` or `generic_smu`) into `instruments/` of the directory you run it in. A wrong template name lists the valid ones; a `NAME` that already has a file stops with an error and leaves it alone. Approximate capabilities, fine for mocked development.
- **Quick entry:** ask Claude to write one from the model number alone. No `datasheet:` key, so it is not checked against a datasheet.
- **From the instrument's datasheet PDF:** ask Claude to run the `testerkit-datasheets` catalog pipeline on it, for the definition a production station relies on.

You can also write the file by hand against the [schema](../../reference/instruments/schema.md).

## See also

- [Concepts → AI integration](../../concepts/overview/ai-integration.md) — which TesterKit tools an AI client can call, and what it cannot do without you
- [Concepts → Capabilities](../../concepts/configuration/capabilities.md) — how instrument definitions are matched against a part's characteristics
- [How-to → MCP integration](../overview/mcp-integration.md) — per-client MCP setup
- [Reference → Instrument definition schema](../../reference/instruments/schema.md) and [cookbook](../../reference/instruments/cookbook.md) — the instrument definition shape the workflow matches against or writes
- [Reference → Skills](../../reference/overview/skills.md) — full inventory of the workflows, sub-agents and MCP tools the platform ships
