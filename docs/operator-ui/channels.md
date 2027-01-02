# Channels

The Channels screen lists the recorded signals, such as the voltage a multimeter read, and plots each one, also while it is being recorded. Open it at `/channels`.

![A table of voltage signals with the latest value, a small curve, the type, the instrument and the time of the last update](../_assets/operator-ui/channels.png)

## Contents

Each row is a [stream](../data/channels.md#stream-identity), one signal path. `dmm.dc_voltage · TP_VOUT @ left` is the multimeter's voltage at the pin `TP_VOUT`, for the site `left`. `@` is there only when several units were tested at once. Without a known pin, the instrument's role stands in its place, with the channel if it is known, as in `psu.voltage · psu`. A name alone is a signal written without its instrument. **Latest** is the last value, and **History** a small curve of the last samples. The list updates during a run.

## Actions

A click on a row opens the signal's page, with its details, a chart and a table of the samples. The word beside its name tells you if it is being recorded:

| Word | Meaning |
|---|---|
| **live** | Samples are arriving. The chart and the table follow them; the table adds new rows once a second and keeps your page. |
| **open** | The recording started while the page was open, but no sample arrived in the last few seconds. |
| **closed** | The recording ended. |
| **idle** | No sample in the last few seconds, and the page didn't see the recording start. It may still be going on. |

**Time** and **Offset** set the X axis. **Offset** is the number of the sample, counted from the start of each session, which lays several recordings over each other. A chart of one stream has a line for each session. When several processes of one session wrote the signal, such as the workers of a launched run with `-n`, each has its own line: the second and later ones are named with 8 characters of the writer's ID after the session. A chart of one stream with several lines doesn't add new samples by itself; the table does, and reloading the page draws them. After eight lines the colours repeat, and those lines are dashed.

## Filters

On the list: **Channel ID contains**, **Type** and **Instrument**. **Don't use Since (ISO) and Until (ISO) there:** the first hides nothing, and the second hides every signal. On a signal's page, **Since** and **Until** take a date. The address keeps them.

## Command

`testerkit channels` prints the samples of one signal:

```text
$ testerkit channels dmm.dc_voltage --last-n 2
received_at               value       session_id
------------------------  ----------  ------------------------------------
2026-12-25T23:36:05-0700  3.29852411  333371e1-4d1f-4ffd-98f0-97853de75967
2026-12-25T23:36:05-0700  3.29882946  333371e1-4d1f-4ffd-98f0-97853de75967
```

## Empty state

- "No channels recorded yet." No test has saved a signal.
- "No channels match the current filters."
- An unknown name gives "Channel 'name' is not registered." While the [channels index is built](../data/manage-data.md#index-rebuild), a name that isn't read yet gives "The channels index is still being built." with the files read and the total, and the page loads again when the index is built. A saved channel file that TesterKit is not allowed to read is named in the log of the channels service, and, only while the index is still being built, on that card and in `IndexNotReadyError`.

## Related pages

- [Channels](../data/channels.md): what a channel and a stream are.
- [Read channel data](../data/read-channel-data.md): get the samples with a command or Python.
- [Stream a signal](../tests/stream-a-signal.md): record one in a test.
