---
id: Y16
date: 2026-11-15
title: "C1 settled: profiles stay separate files"
---

**C1 settled: profiles stay separate files** (`profiles/<name>.yaml`, scope via `sequences: [...]`, carries `phase`, fixture, station type, step overrides by id). Phase sections inside the sequence file rejected: no home for a change shared across a family, none for fixture selection. A resolved-config view (sequence + profile) is the mitigation for "two files to see a step's production limit" (not built).
