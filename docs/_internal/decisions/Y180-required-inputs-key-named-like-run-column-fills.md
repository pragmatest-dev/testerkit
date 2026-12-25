---
id: Y180
date: 2026-12-03
title: "A `required_inputs` key named like a run column fills that column (closes Y32's \"operator never recorded…"
---

**A `required_inputs` key named like a run column fills that column (closes Y32's "operator never recorded from a prompt").** `operator_id: {message: …}` fills `operator_id`; `uut_lot_number: {…}` fills `uut_lot_number`; any other key stays in `session_inputs` only. A flag / launch-page field wins and that input is not asked. No new built-in requirements. Owner chose option A (2026-12-03).
