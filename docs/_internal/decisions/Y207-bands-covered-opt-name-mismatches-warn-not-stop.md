---
id: Y207
date: 2026-12-03
title: "`bands_covered` is opt-in; name mismatches warn, not stop (amends Y206)"
---

**`bands_covered` is opt-in; name mismatches warn, not stop (amends Y206).** Condition names are free and matched exactly (Y168; a band lookup treats a missing name as "no band holds"), so a naming difference looks like a coverage hole (owner: "we will be preventing runs constantly since conditions don't have to even be the same names"). `bands_covered` stays a requirement name but is in NO built-in `require:` list (default lists stay per Y185/Y202). When a phase writes it: a gap counts only when the part's operating point names every condition the instrument's bands use → run stops listing each gap; a point missing a band condition name → warning "can't check: the instrument's bands use `frequency`; the part gives `freq`", run continues. Gaps always show on the match page / `/api/match`. Owner ruled C (2026-12-03).
