---
id: Y95
date: 2026-11-21
title: "Y89 amendment 3 adopted: the path string is the only spelling for depth in profiles"
---

**Y89 amendment 3 adopted: the path string is the only spelling for depth in profiles** (amends Y88's nested `steps:` for future inline groups). Profile `steps:` keys are a step name (no `/`) or a step path (`group/child`, `call/child`) — for called sequences and future inline groups alike; no nested `steps:` inside a profile entry; no mixing. Why (owner asked for consistency + approachability): profiles are sparse (the common case — params/sweeps — mostly uses profile `params:` on the sequence interface, Y74/Y94, with no step keys), and sparse scattered overrides read best flat; with nesting a misindent silently retargets (group child → step-wherever-it-runs), a path can't; the key equals data `step_path` (copy from results, grep-able); one spelling for readers to learn; no cross-form duplicate targeting. A group's own overrides (`cold_loop:`) and its child's (`cold_loop/rail:`) are separate entries.
