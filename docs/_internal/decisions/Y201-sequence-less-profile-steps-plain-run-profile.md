---
id: Y201
date: 2026-12-03
title: "A sequence-less profile with `steps:` is a plain-run profile (settles Y119 vs Y120; amends Y119's order…"
---

**A sequence-less profile with `steps:` is a plain-run profile (settles Y119 vs Y120; amends Y119's order for this case).** No `sequence:`, no `steps:` (run settings only) → works with any sequence (Y118). No `sequence:` with `steps:` (plain-run step paths, Y120) + only `default_sequence` → the default gives way; the run is a plain pytest run (as `--no-sequence`). The same profile + an explicit `--sequence` → error naming both ("profile `bench_quick` sets steps for the plain pytest run; sequence `rail` was selected with `--sequence`. Drop one."), like Y118's bound-to-another-sequence error. `testerkit validate` agrees with the run. Owner ruled A (2026-12-03).
