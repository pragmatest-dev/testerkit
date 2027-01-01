"""Test --uut-part-number, --uut-revision, --uut-lot-number pytest options.

Inner pytest runs use our ``TESTERKIT_HOME`` (set in ``conftest.py``)
so they write to the canonical singleton store. Each run is scoped by a unique
``_TESTERKIT_SESSION_ID`` set for the inner run, then read back through the
public ``RunsQuery`` — which resolves the data dir and reads through the daemon
(in-flight overlay + parquet). No parquet globbing, no mtime/serial guessing.
"""

from __future__ import annotations

import time
from uuid import uuid4

import pytest

from testerkit.analysis.runs_query import RunRow, RunsQuery
from testerkit.renamed import OPTIONS
from tests.test_execution.inner_run import run_pytest

pytest_plugins = ["pytester"]


def _run_for_session(session_id: str, *, timeout: float = 15.0) -> RunRow | None:
    """Poll ``RunsQuery`` for the run produced under ``session_id``.

    The runs daemon materializes asynchronously after the inner run ends;
    poll until the run appears (or time out).
    """
    deadline = time.monotonic() + timeout
    q = RunsQuery()
    try:
        while time.monotonic() < deadline:
            runs = q.list_for_session(session_id)
            if runs:
                return runs[0]
            time.sleep(0.2)
    finally:
        q.close()
    return None


@pytest.fixture
def pytester_with_test(pytester):
    """Create a minimal test file and station config."""
    pytester.makefile(
        ".yaml",
        station="""
name: Test Station
instruments: {}
""",
    )
    pytester.mkdir("stations")
    # Move the yaml into stations/
    import shutil

    shutil.move(
        str(pytester.path / "station.yaml"),
        str(pytester.path / "stations" / "station.yaml"),
    )

    pytester.makepyfile("""
def test_dummy(context, measure):
    measure("dummy", 1.0)
""")
    return pytester


def test_uut_options_land_in_parquet(pytester_with_test, monkeypatch):
    """UUT part-number, revision, and lot flow through to the stored run."""
    session_id = str(uuid4())
    serial = f"SN-{uuid4().hex[:8]}"
    monkeypatch.setenv("_TESTERKIT_SESSION_ID", session_id)
    result = run_pytest(
        pytester_with_test,
        f"--uut-serial-number={serial}",
        "--uut-part-number=WIDGET-200",
        "--uut-revision=C",
        "--uut-lot-number=LOT-42",
        "--mock-instruments",
        "-q",
    )
    result.assert_outcomes(passed=1)

    run = _run_for_session(session_id)
    assert run is not None, f"no run materialized for session {session_id}"
    assert run.uut_serial_number == serial
    assert run.uut_part_number == "WIDGET-200"
    assert run.uut_revision == "C"
    assert run.uut_lot_number == "LOT-42"


def test_uut_options_default_to_none(pytester_with_test, monkeypatch):
    """UUT options default to None, and a serial nobody gave stays empty."""
    session_id = str(uuid4())
    monkeypatch.setenv("_TESTERKIT_SESSION_ID", session_id)
    result = run_pytest(
        pytester_with_test,
        "--mock-instruments",
        "-q",
    )
    result.assert_outcomes(passed=1)

    run = _run_for_session(session_id)
    assert run is not None, f"no run materialized for session {session_id}"
    assert not run.uut_serial_number
    assert run.uut_part_number is None
    assert run.uut_revision is None
    assert run.uut_lot_number is None
    assert run.uut_identity_source is None


def test_part_flag_was_removed_and_names_its_replacement(pytester_with_test):
    """``--part`` errors naming ``--uut-part-number``; ``--help`` does not list it."""
    result = run_pytest(pytester_with_test, "--part=anything", "--mock-instruments")

    assert result.ret != 0
    combined = "\n".join(result.outlines + result.errlines)
    assert "--part is now --uut-part-number (the run column name)" in combined

    help_result = run_pytest(pytester_with_test, "--help")
    assert "--part " not in "\n".join(help_result.outlines)
    assert "--part=" not in "\n".join(help_result.outlines)


