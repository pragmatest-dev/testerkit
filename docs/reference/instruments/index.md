# Reference — Instrument definitions

The instrument definition schema. A definition describes what an instrument model can do, one file per model in the project's `instruments/` folder (file name = id). It gets its own reference, separate from the other project YAML schemas under [configuration](../configuration.md).

- [Schema](schema.md) — every field in an instrument definition, the rules, the `base:` merge rule, the templates and CLI, the "what goes WHERE" decision tree
- [Cookbook](cookbook.md) — worked recipes for the recurring datasheet shapes (accuracy bands, dual-unit values, shared controls, conditional attributes, etc.)

## See also

- [Concepts → Capabilities](../../concepts/configuration/capabilities.md) — how definition capabilities pair with part characteristics for matching
- [How-to → Datasheet → tests](../../how-to/instruments/datasheet-to-test.md) — AI-assisted workflow that produces a definition from a datasheet PDF
