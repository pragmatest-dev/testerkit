---
id: Y191
date: 2026-12-03
title: "A fixture's own roles resolve at first use (voids the timing half of coordinator ruling L6 6; applies Y96,…"
---

**A fixture's own roles resolve at first use (voids the timing half of coordinator ruling L6 6; applies Y96, Y182).** Every fixture's own role names are registered at startup as placeholders; when a test first asks for one, it resolves to that role of the fixture actually chosen — named (flag/profile/`default_fixture`) or picked automatically ("only one that fits", decided after collection). No chosen fixture provides it → error naming the fixture that does. A role argument still never itself triggers a fixture choice (Y139). Owner ruled B (2026-12-03).
