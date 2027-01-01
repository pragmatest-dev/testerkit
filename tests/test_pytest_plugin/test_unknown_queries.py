"""An unknown channel name, a time given as text, and the marker that ``prompt`` asks for (#160)."""

from __future__ import annotations

import time
import warnings
from contextlib import contextmanager
from datetime import datetime
from types import SimpleNamespace
from uuid import uuid4

import pyarrow as pa
import pytest

from testerkit import channels
from testerkit.data.channels.store import ChannelStore
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.event_store import EventStore
from testerkit.data.models import as_time
from tests.test_execution.inner_run import INI, run_pytest

pytest_plugins = ["pytester"]


def test_a_channel_that_does_not_exist_warns_once_and_suggests_nothing():
    name = f"no_such_{uuid4().hex}"
    with pytest.warns(UserWarning) as said:
        assert channels.query(name).num_rows == 0
    assert [str(w.message) for w in said] == [f'No channel named "{name}".']
    assert said[0].filename == __file__
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert channels.query(name).num_rows == 0


def test_a_name_that_is_listed_a_moment_later_gives_no_warning(monkeypatch: pytest.MonkeyPatch):
    name = f"late_{uuid4().hex}"
    looked: list[int] = []

    class Late:
        def query(self, *args, **kwargs):
            return pa.table({})

        def channels(self):
            looked.append(1)
            return [SimpleNamespace(channel_id=name)] if len(looked) > 1 else []

    @contextmanager
    def client(directory):
        yield Late()

    monkeypatch.setattr(channels, "channel_query_client", client)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        channels.query(name)
    assert len(looked) == 2


def test_a_time_as_text_selects_by_time_and_a_channel_that_exists_gives_no_warning():
    name = f"ch_{uuid4().hex}"
    store = ChannelStore(resolve_data_dir(), uuid4(), serve=True)
    store.open()
    store.write(name, 1.5)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        deadline = time.monotonic() + 10
        while not channels.query(name, start="2000-01-01", end="2999-12-31T23:59:59").num_rows:
            assert time.monotonic() < deadline
            time.sleep(0.02)
        assert channels.query(name, start="2999-01-01").num_rows == 0
    store.close()


def test_events_since_takes_a_time_as_text():
    assert EventStore.get_shared().events(session_id=uuid4(), since="2000-01-01") == []
    assert EventStore.get_shared().sessions(session_id=uuid4(), since="2000-01-01") == []


def test_a_time_as_text_is_utc_without_an_offset_and_other_text_is_named():
    assert as_time("2026-12-24", "start") == as_time(datetime(2026, 12, 24), "start")
    with pytest.raises(ValueError, match="start='yesterday' is not a date or a time"):
        as_time("yesterday", "start")


def test_prompt_shows_the_marker_to_write(pytester: pytest.Pytester):
    pytester.makeini(INI)
    pytester.makepyfile(
        test_inner="""
def test_ask(prompt):
    prompt("colour")
"""
    )
    result = run_pytest(pytester, f"--uut-serial-number={uuid4().hex}")
    result.stdout.fnmatch_lines(['*@pytest.mark.testerkit_prompts(colour={"message": "..."})*'])


def test_a_wrong_entry_of_the_prompts_marker_is_named(pytester: pytest.Pytester):
    pytester.makeini(INI)
    pytester.makepyfile(
        test_inner="""
import pytest

@pytest.mark.testerkit_prompts(a={"message": "m", "wrong_key": 1})
def test_ask(prompt):
    prompt("a")
"""
    )
    result = run_pytest(pytester, f"--uut-serial-number={uuid4().hex}")
    said = result.stdout.str() + result.stderr.str()
    assert "INTERNALERROR" not in said
    assert "prompts.a.wrong_key" in said
