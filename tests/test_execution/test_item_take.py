"""What a test takes, as the owner ruling of 2026-12-18 defines it.

A role argument is that instrument (a switch role is the whole switch); listed connections the
instruments and channels of those they name; ``pins``, ``connections``, ``routes`` and
``fixture_manager`` those of all the site's connections, and never the rest of the switch.
Through other fixtures too: the item's whole fixture closure counts.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from testerkit.execution import _state
from testerkit.models.test_config import FixtureConnection, FixtureDefinition, SwitchRoute
from testerkit.pytest_plugin import autouse, hooks, reservation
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
    # the dmm has one connection, so a call to it closes that route: its channels are taken too
    assert item_take(_item("dmm", "tmp_path")) == Take(
        roles=frozenset({"dmm"}), channels=frozenset({("mux", "1"), ("mux", "2")})
    )


def test_a_switch_role_argument_is_the_whole_switch() -> None:
    assert item_take(_item("mux")) == Take(switches=frozenset({"mux"}))


def test_a_role_reached_through_another_fixture_counts() -> None:
    # The closure lists every fixture the test needs, the ones its fixtures need included.
    assert item_take(_item("setup_rig", "psu")).roles == {"psu"}


@pytest.mark.parametrize("fixture", ["pins", "connections", "routes", "fixture_manager"])
def test_the_wiring_fixtures_take_every_connection_but_never_the_whole_switch(fixture: str) -> None:
    take = item_take(_item(fixture))
    assert take.roles == {"dmm", "psu", "scope"}
    assert take.channels == {("mux", "1"), ("mux", "2"), ("mux", "3")}
    assert take.switches == frozenset()


def test_listed_connections_take_only_the_ones_they_name() -> None:
    take = item_take(_item(connections=["vpsu"]))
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


def test_a_class_takes_what_it_names_and_not_what_its_tests_take(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(hooks, "_outer_values_for", lambda item: ())

    @pytest.mark.usefixtures("psu")
    class Holds:
        pass

    first, second = _item("scope", cls=Holds), _item("pins", cls=Holds)
    first.session.items = second.session.items = [first, second]
    take = hooks._class_hold_take(first, Holds)
    assert take == Take(roles=frozenset({"psu"}))


def test_a_class_that_holds_nothing_takes_nothing() -> None:
    class Plain:
        pass

    assert hooks._class_hold_take(_item("dmm", cls=Plain), Plain) == Take()


class _Pool:
    """What the guard asks the pool: which roles and channels the running test holds."""

    def __init__(self, roles: set[str] = frozenset(), channels: set[tuple[str, str]] = frozenset()):  # type: ignore[assignment]
        self.roles, self.channels = roles, channels

    def holds_reservation(self, role: str) -> bool:
        return role in self.roles

    def holds_resource(self, role: str, resource: str | None = None) -> bool:
        return role in self.roles or (resource is not None and resource in self.roles)

    def holds_channel(self, role: str, channel: str) -> bool:
        return (role, channel) in self.channels


def _guard(
    pool: _Pool,
    repointed: dict[str, str] | None = None,
    visible: set[str] = frozenset(),  # type: ignore[assignment]
    resources: dict[str, str] | None = None,
) -> Any:
    return reservation._Guard(
        pool=pool,  # type: ignore[arg-type]
        shared=frozenset({"dmm", "dmm_b", "dmm2", "mux", "psu"}),
        visible=frozenset(visible),
        repointed=repointed or {},
        connections=CONNECTIONS,
        test="test_x",
        resources=resources or {},
    )


def _fails(guard: Any, name: str) -> str | None:
    try:
        reservation._check_request(guard, name)
    except pytest.fail.Exception as exc:
        return str(exc)
    return None


def test_a_shared_role_the_test_did_not_reserve_fails_with_the_advice() -> None:
    message = _fails(_guard(_Pool()), "dmm")
    assert message is not None and "Fix: add `dmm` to the test's arguments" in message


def test_a_role_the_test_reserved_is_never_refused() -> None:
    assert _fails(_guard(_Pool({"dmm"})), "dmm") is None


def test_a_repointed_role_is_judged_by_its_target() -> None:
    guard = _guard(_Pool({"dmm_b"}), {"dmm": "dmm_b"})
    assert _fails(guard, "dmm") is None
    message = _fails(_guard(_Pool(), {"dmm": "dmm_b"}), "dmm")
    assert message is not None and "`dmm_b`" in message and "add `dmm`" not in message


def test_a_role_that_is_not_shared_is_never_refused() -> None:
    assert _fails(_guard(_Pool()), "scope") is None


@pytest.mark.parametrize("name", ["instrument", "instruments"])
def test_instrument_and_instruments_fail_at_once(name: str) -> None:
    message = _fails(_guard(_Pool({"dmm"})), name)
    assert message is not None and "cannot be requested while the test runs" in message


@pytest.mark.parametrize("name", ["pins", "routes", "fixture_manager"])
def test_the_wiring_fixtures_need_the_instruments_and_channels_reserved(name: str) -> None:
    held = {"dmm", "psu"}
    channels = {("mux", "1"), ("mux", "2"), ("mux", "3")}
    assert _fails(_guard(_Pool(held, channels)), name) is None
    message = _fails(_guard(_Pool(held, channels - {("mux", "3")})), name)
    assert message is not None and "`mux`" in message and f"add `{name}`" in message
    assert _fails(_guard(_Pool(held | {"mux"})), name) is None  # the whole switch is enough
    assert _fails(_guard(_Pool(set(), channels)), name) is not None  # instruments missing


def test_the_request_patch_is_installed_once_and_put_back(monkeypatch: pytest.MonkeyPatch) -> None:
    original = reservation._original_getfixturevalue
    cleanups: list[Any] = []

    class Config:
        stash = pytest.Stash()
        add_cleanup = staticmethod(cleanups.append)

    config = Config()
    monkeypatch.setattr(
        reservation,
        "_wiring",
        lambda _config: reservation._Wiring(None, {}, frozenset(), frozenset({"dmm"})),
    )
    monkeypatch.setattr(reservation, "_installed_by", None)
    monkeypatch.setattr(reservation, "_active", {})
    first, second = _item("dmm"), _item("dmm")
    first.config = second.config = config
    first.name = second.name = "test_x"
    try:
        reservation.guard_role_requests(first, _Pool())  # type: ignore[arg-type]
        patched = pytest.FixtureRequest.getfixturevalue
        reservation.release_role_requests(config)  # type: ignore[arg-type]
        reservation.guard_role_requests(second, _Pool())  # type: ignore[arg-type]
        assert pytest.FixtureRequest.getfixturevalue is patched is not original
        assert len(cleanups) == 1  # never re-installed per test
        cleanups[0]()
        assert pytest.FixtureRequest.getfixturevalue is original
    finally:
        pytest.FixtureRequest.getfixturevalue = original  # type: ignore[method-assign]


def test_what_is_in_the_tests_own_closure_is_never_refused() -> None:
    guard = _guard(_Pool(), visible={"dmm", "pins"})
    assert _fails(guard, "dmm") is None
    assert _fails(guard, "pins") is None
    assert _fails(guard, "psu") is not None


def test_what_is_held_is_compared_by_resource_not_role_name() -> None:
    # `dmm_b` names a resource the test holds under another role: the pool says it holds it.
    assert _fails(_guard(_Pool({"dmm_b"})), "dmm_b") is None


def test_a_repointed_role_is_not_visible_unless_the_closure_has_it() -> None:
    # A step's role mapping does not switch the guard off for a late request.
    guard = _guard(_Pool(), {"dmm": "dmm_b"})
    assert _fails(guard, "dmm_b") is not None
    assert _fails(guard, "dmm") is not None
    assert _fails(_guard(_Pool({"dmm_b"}), {"dmm": "dmm_b"}), "dmm") is None


def test_a_role_without_a_record_is_compared_by_the_stations_resource() -> None:
    # `dmm2` names the resource the test holds as `dmm`; the pool has no record of `dmm2` yet.
    guard = _guard(_Pool({"AAA::1"}), resources={"dmm2": "AAA::1"})
    assert _fails(guard, "dmm2") is None
    assert _fails(_guard(_Pool(), resources={"dmm2": "AAA::1"}), "dmm2") is not None


def test_the_connections_fixture_takes_what_pins_does() -> None:
    assert item_take(_item("connections")) == item_take(_item("pins"))


def test_context_takes_the_connections_of_its_characteristics(monkeypatch: Any) -> None:
    monkeypatch.setattr(
        autouse,
        "characteristic_connections",
        lambda item, fixture: [fixture.connections["vpsu"]],
    )
    assert item_take(_item("context")).roles == {"psu"}
    assert item_take(_item("dmm")).roles == {"dmm"}
