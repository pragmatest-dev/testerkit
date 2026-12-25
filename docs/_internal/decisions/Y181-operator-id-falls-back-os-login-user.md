---
id: Y181
date: 2026-12-03
title: "`operator_id` falls back to the OS login user"
---

**`operator_id` falls back to the OS login user.** Order: `--operator` / launch-page field → a `required_inputs` key `operator_id` (Y180) → the OS login user. Never empty when a login user is known. A phase that needs a real person lists `operator_id` in `required_inputs`, so it is always asked and the fallback never applies. Owner adopted (2026-12-03).
