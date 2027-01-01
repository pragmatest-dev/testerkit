# What is recorded

A call to your [driver](drivers.md) is not recorded. `dmm.measure_dc_voltage()` returns its value to your test and saves nothing, and `psu.set_voltage(5.0)` sets the supply and leaves no record. TesterKit saves what the test or the script saves.

## Save a reading

| To save | Use | It is saved |
|---|---|---|
| A reading that a limit judges | [`verify`](../tests/record-a-value.md) | with the step, with its limit and outcome |
| A reading without judging it | [`measure`](../tests/record-a-value.md) | with the step |
| A value about the step, such as a temperature or a waveform | [`observe`](../tests/record-a-value.md) | with the step |
| Many samples of one signal | [`stream`](../tests/stream-a-signal.md) | in a [channel](../data/channels.md), a signal recorded over time |

```python
# tests/test_rail.py (excerpt)
psu.set_voltage(5.0)
verify("v_rail", dmm.measure_dc_voltage(), limit=V_RAIL)
```

Here `v_rail` is saved. The setting of the supply is not; to keep it with the step, write it with [`context.configure`](../tests/record-a-value.md).

In a [bench session](../runs/bench-sessions.md), where a script uses the instruments without a test, save a value with `station.observe` or with [`testerkit.channels`](../reference/python-channels-files.md).

## Earlier versions

TesterKit 0.7 recorded some driver calls by the names of their methods. Channels and events that it saved still open. The [upgrade guide](../deployment/upgrades.md) says what to write instead.

## Related pages

- [Record a value](../tests/record-a-value.md): the calls that save from a test.
- [Channels](../data/channels.md): find and open recorded signals.
