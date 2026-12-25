---
id: Y19
date: 2026-11-15
title: "B2 settled (`requires:` details, extends Y8)"
---

**B2 settled (`requires:` details, extends Y8).** Earlier-run passes don't count (required steps re-run in this run); a profile `skip` on a required step = load error; failed requirement → dependent SKIPPED with reason; may name any step in the same sequence incl. a sub-sequence call (must pass whole); requiring a later step or a cycle = error.
