---
id: Y213
date: 2026-12-04
title: "Status rule for errors (amended same day: 422, not 400)"
---

**Status rule for errors (amended same day: 422, not 400).** Request not understood (unknown query parameter, Y144) → 400; understood but its content cannot be used (a bad argument value — FastAPI's default for every HTTP route, not overridden — the ambiguous serial) → 422; the thing the request addresses is missing → 404 (RFC 9110 §15.5.5). MCP project setup: a `path` that does not exist (with `create=false`) or is not a directory → 422, the message says which. Owner ruled B, then adopted the 422 amendment after the API's existing convention was checked (2026-12-04).
