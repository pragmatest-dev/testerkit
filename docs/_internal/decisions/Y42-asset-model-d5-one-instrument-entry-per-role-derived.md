---
id: Y42
date: 2026-11-17
title: "Asset model D5: one instrument entry per role, derived as a field-level cascade"
---

**Asset model D5: one instrument entry per role, derived as a field-level cascade.** Both events stay in the append-only event log (run start = declared from catalog → role → asset; connect = live `*IDN?` + asset looked up by live serial); the run row's `instruments[]` is a projection with one entry per role where each field takes its latest non-empty value ("last value wins per field", not whole-entry replace), so later partial sources (cloud enrichment, MES validation) don't wipe each other. Model/serial disagreement is not an override: it stops the run (Y41). Entry state `declared` → `observed`; a run that stops before connect keeps the declared entry. Fixes today's duplicate entries (seen in stored run `a5814fd3`: `[psu, dmm, psu, dmm]`). Edge: a mid-run swap can't silently misattribute because a reconnect with a different serial is a mismatch.
