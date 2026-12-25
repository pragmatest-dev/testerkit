---
id: Y235
date: 2026-12-23
title: "The API shows a run's waiting steps when asked"
---

**The API shows a run's waiting steps when asked.** `include_incomplete` (the Python queries' name, off by default) on `GET /api/runs/{run_id}`, `/steps`, `/steps/tree` and the matching MCP tools also returns the steps that are running, waiting or never ran, the last with the recorded reason. While the run is in progress, a step with no `started_at` and no outcome is waiting, and one that has started and not ended is running; once the run has ended they never ran, or were cut off. Without it the answer has only the steps with a final result (finished, skipped, or aborted with the run), and is an empty list when the run has none; not found means there is no such run. No new stored column. Owner approved 2026-12-23.
