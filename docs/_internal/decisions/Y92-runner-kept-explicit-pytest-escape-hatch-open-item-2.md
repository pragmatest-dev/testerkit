---
id: Y92
date: 2026-11-21
title: "`runner:` kept as the explicit pytest escape hatch (open item 2 remainder)"
---

**`runner:` kept as the explicit pytest escape hatch (open item 2 remainder).** Same shape on profiles (`runner.addopts`) and sequence steps (`runner.markers: [{<plugin marker>: <args>}]`, was the sidecar entry's `runner.markers`); passes options/markers to pytest unchanged (`execution/profiles.py:200-215`, `pytest_plugin/markers.py:87-95`). Selection options `markexpr`/`keyword` stay forbidden (Y18: the sequence decides what runs). TesterKit features keep their own keys (e.g. `retry:` not a `flaky` marker); `runner:` only for what TesterKit doesn't model.
