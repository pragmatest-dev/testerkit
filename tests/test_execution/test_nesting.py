"""The opposite-nesting check over resources: pairs, longer loops, a whole switch, and the
orders that are fine."""

from __future__ import annotations

from testerkit.pytest_plugin import nesting
from testerkit.pytest_plugin.nesting import Level, Nesting, Path


def _path(*levels: tuple[str, set[str]], whole: dict[int, set[str]] | None = None) -> Path:
    whole = whole or {}
    return Path(
        levels=tuple(
            Level(place=place, resources=frozenset(res), whole_switches=frozenset(whole.get(i, ())))
            for i, (place, res) in enumerate(levels)
        )
    )


def _loop(*paths: Path, channels: dict[str, frozenset[str]] | None = None) -> list[str] | None:
    found = Nesting.of(paths, channels or {}).cycle()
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
        ],
        {},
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
    channels = {"sw": frozenset({"sw/1", "sw/2"})}
    holds_switch = _path(("class A", set()), ("test x", {"dmm"}), whole={0: {"sw"}})
    takes_channel_holding_dmm = _path(("class B", {"dmm"}), ("test y", {"sw/2"}))
    assert _loop(holds_switch, takes_channel_holding_dmm, channels=channels)


def test_a_whole_switch_against_a_channel_in_the_other_order_is_a_loop() -> None:
    channels = {"sw": frozenset({"sw/1"})}
    a = _path(("class A", {"dmm"}), ("test x", set()), whole={1: {"sw"}})
    b = _path(("class B", {"sw/1"}), ("test y", {"dmm"}))
    assert _loop(a, b, channels=channels)


def test_taking_what_an_outer_level_already_keeps_never_waits() -> None:
    assert (
        _loop(
            _path(("class A", {"dmm", "psu"}), ("test x", {"psu"})),
            _path(("class A", {"dmm", "psu"}), ("test y", {"dmm"})),
        )
        is None
    )
