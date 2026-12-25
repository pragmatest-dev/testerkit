---
id: Y90
date: 2026-11-21
title: "Profile `stations: [...]` replaces `station_type:` (open item 2)"
---

**Profile `stations: [...]` replaces `station_type:` (open item 2).** Same key and shape as fixture `stations:` (Y69): station definitions the profile may run on; a definition that `base:`s on a listed one counts. Checked at run start (wrong station = error naming station and list); omitted = any station. A check, not a selector — the station is still picked by hostname / `--station` (Y62/Y64). Replaces today's `station_type` check (`execution/profiles.py:393`).
