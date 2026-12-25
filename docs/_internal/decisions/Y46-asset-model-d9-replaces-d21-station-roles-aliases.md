---
id: Y46
date: 2026-11-17
title: "Asset model D9 (+ replaces D21): station roles are the aliases; steps may re-point them"
---

**Asset model D9 (+ replaces D21): station roles are the aliases; steps may re-point them.** Owner: "Roles are actual aliases that matter. There's not another valid way to pass along expectations." A test's role-named argument binds to the same-named station role by default (role fixtures, `hooks.py:247-290`) — the intended simple path, not an exception. A sequence step may re-point with `roles: {<test role name>: <station role>}` (explicit; checked at load: target role exists on the station, the test uses that name). Both role fixtures and `instrument("…")` honour the map. Revives the dormant per-step alias machinery (`execution/accessors.py:21-38` reads it; nothing populates it since sequences were deleted; `hooks.py:1220` clears it) under the key `roles:` (old key was `aliases:`). Lets one library test run against two identical meters as two steps without a fixture file.
