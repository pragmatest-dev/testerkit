---
id: Y30
date: 2026-11-16
title: "Bare-run notice wording + no auto pickup"
---

**Bare-run notice wording + no auto pickup.** One line per pytest session, at start, never per test (owner: "how many notices are you planning? Most simple uses would be pytest to start"). No sequences: `Running without a sequence.` Sequences exist: `Running without a sequence. Available: <ids> — use pytest --sequence <name>`. Bare/IDE runs always use code defaults; TesterKit never picks a sequence step automatically (audit row 32 rejected).
