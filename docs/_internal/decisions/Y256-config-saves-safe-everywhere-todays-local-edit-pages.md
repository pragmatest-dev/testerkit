---
id: Y256
date: 2026-12-23
title: "Config saves are safe everywhere, and today's local edit pages go until the new editors replace them…"
---

**Config saves are safe everywhere, and today's local edit pages go until the new editors replace them (extends Y68, Y190 from the setup commands to every save; applies Y218 (93)'s reasoning to the other kinds).** (1) A save rewrites only the lines that changed: comments, key order and untouched lines stay. (2) The change can be seen before it is saved. (3) A file that someone else changed since it was read is never overwritten. (4) A save that fails leaves the original intact. This holds with or without git, and for HTTP and MCP saves, which today delete any field left out. (5) The New and Edit buttons for stations, parts, fixtures and instruments are hidden, and saving in System Designer is off, until the new editors arrive; viewing stays. (6) One bad station file no longer breaks the fixture and part detail pages or blocks Launch. Known issues 150 to 158, 160 and 163. Not covered: 161 (screens that show too little, for the new viewers) and 162. Offered and not chosen: repair the current pages; leave them up. Owner ruled B (2026-12-23).
