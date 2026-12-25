---
id: Y151
date: 2026-11-30
title: "Parameters are recorded at every level, in place (not a new decision; owner: the data model is one nested…"
---

**Parameters are recorded at every level, in place (not a new decision; owner: the data model is one nested shape, layered in place, with parameters at every level).** A call's `params:` are recorded as `inputs` on the call's group row, the level they are declared at, like every other level (the L3b-8 D12 gap is a build bug, not a design gap). The run row is the top sequence's level: its params (final values after defaults/profile/command line) go in the run row's `inputs`, which `build_run_row` hard-codes to `{}` today. Relates to Y53 (`inputs`), Y21 (a call's params as conditions), Y76 (group rows). Decision 3.
