---
id: Y108
date: 2026-11-21
title: "`uut_identity_source` marks where the unit's identity came from (open item 8; completes Y66's \"marked as…"
---

**`uut_identity_source` marks where the unit's identity came from (open item 8; completes Y66's "marked as copied").** New run column `uut_identity_source: reported \| entered \| config` — `reported` = the unit's driver said it; `entered` = scanned, typed, or flag; `config` = copied from the part file because the unit said nothing (copy still needed: Y83's key groups by `uut_part_number`). Same pattern as the instrument entry's `identity_source` (Y43), whose value `instrument` becomes `reported` so both read `reported \| config \| none` (amends Y43); the unit adds `entered` (only units are scanned/typed).
