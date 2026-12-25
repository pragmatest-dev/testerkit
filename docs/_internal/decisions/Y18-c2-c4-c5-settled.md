---
id: Y18
date: 2026-11-15
title: "C2, C4, C5 settled"
---

**C2, C4, C5 settled.** C2: profile names its sequences in-file (`sequences: [...]`); with `steps:` it must list them and every step id must exist in each; without `sequences:` only non-step fields (`phase`, `fixture`, default `on_fail`). C4: a profile may change any step field, `skip: true` (SKIPPED with reason), override `on_fail`, set phase/fixture/station type; may not add or reorder steps, skip a required step (error), or use `markexpr`/`keyword`; values replace (no append), every target must exist. C5: `testerkit sequences list [--phase]`, `testerkit profiles list [--phase] [--sequence]`, `testerkit profiles show <name> --sequence <id>` (resolved config with per-value origin), with matching MCP tools and HTTP routes. C6 (settled same day): run phase = selected profile's `phase:` → else `--test-phase`/`TESTERKIT_TEST_PHASE` → else `development`; profile + differing flag = error; existing demotion to `development` (dirty git, mocks) stays and the run records the demotion reason. Sequences carry no phase.
