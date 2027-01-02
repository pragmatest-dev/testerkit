"""The channel pages: one stream per wiring, real empty states, one query per refresh."""

from __future__ import annotations

import asyncio
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest
from nicegui import ui
from nicegui.testing import User
from nicegui.testing.user_simulation import user_simulation

from testerkit.data.channels.models import (
    ChannelDescriptor,
    ChannelQueryResult,
    ChannelRecent,
    ChannelSample,
    ChannelStreamData,
    ChannelWithRecent,
    SessionStream,
    WiringFilter,
    batch_row_to_sample,
    samples_to_batch,
)
from testerkit.ui.pages.channels import detail
from testerkit.ui.pages.channels import list as list_page
from testerkit.ui.pages.channels.detail import (
    _append_live_samples,
    _BadgeLifecycle,
    _is_plottable,
)
from testerkit.ui.shared import components, services
from testerkit.ui.shared.components import channel_href
from testerkit.ui.shared.event_binding import ui_channel_data

_MAIN = Path(__file__).parent / "channel_pages_main.py"


def _stream(pin: str | None, role: str = "dmm") -> ChannelDescriptor:
    return ChannelDescriptor(
        channel_id="v_sense", instrument_role=role, uut_pin=pin, unit="V", session_id="s1"
    )


def _of_type(value_type: str) -> ChannelDescriptor:
    return ChannelDescriptor(
        channel_id="v_sense", value_type=value_type, session_id=value_type.removeprefix("scalar:")
    )


def _rows(n: int) -> list[dict[str, object]]:
    return [
        {
            "received_at": f"2026-01-01T00:00:0{i}+00:00",
            "value": float(i),
            "driver_method": "m",
            "session_id": "s1",
            "sample_offset": i,
        }
        for i in range(n)
    ]


class TestHelpers:
    @pytest.mark.parametrize(
        ("row", "drawn"),
        [
            ({"value": 1.5}, True),
            ({"value": False}, True),
            ({"value": [1.0, 2.0]}, True),
            ({"volts": 1.2, "state": "on"}, True),  # a record draws its first field
            ({"value": "idle"}, False),
            ({"value": ["a", "b"]}, False),
            ({"state": "on", "volts": 1.2}, False),
        ],
    )
    def test_a_row_is_plottable_when_it_holds_a_number(
        self, row: dict[str, object], drawn: bool
    ) -> None:
        assert _is_plottable(row) is drawn

    def test_channel_href_keeps_empty_wiring_values_and_the_session(self) -> None:
        wiring = WiringFilter(instrument_role="dmm", instrument_channel="", uut_pin="TP1")
        assert channel_href("v.sense", wiring, "S") == (
            "/channels/v.sense?instrument_role=dmm&instrument_channel=&uut_pin=TP1&session_id=S"
        )
        assert channel_href("v_sense") == "/channels/v_sense"

    def test_list_row_key_and_link_come_from_the_stream_key(self) -> None:
        stream = ChannelWithRecent(
            **_stream("TP1").model_dump(), recent=ChannelRecent(latest=1.5, samples=[1.0, 2.0])
        )
        row = list_page.channel_row(stream)
        assert row["key"] == "\x1f".join(("v_sense", "dmm", "", "TP1", "", "", "number"))
        assert row["label"] == "v_sense · TP1"
        assert list_page._stream_href(row, "S") == (
            "/channels/v_sense?instrument_role=dmm&instrument_channel=&uut_pin=TP1"
            "&kind=number&session_id=S"
        )

    def test_list_has_a_row_per_kind_and_filters_by_it(self) -> None:
        rows = [
            list_page.channel_row(ChannelWithRecent(**_of_type(t).model_dump()))
            for t in ("int", "str")
        ]
        assert [r["kind"] for r in rows] == ["number", "text"]
        assert rows[0]["key"] != rows[1]["key"]
        kept = list_page._apply_filters(
            rows, name="", kind="text", instrument="", since="", until=""
        )
        assert kept == [rows[1]]


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(services, "list_stream_writers", lambda channel_id, session_id: [])
    return tmp_path


