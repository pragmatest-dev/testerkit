---
id: Y139
date: 2026-11-23
title: "A step needs a fixture only when its test asks for routing (defines Y67's \"needing wiring\")"
---

**A step needs a fixture only when its test asks for routing (defines Y67's "needing wiring").** Triggers: the test uses the `pins` or `fixture_manager` fixture, or the `testerkit_connections` marker (today's mid-run checks: `pytest_plugin/__init__.py:137-143, 854, 874`, `execution/connections.py:297`) — now checked before the run starts. A limit naming a `characteristic` never needs a fixture, even if the characteristic has a pin (its numbers come from the part, `execution/harness.py:1428-1445`); a pin on a characteristic is a product fact, not a wiring demand. Keeps the progression (a part, level 2, never forces a fixture, level 4); example 05 (part, no fixture) keeps running. `measurements_linked_to_spec` (Y124) is still satisfied by the characteristic reference. Plan card L4-4: drop the "characteristic has a pin" / `characteristics:` triggers; done-criteria add "example 05 still runs with no fixture".
