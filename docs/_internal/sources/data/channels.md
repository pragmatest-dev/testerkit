# data/channels
Checked: 9edc7f8b
Code:
- src/testerkit/channels.py
- src/testerkit/data/channels/models.py
- src/testerkit/data/channels/store.py
- src/testerkit/data/ref.py
- src/testerkit/instruments/observer.py
- src/testerkit/execution/harness.py
- src/testerkit/pytest_plugin/helpers.py
- examples/08-waveform-evidence
- examples/09-instrument-streaming
Decisions: Y200 (one stream per wiring), Y218 (104) (the site is part of a stream), Y237 (a channel gives back what was saved), Y240 (channels are listed by kind)
Claims:
- "The name and the wiring identify it", the site: src/testerkit/data/channels/models.py, stream_key; src/testerkit/pytest_plugin/helpers.py, stream_site
- "a signal read at two pins": src/testerkit/instruments/observer.py, _wiring
- the kinds: src/testerkit/data/channels/models.py, channel_kind
- "it is a warning, and your test still gets the value": src/testerkit/instruments/observer.py, _store_value, _warn_not_stored
- "The link names the channel, the session, the wiring and the sample": src/testerkit/data/ref.py, stream_uri
- "Pass the open stream to observe": src/testerkit/execution/harness.py, Context.observe (Latchable)
- "A step that reads an instrument gets such a link": src/testerkit/instruments/observer.py, read
- "pruning deletes old signals that no saved run links to": src/testerkit/data/retention.py, _prune_channels_ref_aware
Runs:
- scripts/live_dmm_monitor.py (examples/09-instrument-streaming): two streams named dmm.voltage; the rows of the Channels screen
- a script that writes each kind, a wrong type, one name at two pins and one name with two kinds: the kinds, the error on the page, one stream for each pin, the error that asks for kind
- pytest in examples/08-waveform-evidence, testerkit show: the link; the run's Channels tab in a browser
- pytest in examples/10-artifacts-and-byte-streams, testerkit show: the psu.voltage link
- a test that writes 3.31 and then a text to dmm.voltage: the error on the page
