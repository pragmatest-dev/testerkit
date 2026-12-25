---
id: Y146
date: 2026-11-25
title: "Config `usefixtures` is a load error (amends Y131)"
---

**Config `usefixtures` is a load error (amends Y131).** Config marks are attached after pytest fixes each test's fixtures, so a config `usefixtures` never runs its fixtures (re-audit of `markers.md`, reproduced with plain pytest). A `usefixtures` entry in config marks (`runner.markers` now, step/sequence `marks:` from L3a-8) fails at load: put `@pytest.mark.usefixtures` on the test or use an autouse fixture. Y131's "accumulating marks still add up" now holds for `filterwarnings` and other marks read at run time, not `usefixtures`. Card F-18.
