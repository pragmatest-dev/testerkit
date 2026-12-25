---
id: Y175
date: 2026-12-01
title: "Every level's END event carries that level's facts; every recorded value carries `source_method` (amends…"
---

**Every level's END event carries that level's facts; every recorded value carries `source_method` (amends Y147, Y152, Y151 and Y153 (decisions 3 and 5); names Y75).** (1) `RunEnded` gains the run's `inputs` / `outputs` (like `StepEnded`), so run-level values (the top sequence's params, `configure(..., level="run")`, `observe(..., level="run")`, a `prompt: level: run` answer, Y75) ride on the run's own end event, not on another level's event. (2) `StepEnded`, `VectorEnded` and `RunEnded` each carry the record's message (`step_message`, Y147). (3) Every recorded input / output value carries `source_method` (`operator`, `stand_in`, `code`, …): the "how captured" concept the channel store already uses. An automatic answer (Y152's `response_type: auto_answered` on `DialogResponded`) is therefore visible at rest, as `source_method: stand_in` on the answer's input / output entry. Resolves decision 4's open storage point. These event and struct fields are owner-approved additions. Decision 30.
