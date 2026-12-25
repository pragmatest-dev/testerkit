---
id: Y159
date: 2026-11-30
title: "No default prompt timeout (amends Y75)"
---

**No default prompt timeout (amends Y75).** The operator UI / HTTP path waits like the terminal; a timeout applies only when the prompt sets `timeout_seconds` (then a timeout terminates the run per Y75). Remove the `or 300` default in the dialog manager. Decision 11.
