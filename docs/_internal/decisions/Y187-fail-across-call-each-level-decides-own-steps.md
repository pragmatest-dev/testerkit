---
id: Y187
date: 2026-12-03
title: "`on_fail` across a call: each level decides from its own steps' results (replaces Y158 (1) and the…"
---

**`on_fail` across a call: each level decides from its own steps' results (replaces Y158 (1) and the call-step part of Y111; supersedes coordinator rulings L3b-6 ruling 1 / L3b-8 D2 as built).** Inside a callee only its own steps' `on_fail` (or the callee sequence's default) decides; a `stop` ends the callee, which returns failed. A call step is just a step whose result is the callee's result; its own `on_fail` decides what the caller does with a failed call (`stop` ends the caller, which returns failed to its caller, and so on up; `continue` carries on). The caller's sequence-level defaults never reach into the callee, and a call step never changes the callee's internal flow. No `propagate` value: a call step takes `continue` or `stop` like every step. Propagation emerges level by level, as in TestStand when every level is set to stop (owner: "The callee stop then fails the caller which stops then it's caller etc"). Y158 (2) (a stop ends the whole call incl. remaining sweep passes, recorded not-started) unchanged. Whether the step default (Y75 `continue`) should be `stop`: separate question. Owner ruled (2026-12-03).
