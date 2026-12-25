---
id: Y111
date: 2026-11-21
title: "Sequence-wide defaults (open item 3; completes Y13 parity)"
---

**Sequence-wide defaults (open item 3; completes Y13 parity).** A sequence's top level accepts the same marker fields a step does — `limits`, `retry`, `prompts`, `mocks`, `runner` (plus `params`, `sweeps`, settled) — as defaults for its test steps; mirrors class-level markers applying to every method (Y13). Merge by key (Y78/Y79): a step's `v_rail` replaces the sequence's `v_rail` whole; other names inherited. Prompt steps keep their own singular `limit:`. A call step is a step, so it carries the same fields (owner: "calling a sequence as a step allows the same"): they apply to the callee's test steps at the "calling step" tier (sequence default < calling step < step < profile < command line, Y79). The caller's own sequence-level defaults do not flow into the callee (sequences are units).
