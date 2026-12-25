---
id: Y138
date: 2026-11-23
title: "\"Not selected\" steps = SKIPPED rows with a reason (completes Y137)"
---

**"Not selected" steps = SKIPPED rows with a reason (completes Y137).** When `--sequence` is narrowed by paths/`-k`/`-m`, every sequence step still appears in the run; unselected steps are recorded with outcome `SKIPPED` and reason "not selected (narrowed by <what>)". No new outcome, no new column (same pattern as a profile's `skip: true`, Y18). Plan card L3a-3 must implement exactly this (not left to the builder).
