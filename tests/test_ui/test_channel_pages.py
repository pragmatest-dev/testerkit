"""The channel pages: one stream per wiring, real empty states, one query per refresh."""

from __future__ import annotations

from pathlib import Path

import pytest
from nicegui.testing.user_simulation import user_simulation

from testerkit.data.channels.models import (
    ChannelDescriptor,
    ChannelQueryResult,
    ChannelRecent,
    ChannelStreamData,
    ChannelWithRecent,
    StreamKey,
    WiringFilter,
)
from testerkit.ui.pages.channels import list as list_page
from testerkit.ui.shared import services
from testerkit.ui.shared.components import channel_href

_MAIN = Path(__file__).parent / "channel_pages_main.py"


def _stream(pin: str | None, role: str = "dmm") -> ChannelDescriptor:
    return ChannelDescriptor(
        channel_id="v_sense", instrument_role=role, uut_pin=pin, unit="V", session_id="s1"
    )


def _rows(n: int) -> list[dict[str, object]]:
    return [
        {
            "received_at": f"2026-01-01T00:00:0{i}+00:00",
            "value": float(i),
            "source_method": "m",
            "session_id": "s1",
            "sample_offset": i,
        }
        for i in range(n)
    ]


class TestHelpers:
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
        row = list_page._row_for_channel(stream)
        assert row["key"] == "\x1f".join(StreamKey("v_sense", "dmm", "", "TP1"))
        assert row["label"] == "v_sense · TP1"
        assert list_page._stream_href(row, "S") == (
            "/channels/v_sense?instrument_role=dmm&instrument_channel=&uut_pin=TP1&session_id=S"
        )


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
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
    monkeypatch.setattr(services, "channel_stream_keys", lambda *a, **k: [])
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
    monkeypatch.setattr(services, "channel_stream_keys", lambda *a, **k: [])
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/channels/v_sense")
        await user.should_see("No samples in any stream for the current filters.", retries=50)
