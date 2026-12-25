---
id: Y203
date: 2026-12-03
title: "The launch page's mock box shows what will run (applies Y73 to the form; C S4)"
---

**The launch page's mock box shows what will run (applies Y73 to the form; C S4).** The box starts at the value the run would use, computed from Y73's order as the server sees it: env `TESTERKIT_MOCK_INSTRUMENTS` (inherited by the run) → the selected profile's `mock_instruments` (or `default_profile`'s when none is selected) → `testerkit.yaml` → off; it re-computes when the operator changes the profile. Submitting always sends an explicit `--mock-instruments` or `--no-mock-instruments`. Per-step `mocks:` (Y111) is not shown by this box. Owner ruled A (2026-12-03).
