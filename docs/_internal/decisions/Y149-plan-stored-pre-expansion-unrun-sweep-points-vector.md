---
id: Y149
date: 2026-11-30
title: "Plan stored pre-expansion; unrun sweep points are vector placeholders; narrowed-away steps decided at…"
---

**Plan stored pre-expansion; unrun sweep points are vector placeholders; narrowed-away steps decided at collection (extends Y138, Y137).** (6) A sweep point that never ran is a VECTOR placeholder under its step (no outcome, its sweep values as `inputs`, a not-started `step_message`), not a step placeholder that the `steps` view folds away; same derived path as other not-started records: from the plan event, no per-point events. (6b) Narrowed-away steps are decided at collection: the skip reason goes in the item's plan entry, the item is deselected (not run through pytest), and its SKIPPED row is derived from the plan like not-started rows (zero events per skipped item); unmet `requires:` (run-time) keeps the per-item path for now. (6c) The plan is stored pre-expansion: one plan entry per step carrying its vector definitions (effective `sweeps:` / `testerkit_sweeps` with `{param:}` resolved, `parametrize` argument lists; the in-body `vectors` matrix's sources) + `vector_count_planned`; unrun points (incl. in-body iterations never reached) are expanded into placeholder vectors at materialization with the same generators; plan event bounded by step count. Decisions 6, 6b, 6c.
