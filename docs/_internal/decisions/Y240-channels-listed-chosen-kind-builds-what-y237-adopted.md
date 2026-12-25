---
id: Y240
date: 2026-12-24
title: "Channels are listed and chosen by kind (builds what Y237 adopted)"
---

**Channels are listed and chosen by kind (builds what Y237 adopted).** Five kinds, the same words on screen, in Python, HTTP, MCP and the cloud: `number`, `bool`, `text`, `array`, `record`. A channel is listed once per stream and kind (the newest session's descriptor), and a reader may choose a kind. Kind is not part of a stream's identity: stream key, wiring tags, links, file names and events do not change. Nothing new is stored or sent: kind is worked out from `value_type` by one function, `channel_kind`, which the server imports too. `scalar:any` and unknown types have no kind. The page of a name with several kinds opens on the kind written last, with a switch beside the name (owner's choice of three mock-ups, 2026-12-24; a page of links came first and was rejected). Python, HTTP and MCP never guess: a mixed read is an error naming the kinds. Owner approved 2026-12-23.
