---
id: Y169
date: 2026-11-30
title: "Station role `channels:` stays removed (confirms Y105)"
---

**Station role `channels:` stays removed (confirms Y105).** Physical ports belong to the instrument definition, wiring to fixture connections, stream names to the test (`observe(name, …)`). L4 note: a stream from a wired port carries `instrument_role` + `instrument_channel` + `uut_pin`, like a measurement. Decision 21.