async def test_a_wiring_filter_that_matches_nothing_names_the_filter(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(services, "list_channels", lambda: [_stream("TP1")])
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/channels/v_sense?uut_pin=TP9")
        await user.should_see("No stream of 'v_sense' matches uut_pin='TP9'.", retries=50)
        await user.should_see("Show every stream of v_sense")


async def test_a_name_that_is_not_registered_says_so(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(services, "list_channels", lambda: [])
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/channels/ghost")
        await user.should_see("Channel 'ghost' is not registered.", retries=50)


async def test_a_refresh_makes_one_query_and_picks_up_a_new_stream(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    listed = [[_stream("TP1")]]  # the page opens with one stream; TP2 appears later
    queries: list[WiringFilter | None] = []

    def _list() -> list[ChannelDescriptor]:
        current = list(listed[0])
        if queries:  # after the first query a second stream has started
            current = [_stream("TP1"), _stream("TP2")]
        return current

    def _query(channel_id: str, **kwargs: object) -> ChannelQueryResult:
        queries.append(kwargs.get("wiring"))  # type: ignore[arg-type]
        return ChannelQueryResult(
            channel_id=channel_id,
            streams=[
                ChannelStreamData(uut_pin="TP1", instrument_role="dmm", data=_rows(2)),
                ChannelStreamData(uut_pin="TP2", instrument_role="dmm", data=_rows(2)),
            ],
        )

    monkeypatch.setattr(services, "list_channels", _list)
    monkeypatch.setattr(services, "query_channel", _query)
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/channels/v_sense")
        await user.should_see("One series per stream.", retries=50)
        # The stream list was refreshed: TP2's descriptor card exists, labelled.
        await user.should_see("v_sense · TP2")
        assert len(queries) == 1  # one query for every stream, not one per stream
        assert queries[0] == WiringFilter()  # unfiltered by stream


async def test_a_multi_stream_chart_with_no_samples_is_a_card(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(services, "list_channels", lambda: [_stream("TP1"), _stream("TP2")])
    monkeypatch.setattr(
        services,
        "query_channel",
        lambda channel_id, **kw: ChannelQueryResult(
            channel_id=channel_id,
            streams=[
                ChannelStreamData(uut_pin="TP1", instrument_role="dmm"),
                ChannelStreamData(uut_pin="TP2", instrument_role="dmm"),
            ],
        ),
    )
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/channels/v_sense")
        await user.should_see("No samples in any stream for the current filters.", retries=50)


@pytest.mark.parametrize(("value_type", "value"), [("float", 7.5), ("str", "ready")])
async def test_the_table_takes_live_samples_and_keeps_the_chosen_page(
    project: Path, monkeypatch: pytest.MonkeyPatch, value_type: str, value: object
) -> None:
    (project / "testerkit.yaml").write_text("name: demo\nchannels:\n  display_max_points: 12\n")
    stream = _of_type(value_type)
    monkeypatch.setattr(services, "list_channels", lambda: [stream])
    monkeypatch.setattr(
        services,
        "query_channel",
        lambda channel_id, **kw: ChannelQueryResult(channel_id=channel_id, data=[]),
    )
    monkeypatch.setattr(
        services,
        "list_stream_kinds",
        lambda channel_id: [
            SessionStream("s1", stream.stream_key, stream.kind, datetime.now(UTC)),
        ],
    )
    monkeypatch.setattr(components, "lookup_session_label", lambda sid: ("unit 1", True))
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/channels/v_sense")
        await user.should_see("0 sample(s)", retries=50)
        signal = ui_channel_data("v_sense")

        def _send(n: int) -> None:
            now = datetime.now(UTC)  # one group: every sample has the same time
            with user:
                for i in range(n):
                    signal.emit(
                        ChannelSample(
                            channel_id="v_sense",
                            session_id="s1",
                            received_at=now,
                            value=value,
                            sample_offset=i,
                        )
                    )

        _send(10)
        await user.should_see("10 sample(s)", retries=50)
        (table,) = user.find(ui.table).elements
        table.pagination = {**table.pagination, "rowsPerPage": 10, "page": 2}
        _send(5)
        await user.should_see("12 sample(s)", retries=50)  # the limit
        assert table.pagination["page"] == 2
        assert len(table.rows) == len({row["id"] for row in table.rows}) == 12


async def test_a_name_of_several_kinds_is_read_one_kind_at_a_time(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    number, text = _of_type("float"), _of_type("str")
    kinds_queried: list[object] = []

    def _query(channel_id: str, **kwargs: object) -> ChannelQueryResult:
        kinds_queried.append(kwargs["kind"])
        rows = _rows(2)
        if kwargs["kind"] == "text":
            rows = [{**r, "value": "idle"} for r in rows]
        return ChannelQueryResult(channel_id=channel_id, data=rows)

    monkeypatch.setattr(services, "list_channels", lambda: [number, text])
    monkeypatch.setattr(services, "query_channel", _query)
    monkeypatch.setattr(
        services,
        "list_stream_kinds",
        lambda _: [
            SessionStream(d.session_id, d.stream_key, d.kind, last)
            for d, last in (
                (number, datetime(2026, 1, 2, tzinfo=UTC)),
                (text, datetime(2026, 1, 1, tzinfo=UTC)),
            )
        ],
    )
    async with user_simulation(main_file=_MAIN) as user:
        # None chosen: the kind written last, and a switch that reads the other in place.
        await user.open("/channels/v_sense")
        await user.should_see(kind=ui.echart, retries=50)
        assert kinds_queried == ["number"]
        switch = next(t for t in user.find(kind=ui.toggle).elements if "text" in t.options)
        assert (switch.options, switch.value) == (["number", "text"], "number")
        switch.value = "text"
        for _ in range(100):
            if len(kinds_queried) == 2:
                break
            await asyncio.sleep(0.05)
        assert kinds_queried == ["number", "text"]
        await user.should_see("str", retries=50)  # the card follows the switch
        await user.should_not_see("float")
        # Text has nothing to draw: the page is its table, with no chart or axis switch.
        await user.should_not_see("Chart")
        await user.should_see("Data")
        assert [t.options for t in user.find(kind=ui.toggle).elements] == [["number", "text"]]
        switch.value = "number"  # back to numbers: the chart returns
        await user.should_see("Chart", retries=50)
        kinds_queried.clear()

        await user.open("/channels/v_sense?kind=float")
        await user.should_see("one of: number, bool, text, list, dict", retries=50)

        # A session that wrote one of them needs no switch.
        await user.open("/channels/v_sense?session_id=str")
        await user.should_see("str", retries=50)
        await user.should_not_see(kind=ui.toggle, retries=50)
        assert kinds_queried == ["text"]

        await user.open("/channels/v_sense?kind=number")
        await user.should_see("Chart", retries=50)
        assert kinds_queried[-1] == "number"
        # A live sample of the other kind is not drawn.
        for session, value in ((text.session_id, 99.0), (number.session_id, 7.0)):
            ui_channel_data("v_sense").emit(
                ChannelSample(
                    channel_id="v_sense",
                    received_at=datetime.now(UTC),
                    value=value,
                    session_id=session,
                )
            )
        (chart,) = user.find(kind=ui.echart).elements
        for _ in range(100):
            if 7.0 in chart.options["series"][0]["data"]:
                break
            await asyncio.sleep(0.05)
        assert chart.options["series"][0]["data"] == [0.0, 1.0, 7.0]


class _FakeChart:
    """The part of ``ui.echart`` the live tail touches."""

    def __init__(self, options: dict) -> None:
        self.options = options
        self.updates = 0

    def update(self) -> None:
        self.updates += 1


def _live(wiring: str, value: float, offset: int = 0) -> ChannelSample:
    return ChannelSample(
        channel_id="v_sense",
        received_at=datetime(2026, 1, 1, 0, 0, offset, tzinfo=UTC),
        value=value,
        sample_offset=offset,
        wiring=wiring,
    )


class TestLiveTailRouting:
    """Y218 (98): each live point goes to its own stream's series by the batch's wiring."""

    def _chart(self) -> _FakeChart:
        return _FakeChart(
            {
                "series": [
                    {"type": "line", "name": "a", "data": []},
                    {"type": "line", "name": "b", "data": []},
                ]
            }
        )

    def test_points_land_on_their_own_streams_series(self) -> None:
        chart = self._chart()
        _append_live_samples(
            chart,  # type: ignore[arg-type]
            [_live("aaaa", 1.0, 1), _live("bbbb", 2.0, 2), _live("aaaa", 3.0, 3)],
            {"aaaa": 0, "bbbb": 1},
            {"aaaa": "a", "bbbb": "b"},
            multi=True,
        )
        series = chart.options["series"]
        assert [p[1] for p in series[0]["data"]] == [1.0, 3.0]
        assert [p[1] for p in series[1]["data"]] == [2.0]
        assert chart.updates == 1

    def test_offset_mode_places_points_at_the_stream_offset(self) -> None:
        chart = self._chart()
        _append_live_samples(
            chart,  # type: ignore[arg-type]
            [_live("bbbb", 2.0, 7)],
            {"aaaa": 0, "bbbb": 1},
            {"aaaa": "a", "bbbb": "b"},
            multi=True,
            x_mode="offset",
        )
        assert chart.options["series"][1]["data"] == [[7, 2.0]]

    def test_a_stream_that_appears_mid_session_gets_a_new_series(self) -> None:
        chart = self._chart()
        by_tag = {"aaaa": 0, "bbbb": 1}
        _append_live_samples(
            chart,  # type: ignore[arg-type]
            [_live("cccc", 5.0, 1)],
            by_tag,
            {"aaaa": "a", "bbbb": "b", "cccc": "c"},
            multi=True,
        )
        series = chart.options["series"]
        assert [s["name"] for s in series] == ["a", "b", "c"]
        assert by_tag["cccc"] == 2
        assert [p[1] for p in series[2]["data"]] == [5.0]

    def test_a_ninth_stream_that_appears_is_dashed(self) -> None:
        chart = _FakeChart({"series": []})
        tags = [f"tag{n}" for n in range(9)]
        _append_live_samples(
            chart,  # type: ignore[arg-type]
            [_live(tag, 1.0, 1) for tag in tags],
            {},
            {tag: tag for tag in tags},
            multi=True,
        )
        types = [s["lineStyle"]["type"] for s in chart.options["series"]]
        assert types == ["solid"] * 8 + ["dashed"]

    def test_a_page_narrowed_to_one_wiring_tails_only_that_wiring(self) -> None:
        chart = _FakeChart({"series": [{"type": "line", "data": []}], "xAxis": {"data": []}})
        _append_live_samples(
            chart,  # type: ignore[arg-type]
            [_live("aaaa", 1.0, 1), _live("bbbb", 9.0, 2)],
            {"aaaa": 0},
            {"aaaa": "a"},
            multi=False,
        )
        assert chart.options["series"][0]["data"] == [1.0]
        assert len(chart.options["xAxis"]["data"]) == 1

    def test_a_multi_stream_chart_drops_a_stream_the_page_does_not_show(self) -> None:
        chart = self._chart()
        _append_live_samples(
            chart,  # type: ignore[arg-type]
            [_live("zzzz", 4.0, 1)],
            {"aaaa": 0, "bbbb": 1},
            {"aaaa": "a", "bbbb": "b"},
            multi=True,
        )
        assert chart.updates == 0
        assert len(chart.options["series"]) == 2


class TestSampleCarriesWiring:
    def test_batch_row_reads_the_wiring_column(self) -> None:
        batch = samples_to_batch([_live("", 1.0)], wiring="ab12cd34")
        assert batch_row_to_sample(batch, 0).wiring == "ab12cd34"

    def test_a_batch_without_the_column_reads_as_unwired(self) -> None:
        batch = samples_to_batch([_live("", 1.0)]).drop_columns(["wiring"])
        assert batch_row_to_sample(batch, 0).wiring == ""


class _Badge:
    def __init__(self) -> None:
        self.state = "unknown"

    def mark_started(self) -> None:
        self.state = "live"

    def mark_closed(self) -> None:
        self.state = "closed"


def test_channel_badge_follows_the_latest_start_or_end() -> None:
    badge = _Badge()
    lifecycle = _BadgeLifecycle("ch", badge)
    lifecycle.on_started({"channel_id": "ch", "occurred_at": "2026-01-01T10:00:00"})
    assert badge.state == "live"
    lifecycle.on_closed({"channel_id": "ch", "occurred_at": "2026-01-01T11:00:00"})
    assert badge.state == "closed"
    # An older session's end cannot close a channel a newer session reopened.
    lifecycle.on_started({"channel_id": "ch", "occurred_at": "2026-01-01T12:00:00"})
    lifecycle.on_closed({"channel_id": "ch", "occurred_at": "2026-01-01T09:00:00"})
    assert badge.state == "live"
    lifecycle.on_started({"channel_id": "other", "occurred_at": "2026-01-02T00:00:00"})
    assert badge.state == "live"


def test_channel_badge_closes_on_an_end_with_no_start_seen() -> None:
    """A stream already live when the page opened: its end after the open closes the badge."""
    badge = _Badge()
    _BadgeLifecycle("ch", badge).on_closed({"channel_id": "ch", "occurred_at": "2026-01-01T11:00"})
    assert badge.state == "closed"


_W1, _W2 = "1a2b3c4d", "9c1b7e22"


def detail_page() -> object:
    """The page module the entry point ran (it imports it again)."""
    return sys.modules["testerkit.ui.pages.channels.detail"]


def _writer_rows(writer: str, values: list[float]) -> list[dict[str, object]]:
    return [
        {**row, "value": value, "writer_key": writer}
        for row, value in zip(_rows(len(values)), values, strict=True)
    ]


async def _chart_series(user: User) -> list[dict]:
    await user.should_see(kind=ui.echart, retries=50)
    (chart,) = user.find(ui.echart).elements
    return chart.options["series"]


@pytest.mark.parametrize("x_mode", ["time", "offset"])
async def test_each_writer_of_a_session_has_its_own_line(
    project: Path, monkeypatch: pytest.MonkeyPatch, x_mode: str
) -> None:
    """One session, two writers with the same offsets: two lines, the second writer's named."""
    rows = _writer_rows(_W1, [1.0, 2.0]) + _writer_rows(_W2, [10.0, 20.0])
    monkeypatch.setattr(services, "list_channels", lambda: [_stream("TP1")])
    monkeypatch.setattr(
        services,
        "query_channel",
        lambda channel_id, **kw: ChannelQueryResult(channel_id=channel_id, data=rows),
    )
    async with user_simulation(main_file=_MAIN) as user:
        monkeypatch.setattr(detail_page(), "lookup_session_label", lambda sid: ("unit 1", True))
        await user.open(f"/channels/v_sense?x_mode={x_mode}")
        series = await _chart_series(user)
    assert [s["name"] for s in series] == [f"unit 1 {_W1}", f"unit 1 {_W2}"]
    assert [[p[1] for p in s["data"]] for s in series] == [[1.0, 2.0], [10.0, 20.0]]


async def test_a_session_with_one_writer_is_one_unnamed_line(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rows = _writer_rows(_W1, [1.0, 2.0])
    monkeypatch.setattr(services, "list_channels", lambda: [_stream("TP1")])
    monkeypatch.setattr(
        services,
        "query_channel",
        lambda channel_id, **kw: ChannelQueryResult(channel_id=channel_id, data=rows),
    )
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/channels/v_sense")
        series = await _chart_series(user)
    (line,) = series
    assert "name" not in line
    assert line["data"] == [1.0, 2.0]


async def test_a_second_writer_of_one_stream_of_several_has_its_own_line(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(services, "list_channels", lambda: [_stream("TP1"), _stream("TP2")])
    monkeypatch.setattr(
        services,
        "query_channel",
        lambda channel_id, **kw: ChannelQueryResult(
            channel_id=channel_id,
            streams=[
                ChannelStreamData(
                    uut_pin="TP1",
                    instrument_role="dmm",
                    data=_writer_rows(_W1, [1.0]) + _writer_rows(_W2, [10.0]),
                ),
                ChannelStreamData(
                    uut_pin="TP2", instrument_role="dmm", data=_writer_rows(_W2, [5.0])
                ),
            ],
        ),
    )
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/channels/v_sense?x_mode=offset")
        series = await _chart_series(user)
    assert [s["name"] for s in series] == [
        "v_sense · TP2",
        f"v_sense · TP1 {_W1}",
        f"v_sense · TP1 {_W2}",
    ]
    assert [[p[1] for p in s["data"]] for s in series] == [[5.0], [1.0], [10.0]]


def test_a_live_second_writer_gets_its_own_series_on_a_multi_stream_chart() -> None:
    chart = _FakeChart({"series": [{"type": "line", "name": f"a {_W1}", "data": []}]})
    writers = {("aaaa", ""): [_W1, _W2]}
    for value, writer in ((1.0, _W1), (2.0, _W2), (3.0, _W2), (4.0, _W1)):
        _append_live_samples(
            chart,  # type: ignore[arg-type]
            [_live("aaaa", value).model_copy(update={"writer_key": f"{writer}-0000"})],
            {"aaaa": 0},
            {"aaaa": "a"},
            multi=True,
            writers=writers,
        )
    series = chart.options["series"]
    assert [s["name"] for s in series] == [f"a {_W1}", f"a {_W2}"]
    assert [[p[1] for p in s["data"]] for s in series] == [[1.0, 4.0], [2.0, 3.0]]


async def test_a_second_writer_that_starts_while_the_page_is_open_gets_its_own_line(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stream = _stream("TP1")
    rows = _writer_rows(_W1, [1.0, 2.0])
    monkeypatch.setattr(services, "list_channels", lambda: [stream])
    monkeypatch.setattr(
        services,
        "query_channel",
        lambda channel_id, **kw: ChannelQueryResult(channel_id=channel_id, data=list(rows)),
    )
    monkeypatch.setattr(
        services,
        "list_stream_kinds",
        lambda channel_id: [
            SessionStream("s1", stream.stream_key, stream.kind, datetime.now(UTC)),
        ],
    )
    async with user_simulation(main_file=_MAIN) as user:
        monkeypatch.setattr(detail_page(), "lookup_session_label", lambda sid: ("unit 1", True))
        await user.open("/channels/v_sense")
        assert len(await _chart_series(user)) == 1
        rows += _writer_rows(_W2, [10.0])
        with user:
            ui_channel_data("v_sense").emit(
                _live(stream.stream_key.tag, 10.0).model_copy(
                    update={"session_id": "s1", "writer_key": _W2, "received_at": datetime.now(UTC)}
                )
            )
        series = []
        for _ in range(50):
            series = await _chart_series(user)
            if len(series) == 2:
                break
            await asyncio.sleep(0.1)
    assert [s["name"] for s in series] == [f"unit 1 {_W1}", f"unit 1 {_W2}"]


def _wrote(*writers: str) -> list[tuple[str, str, str]]:
    tag = _stream("TP1").stream_key.tag
    return [("s1", tag, writer) for writer in writers]


@pytest.mark.parametrize(
    ("x_mode", "history", "sparse"),
    [
        ("time", _writer_rows(_W1, [1.0, 2.0]) + _writer_rows(_W2, [10.0]), False),
        ("offset", _writer_rows(_W1, [1.0, 2.0]) + _writer_rows(_W2, [10.0]), False),
        # the reduced history holds no sample of the second writer
        ("time", _writer_rows(_W1, [1.0, 2.0]), True),
        ("offset", _writer_rows(_W1, [1.0, 2.0]), True),
    ],
)
async def test_live_samples_go_to_their_writers_line_without_a_reload(
    project: Path,
    monkeypatch: pytest.MonkeyPatch,
    x_mode: str,
    history: list[dict[str, object]],
    sparse: bool,
) -> None:
    stream = _stream("TP1")
    reads: list[str] = []

    def _query(channel_id: str, **kw: object) -> ChannelQueryResult:
        reads.append(channel_id)
        return ChannelQueryResult(channel_id=channel_id, data=list(history))

    monkeypatch.setattr(services, "list_channels", lambda: [stream])
    monkeypatch.setattr(services, "query_channel", _query)
    monkeypatch.setattr(
        services, "list_stream_writers", lambda channel_id, session_id: _wrote(_W1, _W2)
    )
    monkeypatch.setattr(
        services,
        "list_stream_kinds",
        lambda channel_id: [SessionStream("s1", stream.stream_key, stream.kind, datetime.now(UTC))],
    )
    async with user_simulation(main_file=_MAIN) as user:
        monkeypatch.setattr(detail_page(), "lookup_session_label", lambda sid: ("unit 1", True))
        await user.open(f"/channels/v_sense?x_mode={x_mode}")
        series = await _chart_series(user)
        assert series[0]["name"] == f"unit 1 {_W1}"
        assert len(series) == (1 if sparse else 2)
        with user:
            for writer, value, offset in ((_W2, 20.0, 7), (_W1, 3.0, 8)):
                ui_channel_data("v_sense").emit(
                    _live(stream.stream_key.tag, value, offset).model_copy(
                        update={
                            "session_id": "s1",
                            "writer_key": writer,
                            "received_at": datetime.now(UTC),
                        }
                    )
                )
        await asyncio.sleep(0.8)
        series = await _chart_series(user)
    assert [s["name"] for s in series] == [f"unit 1 {_W1}", f"unit 1 {_W2}"]
    assert [p[1] for p in series[0]["data"]] == [1.0, 2.0, 3.0]
    assert [p[1] for p in series[1]["data"]] == ([20.0] if sparse else [10.0, 20.0])
    if x_mode == "offset":
        assert series[1]["data"][-1] == [7, 20.0]
    assert len(reads) == 1


def test_live_arrays_go_to_their_writers_line_on_the_offset_axis(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(detail, "lookup_session_label", lambda sid: ("unit 1", True))
    chart = _FakeChart({"series": [{"name": f"unit 1 {_W1}", "data": [[0, 1.0]]}]})
    sample = _live("aaaa", 0.0).model_copy(
        update={"session_id": "s1", "writer_key": _W2, "value": [5.0, 6.0]}
    )
    for _ in range(2):
        detail._append_live_samples(
            chart,  # type: ignore[arg-type]
            [sample],
            {"aaaa": 0},
            {"aaaa": "a"},
            multi=False,
            x_mode="offset",
            writers={("aaaa", "s1"): [_W1, _W2]},
        )
    series = chart.options["series"]
    assert [s["name"] for s in series] == [f"unit 1 {_W1}", f"unit 1 {_W2}"]
    assert series[0]["data"] == [[0, 1.0]]
    assert series[1]["data"] == [[0, 5.0], [1, 6.0], [2, 5.0], [3, 6.0]]


async def test_writers_of_another_session_do_not_reload_a_session_page(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stream = _stream("TP1")
    reads: list[str] = []
    asked: list[str | None] = []

    def _query(channel_id: str, **kw: object) -> ChannelQueryResult:
        reads.append(channel_id)
        return ChannelQueryResult(channel_id=channel_id, data=_writer_rows(_W1, [1.0]))

    def _writers_of(channel_id: str, session_id: str | None) -> list[tuple[str, str, str]]:
        asked.append(session_id)
        return _wrote(_W1)

    monkeypatch.setattr(services, "list_channels", lambda: [stream])
    monkeypatch.setattr(services, "query_channel", _query)
    monkeypatch.setattr(services, "list_stream_writers", _writers_of)
    monkeypatch.setattr(
        services,
        "list_stream_kinds",
        lambda channel_id: [
            SessionStream(sid, stream.stream_key, stream.kind, datetime.now(UTC))
            for sid in ("s1", "s2")
        ],
    )
    async with user_simulation(main_file=_MAIN) as user:
        monkeypatch.setattr(detail_page(), "lookup_session_label", lambda sid: ("unit 1", True))
        await user.open("/channels/v_sense?session_id=s1")
        await _chart_series(user)
        with user:
            for writer in (_W1, _W2):
                ui_channel_data("v_sense").emit(
                    _live(stream.stream_key.tag, 5.0).model_copy(
                        update={
                            "session_id": "s2",
                            "writer_key": writer,
                            "received_at": datetime.now(UTC),
                        }
                    )
                )
        await asyncio.sleep(0.8)
        (series,) = await _chart_series(user)
    assert series["data"] == [1.0]
    assert reads == ["v_sense"]
    assert asked == ["s1"]


def test_named_lines_on_the_time_axis_stay_in_time_order(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(detail, "lookup_session_label", lambda sid: ("unit 1", True))
    monkeypatch.setattr(detail, "_axis_tick", str)
    first = datetime(2026, 1, 1, 0, 0, 5, tzinfo=UTC)
    chart = _FakeChart(
        {
            "series": [{"name": f"unit 1 {_W1}", "data": [[first.isoformat(), 1.0]]}],
            "xAxis": {"data": [first.isoformat()]},
        }
    )
    for writer, second, value in ((_W2, 3, 2.0), (_W1, 4, 9.0), (_W1, 6, 3.0)):
        sample = _live("aaaa", value, second).model_copy(
            update={"session_id": "s1", "writer_key": writer}
        )
        detail._append_live_samples(
            chart,  # type: ignore[arg-type]
            [sample],
            {"aaaa": 0},
            {"aaaa": "a"},
            multi=False,
            writers={("aaaa", "s1"): [_W1, _W2]},
        )
    one, two = chart.options["series"]
    assert [p[1] for p in one["data"]] == [1.0, 3.0]  # the older sample waits for a reload
    assert [p[1] for p in two["data"]] == [2.0]
    ticks = chart.options["xAxis"]["data"]
    assert ticks == sorted(ticks) and len(ticks) == 3
