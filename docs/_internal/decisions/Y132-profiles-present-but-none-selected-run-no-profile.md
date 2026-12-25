---
id: Y132
date: 2026-11-23
title: "Profiles present but none selected → run with no profile, plus a tip"
---

**Profiles present but none selected → run with no profile, plus a tip.** Replaces today's error (`execution/profiles.py:572-582`, "Profiles are declared … but no profile was selected"). No `--test-profile` and no `default_profile` → the run uses flags and `testerkit.yaml` defaults only, with one session line: `testerkit: no profile (available: production, characterization — use --test-profile <name>)` (same pattern as the no-sequence tip, §3.8); no profile files → no tip. `default_profile` still applies; `--no-test-profile` skips it (Y97). Facet flags that selected a profile by facets are retired with facets (Y17); profiles are picked only by `--test-profile` or `default_profile`. A profile is never required; an instruction is never auto-picked (Y96).
