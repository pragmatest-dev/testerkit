---
id: Y54
date: 2026-11-19
title: "Gate G-SWEEPKEY: a sequence's top-level `params:` is its interface"
---

**Gate G-SWEEPKEY: a sequence's top-level `params:` is its interface** (names + defaults, like a function signature; type inferred from the default). Its own top-level sweeps, its callers and profiles may use only declared names; undeclared = load error listing the declared names. A step's / call's `params:` assigns values. `testerkit sequences list` shows the interface (e.g. `buck(temp=25, vin=5.0)`). Steps still bind explicitly (`{param:}`, Y21).
