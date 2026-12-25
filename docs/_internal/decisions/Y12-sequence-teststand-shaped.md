---
id: Y12
date: 2026-11-15
title: "A sequence is TestStand-shaped"
---

A sequence is TestStand-shaped: a step has its own `id` (required, unique in the sequence, stable across code refactors) and names a code module via `test:` (pytest node id; `package.module::name` for installed libraries, unproven). Therefore **`sweeps:` applies at three levels with the same syntax and Y6 meaning**: sequence top level, sequence-call step, test step — parity with today's class-level `testerkit_sweeps` (outer loop over a group). Layers multiply outer→inner; loop values reach steps whose test takes that arg by name and are recorded as conditions on every measurement in the pass; retry per pass; `on_fail: stop` inside a loop ends the run unless the step says `continue`. Built with sub-sequences (B4), after the step-identity prototype.
