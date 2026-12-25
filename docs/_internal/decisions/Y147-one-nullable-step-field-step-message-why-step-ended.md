---
id: Y147
date: 2026-11-30
title: "One nullable step field `step_message` = why the step ended as it did (amends Y138's \"no new column\")"
---

**One nullable step field `step_message` = why the step ended as it did (amends Y138's "no new column").** Holds the skip reason (narrowed away, unmet `requires:`, profile `skip: true`, pytest.skip text), the error text (exception type + message, not the traceback), or the termination cause (operator Stop/cancel). Empty for PASSED/FAILED. The in-memory `error_message` on step/vector models carries the value (the rename to match is a build detail to settle on the card). End-of-L3 owner decision 1.
