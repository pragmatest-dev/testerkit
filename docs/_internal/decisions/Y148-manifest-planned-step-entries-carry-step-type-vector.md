---
id: Y148
date: 2026-11-30
title: "Manifest (planned-step) entries carry `step_type` and `vector_outer_index`; not-started rows say why"
---

**Manifest (planned-step) entries carry `step_type` and `vector_outer_index`; not-started rows say why.** Each manifest entry carries `step_type` and `vector_outer_index`, so not-started rows after a stop/cancel have the right type and one row per planned pass. Owner addition: not-started rows also carry `step_message` (Y147) saying why they didn't run, e.g. "not started: run stopped after `wiring` failed (on_fail: stop)", "not started: operator pressed Stop at `confirm_load`". Decision 2.
