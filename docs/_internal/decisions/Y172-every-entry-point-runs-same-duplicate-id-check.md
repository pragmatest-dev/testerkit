---
id: Y172
date: 2026-11-30
title: "Every entry point runs the same duplicate-id check (extends Y64)"
---

**Every entry point runs the same duplicate-id check (extends Y64).** Every entry point that resolves a definition runs the same duplicate-id check with the same error (Y64): pytest at session start for the kinds it resolves (station, part, fixture, sequence, profile, instrument definitions), as `validate`, the list APIs and the strict loaders already do. Decision 24.
