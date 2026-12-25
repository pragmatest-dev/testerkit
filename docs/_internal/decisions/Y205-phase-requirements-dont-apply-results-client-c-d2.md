---
id: Y205
date: 2026-12-03
title: "Phase requirements don't apply to the results client (C D2; clarifies Y124's scope)"
---

**Phase requirements don't apply to the results client (C D2; clarifies Y124's scope).** Runs recorded through the results client (`client.py`, the catch-all API for LabVIEW/TestStand/custom scripts) carry `test_phase` as a label only; nothing is enforced, because the steps already happened elsewhere and "before step 1" can't be checked. Documented on the client page. Demoting non-conforming client runs to development is a possible later refinement (ROADMAP Later). Owner ruled A (2026-12-03).
