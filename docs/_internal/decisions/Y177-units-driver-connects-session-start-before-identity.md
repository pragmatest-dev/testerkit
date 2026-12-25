---
id: Y177
date: 2026-12-03
title: "The unit's driver connects at session start, before the identity prompt (L8-4; completes Y61, Y108)"
---

**The unit's driver connects at session start, before the identity prompt (L8-4; completes Y61, Y108).** When the part names a `driver:`, the session creates and connects it before deciding whether to prompt, reads `serial_number`, `part_number`, `revision` (ruling 8; missing ones are not reported), and that same connection is the `uut` the tests use. Reported serial → no prompt, recorded with `uut_identity_source: reported`; a serial also typed / scanned / flagged must match or the run stops. A unit that reports nothing (e.g. powered on later by a test fixture) falls back to the prompt/scan per phase policy. Replaces the card's "do not move the connect". Owner chose option A (2026-12-03).
