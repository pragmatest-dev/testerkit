---
id: Y215
date: 2026-12-04
title: "A broken `testerkit.yaml` stops `validate` there"
---

**A broken `testerkit.yaml` stops `validate` there.** When `testerkit.yaml` does not load, `validate` prints its FAIL and one line "fix testerkit.yaml first; other files were not checked", and no per-file lines (never an OK for a file nothing checked); exit code failure. Replaces B5's as-built "other files print OK" (reading (b)). Owner ruled C (2026-12-04).
