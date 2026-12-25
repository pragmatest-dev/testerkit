---
id: Y105
date: 2026-11-21
title: "Role entry fields (open item 7b)"
---

**Role entry fields (open item 7b).** Station/fixture role `channels:` map retired (`models/station.py:32`; nothing reads it; which physical channel a pin uses = fixture connection `instrument_channel` (Y60); what channels exist = the definition). Role `description:` kept: optional free text for display, same word/meaning as on station, fixture, part, connection; never referenced, never in run data.
