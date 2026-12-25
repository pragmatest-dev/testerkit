---
id: Y121
date: 2026-11-23
title: "AD12 replaced: one connection per (pin, function) per site"
---

**AD12 replaced: one connection per (pin, function) per site.** A pin may have several fixture connections, told apart by optional `function:` (e.g. `dc_voltage` to the DMM, `ac_voltage` to the scope). Two connections on the same pin with the same function, or both without one, in the same site = load error naming both (fix: add `function:`). When a characteristic needs a pin and more than one connection could serve it = error naming the candidates — replaces today's silent "first function-less connection wins" (`execution/connections.py:164-196`); the fixture manager's pin map (`fixtures/manager.py:71-74`, last-entry-wins today) follows the same rule. A pin with exactly one connection needs no `function:`; entry order is irrelevant. Two output drivers on one net at once stays the deferred driver-contention check (Y27/Y86). Role-exists part of AD12 already covered (Y69/Y100).
