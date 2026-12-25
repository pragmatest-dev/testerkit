---
id: Y200
date: 2026-12-03
title: "One stream per wiring (extends Y169; triage O3)"
---

**One stream per wiring (extends Y169; triage O3).** A stream observed through a wired connection is one signal path: when the same test-named stream is read under a different connection (e.g. a mux routes the DMM to TP1, then TP2), it becomes a separate stream with its own descriptor (`instrument_role`, `instrument_channel`, `uut_pin`), so labels are right by construction; no per-sample pin field. Matches how a re-routed measurement gets its own pin. How the second stream is named/identified: designed detail to come back to the owner. Owner ruled B (2026-12-03).
