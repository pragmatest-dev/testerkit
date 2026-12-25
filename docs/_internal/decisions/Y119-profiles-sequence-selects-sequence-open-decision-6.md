---
id: Y119
date: 2026-11-22
title: "A profile's `sequence:` selects that sequence (open decision 6; amends Y96's sequence row)"
---

**A profile's `sequence:` selects that sequence (open decision 6; amends Y96's sequence row).** Sequence selection order: `--sequence` → the profile's `sequence:` → `default_sequence` → no sequence (plain pytest run). `pytest --test-profile buck_characterization` runs buck; `--sequence X` with a profile bound to a different sequence = error naming both (Y118). A profile without `sequence:` selects nothing. Session line names the source (`sequence buck (from profile buck_characterization)`). Same pattern as a profile's `fixture:` (Y67/Y96).
