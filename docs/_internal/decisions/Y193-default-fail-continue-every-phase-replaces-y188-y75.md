---
id: Y193
date: 2026-12-03
title: "Default `on_fail` is `continue` in every phase (replaces Y188; Y75 (5) \"one default for every step type\"…"
---

**Default `on_fail` is `continue` in every phase (replaces Y188; Y75 (5) "one default for every step type" stands).** The pytest norm (a failed test never stops the session; an outside reviewer "would expect continue by default"). Change it with the existing settings: the profile's top-level `on_fail:` (plan card L7-5, "the run's default"), the sequence default, or the step's own value — e.g. a production profile writes `on_fail: stop`. A per-phase `phases.<name>.on_fail` is a possible later addition (ROADMAP Later), not now ("A for now, we can add policy level later"). Owner ruled A (2026-12-03).
