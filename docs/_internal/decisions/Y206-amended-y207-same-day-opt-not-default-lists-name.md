---
id: Y206
date: 2026-12-03
title: "[AMENDED by Y207 the same day: opt-in, not in default lists; name mismatches warn]"
---

**[AMENDED by Y207 the same day: opt-in, not in default lists; name mismatches warn]** **Band coverage is a phase requirement (replaces coordinator ruling L5 1's hard-coded production error / other-phase warning; triage O4).** A new requirement name `bands_covered` (name as proposed): the run start checks the loaded part against the station for band gaps (a needed point where the instrument has bands but none covers it and no fallback spec, Y23/Y34) and stops listing each gap. In every built-in `require:` list except `development`'s (amends Y185/Y202's default: any other name = `[unit_serial_recorded, verify_limit_configured, required_inputs_recorded, bands_covered]`); a written list keeps it only if it names it; `development` may opt in (Y202). Like every requirement, when not required it is not checked at run start (gaps still show on the match page / `/api/match`). No hard-coded phase name. Owner ruled C (2026-12-03).
