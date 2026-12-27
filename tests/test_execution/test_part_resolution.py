"""Part choice for the ``part`` fixture: one input, ``--uut-part-number`` (Y31, Y96, Y66).

* ``--uut-part-number=<pn>`` (+ ``--uut-revision``) — the part file claiming that
  part number, case-insensitive; ``revision:`` in a file serves only that revision.
* The only part file when ``parts/`` holds exactly one.
* Several files and nothing given — an error listing the part numbers.
* ``--part`` was removed and errors naming ``--uut-part-number``.
"""

from __future__ import annotations

import textwrap

import pytest

pytest_plugins = ["pytester"]


_INI = textwrap.dedent(
    """
    [pytest]
    addopts = -p no:testerkit -p testerkit.pytest_plugin
    asyncio_default_fixture_loop_scope = function
    """
)


def _make_part_yaml(
    pytester: pytest.Pytester,
    name: str,
    *,
    part_number: str | None = None,
    revision: str | None = "A",
) -> None:
    """Write a minimal part YAML under ``parts/<name>.yaml``."""
    parts_dir = pytester.path / "parts"
    parts_dir.mkdir(exist_ok=True)
    header = f"name: {name.replace('_', ' ').title()}\n"
    if revision is not None:
        header += f"revision: {revision}\n"
    if part_number is not None:
        header += f"part_number: {part_number}\n"
    (parts_dir / f"{name}.yaml").write_text(
        header
        + textwrap.dedent(
            """
            characteristics:
              v_rail:
                function: dc_voltage
                direction: output
                unit: V
                pin: TP_VOUT
                bands:
                  - nominal: 3.3
            pins:
              TP_VOUT:
                designator: TP1
                net: VOUT_3V3
            """
        )
    )


def _test_reports_part(pytester: pytest.Pytester, expected_id: str) -> None:
    pytester.makepyfile(
        test_pick=textwrap.dedent(
            f"""
            def test_picks(part):
                assert part is not None
                assert part.id == "{expected_id}"
            """
        )
    )


def test_uut_part_number_picks_the_file_that_claims_it(pytester: pytest.Pytester) -> None:
    pytester.makeini(_INI)
    _make_part_yaml(pytester, "alpha", part_number="PN-A")
    _make_part_yaml(pytester, "beta", part_number="PN-B")
    _test_reports_part(pytester, "beta")

    result = pytester.runpytest("-v", "--uut-part-number=pn-b")

    result.assert_outcomes(passed=1)
    assert any(line.startswith("part:  beta   (--uut-part-number)") for line in result.outlines)


def test_the_only_part_file_is_used_and_named_in_the_header(pytester: pytest.Pytester) -> None:
    pytester.makeini(_INI)
    _make_part_yaml(pytester, "alpha")
    _test_reports_part(pytester, "alpha")

    result = pytester.runpytest("-v")

    result.assert_outcomes(passed=1)
    assert any(
        line.startswith("part:  alpha   (the only part definition)") for line in result.outlines
    )


def test_several_part_files_and_no_selector_lists_the_part_numbers(
    pytester: pytest.Pytester,
) -> None:
    pytester.makeini(_INI)
    _make_part_yaml(pytester, "alpha", part_number="PN-A")
    _make_part_yaml(pytester, "beta", part_number="PN-B")
    _test_reports_part(pytester, "alpha")

    result = pytester.runpytest("-v")

    assert result.ret != 0
    combined = "\n".join(result.outlines + result.errlines)
    assert "PN-A, PN-B" in combined
    assert "--uut-part-number" in combined


def test_an_unknown_part_number_is_an_error_not_a_fallback(pytester: pytest.Pytester) -> None:
    pytester.makeini(_INI)
    _make_part_yaml(pytester, "alpha", part_number="PN-A")
    _test_reports_part(pytester, "alpha")

    result = pytester.runpytest("-v", "--uut-part-number=PN-ZZ")

    assert result.ret != 0
    combined = "\n".join(result.outlines + result.errlines)
    assert "PN-ZZ" in combined
    assert "PN-A" in combined


def test_revision_picks_between_files_with_one_part_number(pytester: pytest.Pytester) -> None:
    pytester.makeini(_INI)
    _make_part_yaml(pytester, "widget_a", part_number="PN-W", revision="A")
    _make_part_yaml(pytester, "widget_b", part_number="PN-W", revision="B")
    _test_reports_part(pytester, "widget_b")

    result = pytester.runpytest("-v", "--uut-part-number=PN-W", "--uut-revision=B")

    result.assert_outcomes(passed=1)


def test_a_file_without_revision_serves_every_revision(pytester: pytest.Pytester) -> None:
    pytester.makeini(_INI)
    _make_part_yaml(pytester, "widget", part_number="PN-W", revision=None)
    _make_part_yaml(pytester, "other", part_number="PN-O")
    _test_reports_part(pytester, "widget")

    result = pytester.runpytest("-v", "--uut-part-number=PN-W", "--uut-revision=Z")

    result.assert_outcomes(passed=1)


def test_two_files_claiming_one_part_number_and_revision_is_an_error(
    pytester: pytest.Pytester,
) -> None:
    pytester.makeini(_INI)
    _make_part_yaml(pytester, "widget_one", part_number="PN-W", revision="A")
    _make_part_yaml(pytester, "widget_two", part_number="PN-W", revision="A")
    _test_reports_part(pytester, "widget_one")

    result = pytester.runpytest("-v", "--uut-part-number=PN-W", "--uut-revision=A")

    assert result.ret != 0
    combined = "\n".join(result.outlines + result.errlines)
    assert "widget_one" in combined
    assert "widget_two" in combined


def test_part_number_defaults_to_the_file_name(pytester: pytest.Pytester) -> None:
    pytester.makeini(_INI)
    _make_part_yaml(pytester, "alpha")
    _make_part_yaml(pytester, "beta")
    _test_reports_part(pytester, "beta")

    result = pytester.runpytest("-v", "--uut-part-number=beta")

    result.assert_outcomes(passed=1)


def test_revision_alone_does_not_pick_a_part_of_another_revision(
    pytester: pytest.Pytester,
) -> None:
    pytester.makeini(_INI)
    _make_part_yaml(pytester, "alpha", part_number="PN-A", revision="A")
    _test_reports_part(pytester, "alpha")

    result = pytester.runpytest("-v", "--uut-revision=B")

    assert result.ret != 0
    combined = "\n".join(result.outlines + result.errlines)
    assert "--uut-revision" in combined
    assert "'B'" in combined
    assert "'A'" in combined


def test_revision_alone_matching_the_only_part_file_runs(pytester: pytest.Pytester) -> None:
    pytester.makeini(_INI)
    _make_part_yaml(pytester, "alpha", part_number="PN-A", revision="A")
    _test_reports_part(pytester, "alpha")

    result = pytester.runpytest("-v", "--uut-revision=A")

    result.assert_outcomes(passed=1)


def test_a_variant_inheriting_the_part_number_is_chosen_by_its_revision(
    pytester: pytest.Pytester,
) -> None:
    pytester.makeini(_INI)
    _make_part_yaml(pytester, "family", part_number="PN-F", revision=None)
    (pytester.path / "parts" / "family_b.yaml").write_text(
        "name: Family B\nbase: family\nrevision: B\n"
    )
    _test_reports_part(pytester, "family_b")

    result = pytester.runpytest("-v", "--uut-part-number=PN-F", "--uut-revision=B")

    result.assert_outcomes(passed=1)
