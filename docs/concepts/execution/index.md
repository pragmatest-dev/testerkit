# Concepts — Execution

How a test run unfolds — the step model, what each step records, and how outcomes roll up from leaves to runs.

- [Phases](phases.md) — the stages of testing a product, and why each run has one
- [Policies](policies.md) — what must be true for a run to count, and the problem each one prevents
- [Profiles](profiles.md) — a named set of choices for running the same tests in different situations
- [Sequences](sequences.md) — what a step is, where its configuration comes from, and how classes and sequence files relate
- [Step hierarchy](step-hierarchy.md) — how test classes, methods, and parametrize vectors nest into a tree of step events
- [Step manifest](step-manifest.md) — what each step records (inputs, outputs, measurements, retries) and how the platform turns events into parquet rows
- [Outcomes](outcomes.md) — the severity ladder (`skipped` → `done` → `passed` → `failed` → `errored` → `terminated` → `aborted`) and how parent steps roll up child outcomes

## See also

- [How-to → Writing tests](../../how-to/execution/writing-tests.md) — task recipe for authoring test code that fits the step model
- [Reference → Pytest fixtures](../../reference/pytest/fixtures.md) — the fixtures the step model exposes (`context`, `verify`, `measure`)
- [Data](../data/index.md) — where step events and the materialized run go after execution
