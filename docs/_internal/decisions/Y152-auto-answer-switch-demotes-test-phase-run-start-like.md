---
id: Y152
date: 2026-11-30
title: "The auto-answer switch demotes `test_phase` at run start, like mocks and dirty git (amends Y75, Y112, Y124)"
---

**The auto-answer switch demotes `test_phase` at run start, like mocks and dirty git (amends Y75, Y112, Y124).** The auto-answer switch demotes the run's `test_phase` to `development` the same way `--mock-instruments` and dirty git do (`resolve_test_phase`), decided at run start from the switch alone (switch on ⇒ development, whether or not a prompt is planned, reached or asked from code: no prediction, no hole). Explicit production phase + switch = demoted, not an error (same as mocks). Profile selection still uses the raw requested phase (existing rule). Replaces "any run with an automatic answer is stamped `development`" in Y75 (10) and Y112. Every automatic answer is marked `response_type: auto_answered` on its `DialogResponded` event (no new field). Decision 4.
