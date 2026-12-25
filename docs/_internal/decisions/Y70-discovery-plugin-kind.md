---
id: Y70
date: 2026-11-20
title: "Discovery plugin `kind`"
---

**Discovery plugin `kind`.** `DiscoveryProtocol` (`instruments/discovery/_base.py`, entry point `testerkit.discovery`) gains class attribute `kind` = `instrument` (default) or `fixture`; same two methods; both return equipment identity (manufacturer, model, serial, firmware — Y66). `station setup` uses instrument plugins; `fixture setup <id>` uses fixture plugins for a self-identifying fixture (controller, ID chip/RFID reader), then instrument plugins for built-in instruments (asks which answering instruments belong to the fixture). No `unit` kind (units identify via the part's driver, Y61; never files). Passive fixtures need no plugin; identified by scanned label if `serialized: true`. Where an instrument belongs: whatever physically carries it — stays on the bench across fixture swaps → station `instruments:`; leaves with the fixture → fixture `instruments:`; one role namespace, duplicate = load error. Owner: fixtures with instruments/controllers are a small fraction — advanced tier; docs lead with station instruments + fixture wiring.
