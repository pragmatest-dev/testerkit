"""The opposite-nesting check over resources: pairs, longer loops, a whole switch, and the
orders that are fine."""

from __future__ import annotations

from testerkit.pytest_plugin import nesting
from testerkit.pytest_plugin.nesting import Level, Nesting, Path, channel_node


def _path(*levels: tuple[str, set[str]], whole: dict[int, set[str]] | None = None) -> Path:
    whole = whole or {}
    return Path(
        levels=tuple(
            Level(place=place, resources=frozenset(res), whole_switches=frozenset(whole.get(i, ())))
            for i, (place, res) in enumerate(levels)
        )
    )


def _loop(*paths: Path) -> list[str] | None:
    found = Nesting.of(paths).cycle()
    return None if found is None else [edge.source for edge in found]


def test_one_order_everywhere_is_fine() -> None:
    assert (
        _loop(
            _path(("class A", {"dmm"}), ("test x", {"psu"})),
            _path(("class B", {"dmm"}), ("test y", {"psu"})),
        )
        is None
    )


def test_a_then_b_against_b_then_a_is_a_loop_naming_both_places() -> None:
    nest = Nesting.of(
        [
            _path(("class A", {"dmm"}), ("test x", {"psu"})),
            _path(("call c", {"psu"}), ("test y", {"dmm"})),
        ]
    )
    loop = nest.cycle()
    assert loop is not None
    text = nesting.message(loop)
    assert "class A" in text and "call c" in text and "test x" in text and "test y" in text


def test_a_longer_loop_is_found() -> None:
    assert _loop(
        _path(("p1", {"a"}), ("t1", {"b"})),
        _path(("p2", {"b"}), ("t2", {"c"})),
        _path(("p3", {"c"}), ("t3", {"a"})),
    )


def test_the_same_resource_at_two_levels_of_one_path_is_fine() -> None:
    assert _loop(_path(("class A", {"dmm"}), ("test x", {"dmm", "psu"}))) is None


def test_taking_together_never_makes_a_loop() -> None:
    assert _loop(_path(("test x", {"dmm", "psu"})), _path(("test y", {"psu", "dmm"}))) is None


def test_a_whole_switch_holds_every_channel_of_it() -> None:
    holds_switch = _path(("class A", set()), ("test x", {"dmm"}), whole={0: {"sw"}})
    takes_channel_holding_dmm = _path(("class B", {"dmm"}), ("test y", {channel_node("sw", "2")}))
    assert _loop(holds_switch, takes_channel_holding_dmm)


def test_a_whole_switch_against_a_channel_in_the_other_order_is_a_loop() -> None:
    a = _path(("class A", {"dmm"}), ("test x", set()), whole={1: {"sw"}})
    b = _path(("class B", {channel_node("sw", "1")}), ("test y", {"dmm"}))
    assert _loop(a, b)


def test_taking_what_an_outer_level_already_keeps_never_waits() -> None:
    assert (
        _loop(
            _path(("class A", {"dmm", "psu"}), ("test x", {"psu"})),
            _path(("class A", {"dmm", "psu"}), ("test y", {"dmm"})),
        )
        is None
    )


def test_two_channels_of_a_switch_are_not_in_each_others_way() -> None:
    a = _path(("class A", {channel_node("sw", "1")}), ("test x", {"dmm"}))
    b = _path(("class B", {"dmm"}), ("test y", {channel_node("sw", "2")}))
    assert _loop(a, b) is None


def test_a_channel_of_a_switch_kept_whole_never_waits() -> None:
    a = _path(("class A", set()), ("test x", {channel_node("sw", "1")}), whole={0: {"sw"}})
    assert _loop(a) is None


def test_a_meter_at_the_address_of_a_switch_is_not_in_the_way_of_its_channels() -> None:
    a = _path(("class A", {channel_node("sw", "1")}), ("test x", {"sw"}))
    b = _path(("class B", {"dmm"}), ("test y", {channel_node("sw", "1")}))
    c = _path(("class C", {"sw"}), ("test z", {"dmm"}))
    assert _loop(a) is None
    assert _loop(b, c) is None
    assert _loop(_path(("class D", {"dmm"}), ("test w", set()), whole={1: {"sw"}}), c)
