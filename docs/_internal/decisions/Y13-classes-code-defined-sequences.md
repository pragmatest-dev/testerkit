---
id: Y13
date: 2026-11-15
title: "Classes = code-defined sequences"
---

**Classes = code-defined sequences.** Test class ⇔ sequence/sub-sequence, method ⇔ step (`id` = method name), class-level markers ⇔ sequence-level fields, method markers ⇔ step fields (today's class-level sweep already buckets methods per outer value, `hooks.py:725-748`). A YAML step may call a class like a sub-sequence (`sequence: <node id of class>`); profiles address `call_id/method`. Limit: a class can't hold two instances of one method — use YAML for that. **Fixed per-step parameters: `params:`** at step / call / sequence level, with a matching `@pytest.mark.testerkit_params(...)` marker. Owner framing: the code analogue is a function's default arguments, or a caller passing arguments — so cascade = test default < step `params` < profile. Recorded as step inputs; same name in `params` and `sweeps` at one level = error; unknown name = error listing accepted names. Open (prototype item): pytest refuses to parametrize an argument that has a default, so overriding a defaulted argument needs a supported pytest route (the clean-room prototype used a private attribute). Replaces B1's earlier `conditions:` / one-element-sweep recommendation.
