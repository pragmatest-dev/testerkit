---
id: Y228
date: 2026-12-22
title: "`context.changed` remembers a value only if the test asked about it, and forgets it if the vector breaks…"
---

**`context.changed` remembers a value only if the test asked about it, and forgets it if the vector breaks right after that value changed.** Breaks = an error or a failed `assert`; a missed limit does not count. The docs teach asking the instrument whenever it can answer. Docs issue 35. Not built.
