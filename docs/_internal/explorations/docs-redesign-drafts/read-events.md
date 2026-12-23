# Read events

An event is one thing that happened during a run, with its time: an instrument connected, a step started, a reading was judged. Read them when the result alone doesn't explain what went wrong. For example, was the meter connected before the supply was switched on, and what was the last thing that worked?

For the result itself, [Find and read a run](find-and-read-a-run.md) is quicker.

> **Draft note, remove before publishing.** Checked on main `87c5dabd` (0.7.2), run 2026-12-23. Outputs are trimmed to the lines that matter.

## Look at them on the screen

Run `testerkit serve` and open **Events**. Each row has a time, a type and a short summary. Click a row to see everything that was saved with it.

Choose an **Event type** or a **Role**, such as `dmm`, to see less. The filters are kept in the address of the page, so you can send somebody the link.

There's no command for events. In a terminal, use Python.

## Get the events of one run

```python
# read_events.py
from testerkit.queries import EventStore, RunsQuery

run = RunsQuery().list_recent(serial="PB-0001", limit=1)[0]

store = EventStore()
for event in store.events(run_id=run.run_id):
    print(event["occurred_at"], event["event_type"])
store.close()
```

Here is what one test with one meter leaves behind:

```text
2026-12-23T10:22:50.402068Z run.started
2026-12-23T10:22:50.402325Z fixture.instrument_connected
2026-12-23T10:22:50.402410Z test.steps_discovered
2026-12-23T10:22:50.376252Z instrument.reserved
2026-12-23T10:22:50.403680Z test.step_started
2026-12-23T10:22:50.403848Z channel.started
2026-12-23T10:22:50.404008Z test.observation
2026-12-23T10:22:53.051877Z test.measurement
2026-12-23T10:22:53.053369Z test.step_ended
2026-12-23T10:22:53.054206Z instrument.released
2026-12-23T10:22:53.056338Z fixture.instrument_disconnected
2026-12-23T10:22:53.056562Z run.ended
2026-12-23T10:22:53.056659Z channel.ended
2026-12-23T10:22:53.542694Z run.materialized
```

They come in the order TesterKit received them. `instrument.reserved` happened a little earlier than its place in the list, so when the order matters, compare `occurred_at`. The last line means the run's result file has been written.

## Ask for less

| You want | Add |
|---|---|
| One run | `run_id=run.run_id` |
| Everything from one start of `pytest`, also what came before the run | `session_id=run.session_id` |
| One kind | `event_type="test.measurement"` |
| One instrument | `role="dmm"` |
| A period | `since=` and `until=`, as Python `datetime` values with a time zone |
| Only the most recent | `limit=20` |

Each event is a dictionary. All of them have `event_type`, `occurred_at`, `session_id` and `run_id`. The rest depends on the kind:

```python
for event in store.events(run_id=run.run_id, event_type="test.measurement"):
    print(event["measurement_name"], event["value"], event["unit"], event["outcome"])
```

```text
v_rail_lowest 3.02 V failed
```

[Event types](../reference/data/event-types.md) lists every kind and what it carries.

## Read them from another program

While `testerkit serve` runs, the same events are at an address any program can read, as JSON:

```bash
curl "http://localhost:8000/api/events?type=test.measurement&limit=20"
```

## Good to know

- **Times are in UTC here,** and local on the screen and in `testerkit runs`. The `Z` at the end tells you.
- **A misspelled type gives an empty list, not an error.** Copy the name from the list of event types.
- **The samples of a channel aren't events.** You see that a recording started and ended. The samples are in [the channel](read-channel-data.md).
- **For yield, or to compare many runs, don't count events.** [Yield and metrics](yield-and-metrics.md) and [Explore measurements](explore-measurements.md) already know which attempts count.

WAITS: Y144. In the events request, the filter `type` will have the name of the column, `event_type`.
