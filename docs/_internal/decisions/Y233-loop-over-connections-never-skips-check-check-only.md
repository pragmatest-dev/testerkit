---
id: Y233
date: 2026-12-23
title: "A loop over connections never skips a check, and a check is only taken at its own pin (the first…"
---

**A loop over connections never skips a check, and a check is only taken at its own pin (the first binding-mixture rules Y49 left for later).** (1) `context.connections.for_characteristic(X)` visits the connection for each of X's pins (matched by `function:`), also one shared with other characteristics; before, only the first-listed characteristic had it, the loop ran zero times and a failing check passed unseen. (2) A loop over `context.connections` or `for_characteristic` with no connection to visit is a `ConfigError`. (3) A `verify` or `measure` whose limit comes from the configuration or the part and belongs to a characteristic is a `ConfigError` at a pin or net that is not that characteristic's own; a `limit=` given in the call, or a `characteristic=` that is the limit's own, is taken as given. The plain loop visits a shared connection once. Known gaps: a characteristic placed by `net:` or `signal_group:` resolves to no connection, so its loop is the error of (2); a second plain loop in one test, or over one saved `for_characteristic(...)`, still visits only what the first left, usually nothing; in a plain loop, a check of another `function:` on the same pin is taken at both connections. Owner ruled A (2026-12-23).
