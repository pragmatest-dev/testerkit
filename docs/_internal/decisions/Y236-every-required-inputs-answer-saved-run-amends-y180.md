---
id: Y236
date: 2026-12-23
title: "Every `required_inputs` answer is saved with its run (amends Y180, uses Y175's run-level inputs)"
---

**Every `required_inputs` answer is saved with its run (amends Y180, uses Y175's run-level inputs).** `operator_id` and `uut_lot_number` still fill their columns. Any other key is an input of the run itself, next to the top sequence's params: a number when `prompt_type: number`, with the prompt's `unit`, otherwise text; `source_method: operator`, however the value was given. It is never an input of a step, because readings are compared only at the same step inputs. A flag or environment variable that is not a number for a `number` input is an error before the run opens. No new field, event or setting. Known limits: like every run-level value it is written when the run ends, so a run that is killed keeps none; a key that is also a param of the top sequence replaces that param on the run's own record. Found by the agent demo rehearsals (issues 51 and 54). Owner approved 2026-12-23.