@pytest.mark.parametrize(("old", "new"), list(OPTIONS.items()))
def test_an_old_option_gives_the_new_one(pytester, old: str, new: str) -> None:
    result = pytester.runpytest(f"{old}=SN1")

    assert result.ret == pytest.ExitCode.USAGE_ERROR
    result.stderr.fnmatch_lines([f"*{old} is now {new}"])


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("TESTERKIT_UUT_SERIAL", "TESTERKIT_UUT_SERIAL_NUMBER"),
        ("TESTERKIT_UUT_SERIAL_SITE_1", "TESTERKIT_UUT_SERIAL_NUMBER_SITE_1"),
        ("TESTERKIT_FIXTURE_SERIAL", "TESTERKIT_FIXTURE_SERIAL_NUMBER"),
        ("TESTERKIT_DAEMON_IDLE_TIMEOUT", "TESTERKIT_SERVICE_IDLE_TIMEOUT_SECONDS"),
    ],
)
def test_an_old_variable_that_is_set_stops_the_run(
    pytester, monkeypatch, old: str, new: str
) -> None:
    monkeypatch.setenv(old, "SN1")

    result = pytester.runpytest()

    assert result.ret == pytest.ExitCode.USAGE_ERROR
    result.stderr.fnmatch_lines([f"*{old} is now {new}*"])


def _add_part(pytester, name: str, part_number: str) -> None:
    (pytester.path / "parts").mkdir(exist_ok=True)
    (pytester.path / "parts" / f"{name}.yaml").write_text(
        f"name: {name}\npart_number: {part_number}\n"
    )


def test_identity_source_is_the_flags_when_it_gave_the_part_number(pytester_with_test, monkeypatch):
    """The part number is recorded in the part file's spelling; source ``config`` under CI."""
    _add_part(pytester_with_test, "widget", "WIDGET-200")
    _add_part(pytester_with_test, "gadget", "GADGET-1")
    session_id = str(uuid4())
    monkeypatch.setenv("_TESTERKIT_SESSION_ID", session_id)
    result = run_pytest(
        pytester_with_test, "--uut-part-number=widget-200", "--mock-instruments", "-q"
    )
    result.assert_outcomes(passed=1)

    run = _run_for_session(session_id)
    assert run is not None, f"no run materialized for session {session_id}"
    assert run.uut_part_number == "WIDGET-200"
    assert run.part_definition == "widget"
    assert run.uut_identity_source == "config"  # the suite runs under CI


def test_identity_source_is_config_when_copied_from_the_only_part_file(
    pytester_with_test, monkeypatch
):
    _add_part(pytester_with_test, "widget", "WIDGET-200")
    session_id = str(uuid4())
    monkeypatch.setenv("_TESTERKIT_SESSION_ID", session_id)
    result = run_pytest(pytester_with_test, "--mock-instruments", "-q")
    result.assert_outcomes(passed=1)

    run = _run_for_session(session_id)
    assert run is not None, f"no run materialized for session {session_id}"
    assert run.uut_part_number == "WIDGET-200"
    assert run.part_definition == "widget"
    assert run.uut_identity_source == "config"


def test_a_part_number_answered_at_a_prompt_is_saved_as_its_answerers(
    pytester_with_test, monkeypatch
):
    _add_part(pytester_with_test, "widget", "WIDGET-200")
    _add_part(pytester_with_test, "gadget", "GADGET-1")
    pytester_with_test.makeconftest("""
from testerkit.prompts import core, set_prompt_handler

def _answer(config):
    core._answered_by_var.set("agent_relayed")  # an agent passes on a person's answer
    return "WIDGET-200"

set_prompt_handler(_answer)
""")
    session_id = str(uuid4())
    monkeypatch.setenv("_TESTERKIT_SESSION_ID", session_id)
    monkeypatch.setenv("CI", "1")  # the answer goes on as an option: it must not read ``config``
    result = run_pytest(pytester_with_test, "--mock-instruments", "-q")
    result.assert_outcomes(passed=1)

    run = _run_for_session(session_id)
    assert run is not None, f"no run materialized for session {session_id}"
    assert run.uut_part_number == "WIDGET-200"
    assert run.uut_identity_source == "agent_relayed"


@pytest.mark.parametrize(
    ("options", "saved"), [((), "LOT-ENV"), (("--uut-lot-number=LOT-42",), "LOT-42")]
)
def test_lot_number_from_the_variable_and_the_option_wins(
    pytester_with_test, monkeypatch, options, saved
):
    monkeypatch.setenv("TESTERKIT_UUT_LOT_NUMBER", "LOT-ENV")
    pytester_with_test.makepyfile("""
        from testerkit.execution._state import get_current_run_scope

        def test_dummy():
            print("lot=", get_current_run_scope().test_run.uut.uut_lot_number)
    """)

    result = run_pytest(
        pytester_with_test,
        f"--uut-serial-number=SN-{uuid4().hex[:8]}",
        "--mock-instruments",
        "-s",
        *options,
    )

    result.stdout.fnmatch_lines([f"*lot= {saved}*"])
