---
id: Y163
date: 2026-11-30
title: "A step's `roles:` re-point applies to every request for the role within that step (amends Y46)"
---

**A step's `roles:` re-point applies to every request for the role within that step (amends Y46).** A step's `roles: {dmm: meter_b}` applies to EVERY request for the role `dmm` within that step: the test's own arguments, `instrument("dmm")`, and any function-scoped fixture/helper the test uses (e.g. `settled_dmm(dmm)`); the YAML never names helpers. A session-scoped fixture that requests a re-pointed role is a load error for that step (it was built once with one meter). The load check "test does not use the role name" is replaced by "something in the step requests the role". Decision 15.
