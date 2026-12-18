"""What a test takes, as the owner ruling of 2026-12-18 defines it.

A role argument is that instrument (a switch role is the whole switch); ``connections`` the
instruments and channels of the connections it names; ``pins``, ``routes`` and
``fixture_manager`` those of all the site's connections, and never the rest of the switch.
Through other fixtures too: the item's whole fixture closure counts.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from testerkit.execution import _state
from testerkit.models.test_config import FixtureConnection, FixtureDefinition, SwitchRoute
from testerkit.pytest_plugin import hooks, reservation
from testerkit.pytest_plugin.reservation import Take, item_take

CONNECTIONS = {
    "vdmm": FixtureConnection(
        name="vdmm",
        instrument_role="dmm",
        instrument_channel="1",
        uut_pin="TP1",
        route=SwitchRoute(switch_role="mux", channels=["1", "2"]),
    ),
    "vpsu": FixtureConnection(
        name="vpsu",
        instrument_role="psu",
        instrument_channel="1",
        uut_pin="TP2",
        route=SwitchRoute(switch_role="mux", channels=["3"]),
    ),
    "direct": FixtureConnection(
        name="direct", instrument_role="scope", instrument_channel="1", uut_pin="TP3"
    ),
}


@pytest.fixture(autouse=True)
def _wired(monkeypatch: pytest.MonkeyPatch) -> Any:
    fixture = FixtureDefinition(id="f", connections=CONNECTIONS)
    monkeypatch.setattr(
        reservation,
        "_wiring",
        lambda config: reservation._Wiring(fixture, CONNECTIONS, frozenset({"mux"})),
    )
    _state.set_registered_instrument_roles(frozenset({"dmm", "psu", "scope", "mux"}))
    yield
    _state.set_registered_instrument_roles(frozenset())


def _item(*closure: str, connections: list[str] | None = None, cls: type | None = None) -> Any:
    marks = [pytest.mark.testerkit_connections(connections).mark] if connections is not None else []
    item = SimpleNamespace(
        cls=cls,
        fixturenames=list(closure),
        stash=pytest.Stash(),
        config=SimpleNamespace(stash=pytest.Stash()),
        iter_markers=lambda name: iter(m for m in marks if m.name == name),
    )
    item.session = SimpleNamespace(items=[item])
    return item


def test_a_role_argument_is_that_instrument() -> None:
    assert item_take(_item("dmm", "tmp_path")) == Take(roles=frozenset({"dmm"}))


def test_a_switch_role_argument_is_the_whole_switch() -> None:
    assert item_take(_item("mux")) == Take(switches=frozenset({"mux"}))


def test_a_role_reached_through_another_fixture_counts() -> None:
    # The closure lists every fixture the test needs, the ones its fixtures need included.
    assert item_take(_item("setup_rig", "psu")).roles == {"psu"}


@pytest.mark.parametrize("fixture", ["pins", "routes", "fixture_manager"])
def test_the_wiring_fixtures_take_every_connection_but_never_the_whole_switch(fixture: str) -> None:
    take = item_take(_item(fixture))
    assert take.roles == {"dmm", "psu", "scope"}
    assert take.channels == {("mux", "1"), ("mux", "2"), ("mux", "3")}
    assert take.switches == frozenset()


def test_connections_take_only_the_ones_they_name() -> None:
    take = item_take(_item("connections", connections=["vpsu"]))
    assert take.roles == {"psu"}
    assert take.channels == {("mux", "3")}
    assert take.switches == frozenset()


def test_a_named_direct_connection_takes_its_instrument_alone() -> None:
    assert item_take(_item(connections=["direct"])) == Take(roles=frozenset({"scope"}))


def test_a_name_the_fixture_lacks_takes_nothing_here() -> None:
    assert item_take(_item(connections=["nope"])) == Take()


def test_everything_together() -> None:
    take = item_take(_item("scope", "mux", connections=["vdmm"]))
    assert take == Take(
        roles=frozenset({"scope", "dmm"}),
        switches=frozenset({"mux"}),
        channels=frozenset({("mux", "1"), ("mux", "2")}),
    )


def test_a_class_that_holds_an_instrument_takes_its_tests_full_set(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(hooks, "_outer_values_for", lambda item: ())

    @pytest.mark.usefixtures("psu")
    class Holds:
        pass

    first, second = _item("scope", cls=Holds), _item("pins", cls=Holds)
    first.session.items = second.session.items = [first, second]
    take = hooks._class_hold_take(first, Holds)
    assert take.roles == {"psu", "scope", "dmm"}
    assert take.channels == {("mux", "1"), ("mux", "2"), ("mux", "3")}
    assert take.switches == frozenset()


def test_a_class_that_holds_nothing_takes_nothing() -> None:
    class Plain:
        pass

    assert hooks._class_hold_take(_item("dmm", cls=Plain), Plain) == Take()
