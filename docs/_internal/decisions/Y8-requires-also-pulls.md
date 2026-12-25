---
id: Y8
date: 2026-11-14
title: "`requires:` also pulls in"
---

`requires:` also pulls in: selecting step X (e.g. `-k`, UI "run X") also runs every step X requires, transitively, in sequence order. Not only "skip X if Y failed". Details (same-run only? profile `skip` on a required step?) open.
