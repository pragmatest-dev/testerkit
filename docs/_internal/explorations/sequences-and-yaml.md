# Sequences + YAML hand-editing sweep — design diary

Branch: `design/sequences-and-yaml-sweep`. Tracks ROADMAP § "Sequences for
fine-grained execution control" and TASKS #1 (YAML config audit).

Research (claim-checked by separate reviewer agents; scratch, gitignored, in
the main checkout's `.tmp/yaml-sweep/`): `sequences.md` +
`sequences-review.md`, `inventory.md` + `inventory-review.md`,
`baseline-claims-review.md`.

> **Superseded as the statement of the design (2026-11-16):** read
> [`config-design.md`](config-design.md). This file is the history log; its
> "Working model" and "Open questions" sections are out of date, and some
> decision rows were later revised (see that page's retirement table).

## Owner decisions

Each decision is a file of its own now: [`decisions/`](../decisions/README.md).

## YAML sweep rules

1. Every key either works or is rejected.
2. Every mistake fails with file, field and the fix.
3. Nothing typed twice — derive from keys, filenames, other files.
4. One inheritance/override rule.
5. One vocabulary, matching the data model and UI.
6. Simple first (Y2): each concept has a one-line simplest form; complexity is
   additive and opt-in; docs, examples, templates and MCP show the simple form first.

## Working model (proposed — not yet settled)

- Test code = the reusable code module; inline markers are its developer defaults.
- Sequence = ordered step instances; each step carries the sidecar-shaped config
  (limits, sweeps, mocks, prompts, retry, connections, characteristic refs) plus
  plan fields (`requires`, `gate`, `on_fail`). A step may call another sequence.
- Part = product numbers, reached through `characteristic:` references.
- Profile = facet-selected overrides addressed to step instances; carries the
  environment (phase, fixture, station type). Sequences carry no environment —
  that coupling is what sank the deleted `TestSequenceConfig` (`bc50c3e9`).
- Cascade: inline < sequence step instance < profile.
- Run identity: Latest key `(uut_serial, test_phase, sequence)`; definition
  fingerprint stamped but kept out of the key.

## Sequence as a pytest module (owner idea 2026-10-13)

Owner: the alternative to a sequence YAML is a pytest module, so pytest
detects the steps in written order. Scratch runs (pytest, `-p no:testerkit`):

- A module's items are collected in namespace insertion order, imported
  names included — so the written order is the run order, no reorder hook.
- Every `test_*` / `Test*` name in the module namespace is collected,
  including ones brought in by `from lib import test_x` — imports must bring
  in modules, not tests, or the import itself becomes a step.
- `pytest.mark.x(imported_test)` mutates the shared function: the mark showed
  up in every other module importing it. A copy (new function object /
  subclass) isolates per-instance marks; fixtures still inject.
- The same test bound to two names gives two items with their own config —
  step instances. `step_path` reads `func.__name__` (`hooks.py:796-801`), so
  it must use the item name (or the copy must be renamed).

## Spec format comparison — owner's friend's schema (shared 2026-07-17)

Verbatim (from `~/.claude/history.jsonl`; origin of TASKS #1):

```yaml
amplitude_accuracy:
  unit: dB
  conditions:
    power_level: [-20, 10) dBm
    frequency: [1e6, 1e8] Hz
    options: {4, 5}&
    attenuator: None
  direction: 'output'
```

Same spec in today's `Capability` shape (validated in a scratch run; the
accuracy value 0.5 dB is a placeholder — the paste has no value):

```yaml
function: rf_cw
direction: output
signals:
  amplitude: {unit: dBm, range: {min: -130, max: 20, unit: dBm}}
controls:
  frequency: {unit: Hz, range: {min: 9e3, max: 6e9, unit: Hz}}
  attenuator: {options: [none, mech, elec]}
attributes:
  options: {options: [4, 5, 6]}
bands:
  - when:
      amplitude: {min: -20, max: 10, unit: dBm}
      frequency: {min: 1e6, max: 1e8, unit: Hz}
      options: [4, 5]
      attenuator: none
    accuracy: {absolute: 0.5, unit: dB}
```

What today's model can't say (`band_matches`, `models/capability.py:570-598`):
- Half-open intervals: `RangeSpec` checks `val < min` / `val > max`, so both
  ends are inclusive; adjacent bands share their boundary and order decides.
- All-of sets: a list `when` means "value is one of" (any-of) only.
- Absent: a missing param makes the band not match (`val is None → False`),
  so "when attenuator is absent" can't be written.
- A range `when` given a non-numeric param value is skipped (counts as a match).

## Open questions

1. Sidecar: retire (sequence step is the one home) or keep as library defaults?
   Owner idea (2026-10-12): baseline config lives in the test code (inline
   markers), sequences and profiles override it, no sidecar. Open sub-question:
   numbers in code, or only structure (measurement names, characteristic refs)?
   Prior art (`prior-art-authoring.md` + review): OpenTAP is exactly this
   layering — constructor default in the step class → per-instance value in
   the `.TapPlan` → external parameter at run time. Flojoy keeps numbers only
   in the `.tjoy`. OpenHTF and HardPy have no sequence file (OpenHTF's sequence
   is `htf.Test(...)` in Python; its YAML is station config only).
   Proposed: OpenTAP layering — inline default < sequence step < profile; retire
   the sidecar; numbers allowed in code; guidance prefers characteristic refs
   for library tests; a resolved-config view shows what's in effect.
2. Bare `pytest` / IDE single-test runs in a project with sequences — inline-only, or a `default_sequence`?
3. Step naming: each step instance needs a name unique within its sequence;
   today `step_path` is `Class/function` (`pytest_plugin/hooks.py:796-801`),
   so two instances of one test collide in the data.
4. Pytest mapping for a test that appears twice in one sequence (one item per
   instance — the unmerged `feat/sequence-hierarchy` used a synthetic callsite
   parametrize).
5. How a step references a test that lives in an installed library package.
6. How a profile addresses a step instance (sequence-scoped vs all sequences).
7. `requires` native vs pytest-dependency; gate decline = SKIPPED vs TERMINATED;
   profile `markexpr`/`keyword` keep or deprecate.

## Act-now findings (independent of the sequence design)

- Run metadata records the raw `--test-profile` flag; facet/`default_profile`
  selections record None.
- Profile name is never persisted (not on `RunStarted` nor run rows);
  `profiles.md` claims it is.
- A `part` facet crashes pytest (`--part` already registered).
- Profile `addopts` doesn't affect the in-process session (`PYTEST_ADDOPTS`
  is read before the plugin sets it).

## Progress log

- 2026-10-12 — research + verification done for both threads; S1–S3 recorded.
- 2026-10-14 — adversarial round: human persona, AI persona, structural red-team
  (all three claim-checked), mutation sweep (running). Overnight: spec-system
  audit + corpus analysis, spec prior art, then schema proposals with a
  scratch prototype, then fact-check + adversarial critique, then write-up.
- 2026-11-08 — overnight run resumed after a session stop. Mutation sweep
  (2,785 mutations) + review done; spec audit, spec prior art, schema
  proposal v1 → fact-check + critique → v2 → final check all done. Design doc:
  `yaml-schema-proposals.md` (this folder). Readable write-up published as a
  private artifact. Awaiting owner decisions D1–D14.
- 2026-11-13 — owner leans D3 = mapping-only (strings can't be schema-validated);
  shared dimension vocabulary proposed. Band re-review under mapping-only
  (`.tmp/yaml-sweep/band-review.md`, Fable) + Opus check
  (`band-review-check.md`: 7 V / 7 P / 3 R, corrections carried to the owner).
  Recommends D2(b) explicit nesting over D2(a); fix list in band-review §D.4.
- 2026-11-14 — independent Fable pass on the whole config ecosystem
  (`.tmp/yaml-sweep/fable-config-ecosystem.md`; 15 ranked decisions in §3.2)
  + Opus check (`fable-config-ecosystem-check.md`: 36 V / 26 P / 6 R). Key
  correction: sequence step instances need plugin step-identity changes
  (shared `step_index`/`step_path` today); cloud `include:` and the six-level
  validator are proposals, not current server behaviour.
- 2026-11-14 — Fable justified every decision (`fable-config-ecosystem-justification.md`;
  8 recommendations revised after the check) + Opus check
  (`…-justification-check.md`: 71 V / 20 P / 1 R — `--guardband` precedence
  contradicts its own prior art).
- 2026-11-14 — Fable vs OpenHTF config from source (`fable-vs-openhtf.md`, OpenHTF
  1.6.3 @ 2ea7793) + Opus check (`fable-vs-openhtf-check.md`: 61 V / 12 P / 1 R).
  No OpenHTF adapter code exists; user docs still mention an "OpenHTF bridge".
  Profile `extends`: recommendation = remove (family base → sequence; per-variant
  numbers → part characteristics); awaiting owner.
- 2026-11-14 — clean-room Fable design (`.tmp/config-clean-room/design.md`; saw
  needs + code only; memory index leaked in) → Fable three-way comparison
  (`comparison.md`) → Opus check (`comparison-check.md`: 13 V / 16 P / 4 R).
  Robust (reached independently): flow file with step ids, sidecars retire,
  patches must hit, one validator/diagnostic, one spec for limits+matching,
  TUR, mapping-only, machine-local file, expected-vs-found. Open: phase patches
  in the flow vs profile files (S3), signature-as-parameter-schema (pytest
  refuses to parametrize defaulted args), keyed bands vs positional tables.
