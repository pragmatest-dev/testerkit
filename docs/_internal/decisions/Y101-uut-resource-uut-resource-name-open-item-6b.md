---
id: Y101
date: 2026-11-21
title: "`uut_resource` → `uut_resource_name` (open item 6b)"
---

**`uut_resource` → `uut_resource_name` (open item 6b).** Fixture key (and per-site in `sites:`), the string the part's driver uses to reach the unit; same word as Y57 with the `uut_` prefix (Y66/Y80). Stays on the fixture (where the unit plugs in is fixture wiring). Default-and-override like instruments (Y64): the fixture definition holds the default; a fixture asset record may override it (and per-site values) for one copy — added to `FixtureAsset`'s allowed fields (amends Y65).
