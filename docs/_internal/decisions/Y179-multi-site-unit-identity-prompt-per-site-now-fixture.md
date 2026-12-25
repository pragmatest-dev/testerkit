---
id: Y179
date: 2026-12-03
title: "Multi-site unit identity: prompt per site now; fixture detection later (scopes Y177)"
---

**Multi-site unit identity: prompt per site now; fixture detection later (scopes Y177).** Today a multi-site run prompts one serial per site at launch (orchestrator); each site's worker connects its unit (Y177) and stops on a reported/typed mismatch — Y177's "no prompt" applies to single-unit runs. No extra per-unit connect/disconnect before the run (owner: wrong operator flow). The real fix is **fixture detection**: an active multi-site fixture reports which sites hold a unit and each serial before the run starts, so those sites get no prompt and empty sites don't run. It depends on "Active fixtures with sites" (ROADMAP Later row, L6-7 ruling) and MUST be followed up there (owner: "make sure we actually follow up on fixture detection").
