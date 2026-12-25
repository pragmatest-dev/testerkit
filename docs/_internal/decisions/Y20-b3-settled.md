---
id: Y20
date: 2026-11-16
title: "B3 settled"
---

**B3 settled.** `on_fail: continue` default (sequence / step / profile-by-step-id); `stop` = pytest `-x` semantics (current step finishes, teardown runs, unstarted steps recorded not-started), applies after retries are exhausted; inside a loop or sub-sequence `stop` ends the run unless the calling step says `continue`. `gate:` = operator prompt (PromptConfig shape) before the step; **declined gate → run TERMINATED** (cleanup runs). Always-run cleanup step (`always: true`) deferred until needed.
