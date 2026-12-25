---
id: Y183
date: 2026-12-03
title: "Session-start prompts emit the same dialog events"
---

**Session-start prompts emit the same dialog events.** Every prompt goes through the dialog system; prompts asked at session start (identity, `required_inputs`, fixture/unit serial) emit `DialogOpened` / `DialogResponded` into the session's event log with `session_id` and, for a launched run, its run id (`_TESTERKIT_RUN_ID`), else no run id. No new events or fields. Events hold the raw exchange (question, answer, how, duration); `RunStarted` holds the resolved values. Requires the session to open before identity is resolved (restored in cc360376). Owner adopted (2026-12-03).
