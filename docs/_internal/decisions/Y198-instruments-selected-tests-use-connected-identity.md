---
id: Y198
date: 2026-12-03
title: "Instruments the selected tests use are connected and identity-checked before step 1 (settles Y41's…"
---

**Instruments the selected tests use are connected and identity-checked before step 1 (settles Y41's "session-start" vs Y174 (28a); owner: "I don't like the surprise of a step ending a run perhaps hours into it").** After collection, every role the selected tests take as arguments or their sequence steps name is connected and checked before the first step; a mismatch stops the session before anything is recorded. A `-k`-narrowed run connects only its tests' instruments (rest of the bench may be off). Y174 (28a) holds (those entries turn `connected: true` before step 1). Exception: a lookup by name in a test body (`instrument("dmm")`) still connects and checks on first use, and a mismatch there stops the run where it happens; docs steer authors to declare roles as arguments. Owner ruled C (2026-12-03).
