"""Class-method disambiguation in a profile's ``steps:`` keys on a plain run.

Two classes in one file can share a method name (``test_rail``). The key ``Class/method``
names one of them; a bare method name applies to every test of that name; a node id
applies to exactly one collected test.
"""

from __future__ import annotations

from testerkit.execution.profile_steps import discovered_entry, discovered_skip
from testerkit.models.project import ProfileConfig


def _profile(steps: dict) -> ProfileConfig:
    return ProfileConfig.model_validate({"steps": steps})


class TestQualifiedClassMethodKeying:
    def test_two_classes_same_method_resolve_distinctly(self) -> None:
        profile = _profile(
            {
                "TestA/test_rail": {"characteristics": ["char_a"]},
                "TestB/test_rail": {"characteristics": ["char_b"]},
            }
        )
        a = discovered_entry(profile, "TestA", "test_rail", "t.py::TestA::test_rail")
        b = discovered_entry(profile, "TestB", "test_rail", "t.py::TestB::test_rail")
        assert a.characteristics == ["char_a"]
        assert b.characteristics == ["char_b"]

    def test_bare_name_matches_a_module_level_test(self) -> None:
        profile = _profile({"test_rail": {"characteristics": ["bare_match"]}})
        entry = discovered_entry(profile, None, "test_rail", "t.py::test_rail")
        assert entry.characteristics == ["bare_match"]

    def test_class_key_does_not_match_a_module_level_test(self) -> None:
        profile = _profile({"Nonexistent/test_rail": {"characteristics": ["no_match"]}})
        entry = discovered_entry(profile, None, "test_rail", "t.py::test_rail")
        assert entry.characteristics == []

    def test_node_id_key_applies_over_the_name_key(self) -> None:
        profile = _profile(
            {
                "TestA/test_rail": {"characteristics": ["by_name"]},
                "t.py::TestA::test_rail": {"characteristics": ["by_node"]},
            }
        )
        entry = discovered_entry(profile, "TestA", "test_rail", "t.py::TestA::test_rail")
        assert entry.characteristics == ["by_node"]

    def test_no_profile_returns_an_empty_entry_and_no_skip(self) -> None:
        entry = discovered_entry(None, None, "test_rail", "t.py::test_rail")
        assert entry.characteristics == []
        assert discovered_skip(None, None, "test_rail", "t.py::test_rail", "p") is None

    def test_a_stated_skip_names_the_profile(self) -> None:
        profile = _profile({"test_rail": {"skip": "no rig"}})
        skip = discovered_skip(profile, None, "test_rail", "t.py::test_rail", "bench")
        assert skip is not None
        assert skip.skips
        assert skip.text == "skipped by profile bench: no rig"
