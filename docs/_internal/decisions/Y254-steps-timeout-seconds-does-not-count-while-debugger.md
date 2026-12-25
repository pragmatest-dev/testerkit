---
id: Y254
date: 2026-12-24
title: "A step's `timeout_seconds` does not count while a debugger is attached"
---

**A step's `timeout_seconds` does not count while a debugger is attached** (amends Y218 (192) and (197)). Reproduced on 0b5a0218: with a 5 s limit, a 12 s pause at a breakpoint in VS Code and then Continue hung the run, and its cleanup never ran. pytest-timeout does the same. Checked as the time runs out, so a debugger attached during the step counts; after a `breakpoint()` the value being run has no limit. Cost, accepted: a step that really hangs under a debugger needs a Stop. Not chosen: keep the limit and only fix the hang, which would end the step after any long pause. Owner: "Yes" (2026-12-24).
