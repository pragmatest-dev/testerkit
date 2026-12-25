---
id: Y212
date: 2026-12-04
title: "Helper data on an error: an extension member AND in the message (extends Y144)"
---

**Helper data on an error: an extension member AND in the message (extends Y144).** An error that carries helper data keeps it as an RFC 9457 extension member (§3.2; RFC 9457's own `errors` array, RFC 7807's `invalid_params`) and also states it in `detail`, so a model reads it and a program uses the field (MCP practice: `isError` result, readable text + structured fields). E.g. `{"type": "about:blank", "title": "Not Found", "status": 404, "detail": "File not found: tests/test_rial.py. Did you mean: tests/test_rail.py?", "suggestions": ["tests/test_rail.py"]}`; "Test not found" keeps `searched` the same way. Error replies only — nothing stored. Owner ruled C (2026-12-04).
