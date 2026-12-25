---
id: Y182
date: 2026-12-03
title: "An active fixture follows Y177 (applies Y61/Y67)"
---

**An active fixture follows Y177 (applies Y61/Y67).** A single-site fixture with its own `driver:` connects at session start, before the fixture-serial prompt; reported serial → no prompt, recorded; a serial also given (flag/scan) must match or the run stops; nothing reported → prompt per phase policy. The first connection stays open and is the one the tests use (one connection per session, same as the unit). Active fixtures with sites stay rejected (Y179). Owner confirmed (2026-12-03).
