---
id: Y156
date: 2026-11-30
title: "Roles bind automatically by name; the PROFILE is the adapter when names differ (amends Y46; rests on Y118,…"
---

**Roles bind automatically by name; the PROFILE is the adapter when names differ (amends Y46; rests on Y118, Y104).** Roles bind AUTOMATICALLY BY NAME by default (sequence role name = station role name, no mapping anywhere). When names differ, the profile is the adapter: it already ties one sequence (Y118) to a limited set of stations (Y104), so it is the one file that may know both: profile `roles: {<sequence role>: <station role>}`. A sequence names only its own roles (it may declare them, `roles: [meter_a, meter_b]`); a step's `roles: {dmm: meter_b}` only translates a reused library test's argument into the sequence's role vocabulary, never a station's role name. The station file only maps role names → hardware. Owner: profile is better than fixtures for this; start simple, adapter only if people need it. Unbound role at load = error naming sequence role and station. NOT adopted (proposed only): a `--role` command-line override; capability matching as a later default. Replaces Y46's step `roles:` target "station role" with "the sequence's own role name". Decision 8a (final form).
