# Channels — single-channel detail

**URL:** `/channels/{channel_id}`

The drill-down view for a single channel. Shows the channel's
descriptor, a full time-series chart (reduced for very large series),
and a table of the same rows — all filterable by session and date range.

You reach this page by clicking a row in [/channels](list.md).

## Header

A page header showing the channel ID + a Back button (returns to the
channels list).

If the channel ID in the URL isn't registered, the page shows a
"Channel `<id>` is not registered." card with a link back to
`/channels`.

## Several kinds under one name

When the name holds more than one kind of value (`number`, `bool`,
`text`, `array`, `record`) and the URL names none, the page shows one
link per kind instead of the chart. With a session in the URL, only the
kinds that session wrote count. A page reading one kind draws only that
kind's live samples.

## Descriptor card

Below the header, a card summarises the channel's static metadata:
the data type, units, the instrument role and resource it belongs to
(when set), and the first-seen timestamp. Any recorded attributes
appear below when present.

## Filters

A filter card sits above the chart and data table with **Since** /
**Until** date pickers (default to no bounds — full history) and an
**X-axis toggle** between absolute time and elapsed offset.

Session scoping isn't a picker here: when you arrive from a run's
detail page with a session in the URL, a banner shows it with a Clear
button. To see one session's samples, reach this page from that run.

## Chart

Time-series chart of the filtered samples. Every sample is drawn up to
the `channels.display_max_points` limit in `testerkit.yaml` (default
20,000 rows). Above it, TesterKit reduces the window with M4 so the
chart stays responsive for long-running captures: the time range is cut
into pixel-column buckets and each bucket keeps its first, last, minimum
and maximum sample. Peaks and troughs stay at their original positions;
nothing is smoothed. Stored data is never reduced.

For **array / waveform channels** (e.g. scope captures), the chart
switches mode automatically: the 10 most recent captures overlay in
fading blue (newest darkest), and older captures collapse into a
gray min/max envelope behind them. This gives you an eye-diagram-
style view — the latest capture stands out, the historical envelope
shows drift over time.

## Data table

Below the chart, a paginated table of the same rows — same filters,
so above the display limit it lists the M4-reduced rows the chart draws. Columns: Received, Value, Source, and Session (shown as
the UUT serial + run start, not a UUID). Useful for copying specific
(timestamp, value) pairs into a notebook or for spotting outliers.

## Bookmarkable URL state

| Parameter | Meaning |
|---|---|
| `session_id` | Session scope (set by a deep-link from a run) |
| `kind` | The kind of value read (set by a row of the list, or by the page's choices) |
| `since` | Earliest sample timestamp |
| `until` | Latest sample timestamp |
| `x_mode` | X axis: `time` (absolute) or `offset` (elapsed) |

Bookmark the URL to share a specific channel + filter combination.

## Underlying data

The samples shown here come from the channel store. The chart and table show the stored rows as they are up to the display
limit, and the M4-reduced window above it.

For the storage layout, see
[Concepts → Data stores](../../../concepts/data/data-stores.md).

## See also

- [Channels list](list.md) — the table you came from
- [Concepts → Data stores](../../../concepts/data/data-stores.md)
