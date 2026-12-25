---
id: Y145
date: 2026-11-24
title: "Pages that use definitions show the error card instead of failing (refines Y143)"
---

**Pages that use definitions show the error card instead of failing (refines Y143).** When a definition they need is broken, the dashboard, launch page, designer, edit/new pages and the match tool still refuse to use the broken data (strict, Y64) but render: an error card naming file, field, problem and fix, plus a link to the relevant list page's problems filter (`?status=problems`). The launch page refuses to launch and says why. Never a crashed page. Same shared error-card component as detail pages (Y143).
