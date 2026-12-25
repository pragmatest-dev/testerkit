---
id: Y176
date: 2026-12-01
title: "A record keeps any explicitly stated reason on any outcome; the run row has a message column too (amends…"
---

**A record keeps any explicitly stated reason on any outcome; the run row has a message column too (amends Y147, Y175).** (1) A record keeps any explicitly stated reason on ANY outcome: `fail("…")` on a step or vector, an AssertionError's text, skip / termination / error text. Nothing is synthesized for a failure judged by limits (its measurements explain it); a PASSED or FAILED record with no stated reason has none. Error text = `ExcType: message`; a prompt cancel's text = its own text. (2) The run row gets a message column too (same parts at every level), filled only when the run ends abnormally (operator Stop, Ctrl-C, crash outside any step); `RunEnded` carries it. (3) Names follow the outcome columns: rows carry `step_message`, `vector_message`, `run_message` (like `step_outcome`, `vector_outcome`, `run_outcome`); the end events and in-memory step / vector models carry plain `message` (like `outcome`). Replaces Y147's "empty for PASSED/FAILED" and its single `step_message` column on step and vector rows. Setup-phase skips get their rows in L3c-3. Decision 31.
