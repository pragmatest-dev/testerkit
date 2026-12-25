---
id: Y192
date: 2026-12-03
title: "The same name in `params:` and `sweeps:` is legal at every level (amends Y13's \"same name in `params` and…"
---

**The same name in `params:` and `sweeps:` is legal at every level (amends Y13's "same name in `params` and `sweeps` at one level = error"; extends Y166 beyond the sequence level; ratifies plan card L3c-17 as built).** One rule: a sweep overrides a param of the same name, within one layer and across layers (Y79) — e.g. a step's `params: {vin: 5.0}` with its own `sweeps: {vin: […]}`, or with a profile's sweep over `vin` (owner: "I don't know why we have to make it illegal"). No code change. Owner ruled B (2026-12-03).
