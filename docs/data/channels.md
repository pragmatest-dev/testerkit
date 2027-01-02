# Channels

A channel is a named signal over time, such as `dmm.voltage`, the voltage a multimeter reads during a test. TesterKit saves each value with the time it arrived. One saved value is a sample.

A measurement is one reading with a verdict. A channel keeps the readings around it, so you can see how a voltage got to the value you measured.

"Channel" also has other meanings at the bench: an input of an instrument, such as channel 1 of an oscilloscope, and a position of a switch. On this page it is always the recorded signal. The input is called the instrument channel.

## Channel

The [`09-instrument-streaming` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/09-instrument-streaming) reads a multimeter 50 times a second. A class in the example stands in for the instrument. Shortened, its script is:

```python
# scripts/live_dmm_monitor.py (shortened)
import testerkit.channels
from testerkit import connect

with connect("bench_01") as station:
    dmm = station.instrument("dmm")
    with testerkit.channels.stream("dmm.voltage", instrument_role="dmm") as sink:
        for _ in range(3000):
            sink.write(dmm.measure_voltage())
```

`connect` opens the instruments of the station `bench_01`, and `dmm` is the multimeter's [role](../stations/roles.md), its name in the station file. `stream` opens the channel `dmm.voltage`, and `sink.write` adds one sample to it. A channel needs no setup: the first sample creates it.

## Stream identity

A stream is one signal path within a channel name. The name and the wiring identify it. The wiring is the instrument role, the instrument channel and the pin of the unit under test, as far as they are known. When several units are tested at the same time, the [site](../fixtures/sites.md) is part of it too.

The example's script says which instrument its samples come from, with `instrument_role`. A second script that writes `dmm.voltage` without it makes a second stream of the same name, which the Channels screen lists like this:

| Channel | Latest | Type | Instrument |
|---|---|---|---|
| dmm.voltage | 3.34335 | number | |
| dmm.voltage · dmm | 3.34335 | number | dmm |

Several processes of one session can write the same stream, such as the workers of a launched run with `-n`. Each is a writer, and every sample of each is kept. Each writer counts its samples from 0.

A signal read at two pins through a switch gives two streams in the same way, so samples of different pins are never mixed. When you ask for a name, you get all its streams. To get one, [give its wiring as well](read-channel-data.md#saved-samples).

## Sample kinds

The kind says what a sample is:

| Kind | A sample is |
|---|---|
| `number` | a number, such as 3.31 |
| `bool` | true or false |
| `text` | a text, such as a status |
| `list` | a list of values, such as a waveform |
| `dict` | several named values, such as a voltage and a current |

The first sample fixes the type of the stream for the [session](sessions.md). Integers and floats go together: when the first float arrives in a stream of integers, the stream holds floats for the rest of the session, so a later `9` is saved as `9.0`. No value is lost. TesterKit never rounds an integer to make it fit: where an integer above 2^53 could change as a float, the value that arrives is refused. In a dict, and in a list of lists, each value keeps its first type: write `1.0` where floats may follow. Another type gives an error, which names the types as Python writes them:

```text
ValueError: Channel 'dmm.voltage': type 'float' is fixed for this session; cannot change to 'str'
```

Another session can use the same name for another kind. The Channels screen then lists the name once for each kind.

## Record fields

A dict sample is a record, and every field of it is saved. For example, a record with `value`, `sample_interval_seconds` and `label` keeps all three fields even when `value` is a list. A later record can have a new field, or leave one out: when you read the channel, a field that a sample didn't have is empty. A field that is empty at first takes its type from its first value. A field that changes its type is still an error.

The fields of all records with one channel name are joined, so give each kind of record a name of its own, such as `psu.status` and `chamber.status`. A misspelled field becomes a field of its own.

## Sample sources

Samples come from [`stream`](../tests/stream-a-signal.md) and from [`observe`](../tests/waveforms.md); a driver call [saves none](../stations/recorded-calls.md). A whole waveform is one sample.

## Links from readings

In the [`08-waveform-evidence` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/08-waveform-evidence), a test records an oscilloscope waveform with `observe("scope_step", wf)` and checks the rise time calculated from it. The waveform is stored in the channel `scope_step`. The step gets an output `scope_step` with a link to it:

```text
channel://scope_step?session=4c986301-709a-46d0-aa2e-dbf140265449&sample_offset=0&instrument_role=&instrument_channel=&uut_pin=&writer_key=9c1b7e22
```

The link names the channel, the session, the wiring, the sample, counted from 0, and in `writer_key` the writer that saved it. A link without `writer_key`, as saved by 0.7, reads every writer of the session. A link to an open stream also has `sample_count`: `sample_offset=50&sample_count=20` is the 20 samples from number 50 on, those that the test, or the vector of a loop, recorded. The waveform is on the **Channels** tab of the run's page, under the name of its test.

A step that reads an instrument gets such a link for the instrument's channel too. Samples written with `stream` are not linked by themselves, and [pruning](manage-data.md#pruning) deletes old signals that no saved run links to. Pass the open stream to `observe` to link it: `observe("supply", sink)`. The link then covers what was recorded in that test or vector, not the whole channel of the session.

## Related pages

- [Read channel data](read-channel-data.md): get a signal back, or follow it live.
- [Stream a signal](../tests/stream-a-signal.md): record samples from a test.
- [Channel file](../reference/channels-schema.md): the format on disk.
