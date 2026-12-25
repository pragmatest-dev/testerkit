---
id: Y214
date: 2026-12-04
title: "`on_fail: stop` on a step with its own sweep stops at the first failing vector"
---

**`on_fail: stop` on a step with its own sweep stops at the first failing vector.** A step's own `sweeps:` (a test step or a call step): when a vector fails and the step's `on_fail` is `stop`, the step's remaining vectors do not run (recorded not started), the step returns failed, and the run stops as for any stopping step (later steps not started). Replaces the as-built "the stopping step finishes all its vectors first" (`hooks.py` ~4427, B2's swept call). Unchanged: a sequence-level `sweeps:` loop already stops right after the failing step (like a TestStand For loop with Terminate); a loop in test code (`vectors` fixture) is the code's own. Owner ruled B (2026-12-04).
