---
id: Y115
date: 2026-11-21
title: "Y42's declared → observed state = `connected: true \\| false` on the run `instruments[]` entry"
---

**Y42's declared → observed state = `connected: true \| false` on the run `instruments[]` entry.** Reuses the event word (`InstrumentConnected`). Independent of `identity_source` (Y108): an instrument that can't report identity can still be connected (`identity_source: config`, `connected: true`); a run that stops before connect keeps the declared entry with `connected: false`.
