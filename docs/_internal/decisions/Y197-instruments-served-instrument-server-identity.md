---
id: Y197
date: 2026-12-03
title: "Instruments served by the instrument server are identity-checked by the server (extends Y41 to served…"
---

**Instruments served by the instrument server are identity-checked by the server (extends Y41 to served roles; triage O1).** The instrument server, the only process that talks to the instrument, checks model (and pinned serial) once when it connects; the result travels with the role; each site records the existing `IdentityVerified` event and stops on a mismatch exactly like a local role. The multi-site orchestrator's own shared-driver connect is checked the same way. No new event or field. Owner ruled A (2026-12-03).
