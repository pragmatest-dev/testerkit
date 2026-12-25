---
id: Y79
date: 2026-11-21
title: "G-O10 (+ O12): override grain = Y78's rule"
---

**G-O10 (+ O12): override grain = Y78's rule.** In the override order (code default < sequence default < calling step < step < profile < command line; later wins), every keyed map a profile overrides (`limits:`, `params:`, `prompts:`) merges by key: a named entry replaces WHOLE (no field-level change — e.g. can't change only `high`; may swap a characteristic reference for numbers or back), unnamed entries untouched, `name: null` removes (a limit removed → measurement recorded, not judged, DONE). A prompt step's singular `limit:` is replaced whole by step name. **Exceptions to "later wins", stated in one place:** tighter guardband wins; innermost spec band wins (Y34); `base:` merge (Y78); asset overlay of per-asset fields (Y59/Y64). Part files are never patched by sequences or profiles (Y15/Y21). O16 (may a per-limit `guardband_pct` loosen the phase policy) not decided here.
