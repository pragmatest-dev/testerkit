# Reference — Instrument definitions

An instrument definition (`InstrumentDefinition`) describes what one instrument model can do: the measurements and sources it offers and their datasheet accuracy. It lives in one file per model in the project's `instruments/` folder. Formerly called the instrument catalog.

The file name, without `.yaml`, is the name that station roles and `base:` refer to the definition by. Subfolders such as `instruments/keysight/n5183b.yaml` are allowed and are not part of that name. Two files with the same name in different subfolders are a load error.

A station role points at a definition with `definition: <name>`. A role that names one takes its `type` from the definition when it sets none, and its driver when it sets no `driver:`. The field is optional when the role sets `type:` itself; a role with neither fails to load. Without a definition, a role has nothing for capability matching against part characteristics, the model check in the identity check, or the calibration-record lookup. See [configuration](../configuration.md) for how stations use it.

To get a first definition, copy a shipped `generic_*` template into the project with `testerkit instrument new [NAME] --from generic_dmm`. `testerkit init` already copies `generic_psu` and `generic_dmm`. The templates are never looked up at run time.

This schema has its own reference, separate from the other project YAML schemas under [configuration](../configuration.md), which summarizes it and links here.

- [Schema](schema.md) — the "what goes WHERE" decision tree, every field in an instrument definition, option-code variants (`base:` builds on a parent model's file), starting from a `generic_*` template with `testerkit instrument new`, and inspecting and validating definitions
- [Cookbook](cookbook.md) — worked recipes for the recurring datasheet shapes (accuracy bands, dual-unit values, shared controls, conditional attributes, etc.)

To check your work, `testerkit instrument list` lists every definition and names the load problem of any file that fails. `testerkit instrument show NAME` prints a definition with its `base:` files merged in. See [`testerkit instrument`](../cli.md#testerkit-instrument-group).

Renamed in 0.7.0: the catalog reference is now this section, the MCP `discover` key `catalog_ref` is now `definition`, and definitions are looked up only in the project's `instruments/` folder. See the [CHANGELOG](../../../CHANGELOG.md).

## See also

- [Tutorial → Step 8: Capability matching](../../tutorial/08-capabilities.md) — introduces definitions and copying a template
- [Concepts → Capabilities](../../concepts/configuration/capabilities.md) — how a definition's capabilities (what the instrument can measure) are checked against a part's characteristics (what its spec requires)
- [How-to → Configuring stations](../../how-to/configuration/configuring-stations.md) — how a station role uses a definition
- [How-to → Instruments](../../how-to/instruments/index.md) and [Datasheet → tests](../../how-to/instruments/datasheet-to-test.md) — AI-assisted workflow from a part datasheet PDF to a runnable test suite, including how to add the instrument definitions it needs
- [Instrument drivers](../../integration/runtime/instruments.md) — a definition is not a driver; bring your own driver
- [`InstrumentDefinition` model](../data/models.md#instrumentdefinition)
