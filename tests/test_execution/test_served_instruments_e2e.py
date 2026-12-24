"""Served instruments end to end: the orchestrator connects and checks a shared instrument
once; each site records the check and stops on a mismatch (Y197); a shared switch is protected
by the process that serves it (Y199).

Pytester subprocess runs: an orchestrator and two sites are three processes, so run these one
at a time. Never ``--data-dir``: runs go to the project data dir and are found again by their
unique serials.
"""

from __future__ import annotations

import textwrap
import uuid
from pathlib import Path

import pytest

from testerkit.analysis.runs_query import RunsQuery
from testerkit.analysis.steps_query import StepsQuery
from testerkit.execution.site_runner import SiteRunner
from testerkit.models.instrument import ServedIdentity
from tests.polling import wait_until
from tests.test_execution.inner_run import run_pytest

pytest_plugins = ["pytester"]

_INI = textwrap.dedent(
    """
    [pytest]
    addopts = -p no:testerkit -p testerkit.pytest_plugin
    asyncio_default_fixture_loop_scope = function
    """
)

_DRIVERS = textwrap.dedent(
    """
    import os
    import time
    from pathlib import Path


    class Dmm:
        manufacturer = "Acme"
        model = "M1"
        serial = "SN-1"

        def __init__(self, resource_name=""):
            self._disconnected = False
            Path(f"connected_{os.getpid()}.txt").write_text(str(time.time()))

        def read(self):
            if self._disconnected:
                raise RuntimeError("the shared instrument was disconnected under a site")
            return 1.0

        def disconnect(self):
            self._disconnected = True
            Path("disconnected.txt").write_text("yes")


    class OtherDmm(Dmm):
        model = "OTHER"


    class VisaIOError(Exception):
        pass


    class StuckDmm:
        # Answers nothing, its disconnect included.

        def __init__(self, resource_name=""):
            pass

        def query(self, command):
            raise VisaIOError("VI_ERROR_TMO")

        def disconnect(self):
            Path("disconnected.txt").write_text("yes")
            raise VisaIOError("VI_ERROR_CONN_LOST")


    class BadCalDate:
        def __init__(self, resource_name=""):
            pass

        @property
        def cal_due(self):
            raise VisaIOError("VI_ERROR_TMO")


    class BadPsu:
        def __init__(self, resource_name=""):
            raise OSError("unreachable")


    class Mux:
        manufacturer = "Acme"
        model = "X1"
        serial = "SN-3"

        def __init__(self, resource_name=""):
            pass

        def _log(self, line):
            with open("mux.log", "a") as handle:
                handle.write(f"{os.getpid()} {line}\\n")

        def close_channels(self, channels):
            self._log(f"close {channels}")

        def open_channels(self, channels):
            self._log(f"open {channels}")

        def open_all(self):
            self._log("open_all")

        def disconnect(self):
            pass
    """
)

_FIXTURE = textwrap.dedent(
    """
    connections:
      vout:
        instrument_role: dmm
        instrument_channel: "1"
        uut_pin: TP1
    sites:
      - name: left
      - name: right
    """
)

_DMM = "  dmm:\n    definition: acme_m1\n    driver: drivers.Dmm\n    resource_name: R1\n"


def _project(
    pytester: pytest.Pytester,
    roles: str,
    test_source: str,
    *,
    fixture: str = _FIXTURE,
    mock_dmm: bool = False,
) -> None:
    pytester.makeini(_INI)
    (pytester.path / "drivers.py").write_text(_DRIVERS)
    (pytester.path / "testerkit.yaml").write_text("name: demo\n")
    (pytester.path / "instruments").mkdir()
    (pytester.path / "instruments" / "acme_m1.yaml").write_text(
        "manufacturer: Acme\nmodel: M1\ntype: dmm\n"
    )
    (pytester.path / "stations").mkdir()
    (pytester.path / "stations" / "bench.yaml").write_text(
        "instruments:\n" + roles + ("    mock: true\n" if mock_dmm else "")
    )
    (pytester.path / "fixtures").mkdir()
    (pytester.path / "fixtures" / "two.yaml").write_text(fixture)
    (pytester.path / "test_x.py").write_text(textwrap.dedent(test_source))


def _run(pytester: pytest.Pytester) -> tuple[pytest.RunResult, str, str]:
    first, second = uuid.uuid4().hex, uuid.uuid4().hex
    result = pytester.runpytest_subprocess(
        "--fixture=two", "--station=bench", f"--uut-serials={first},{second}", "-p", "no:randomly"
    )
    return result, first, second


def _run_here(pytester: pytest.Pytester) -> tuple[pytest.RunResult, str, str]:
    """The same run, for one the orchestrator refuses before it starts a site: it needs no
    process of its own."""
    first, second = uuid.uuid4().hex, uuid.uuid4().hex
    result = run_pytest(
        pytester,
        "--fixture=two",
        "--station=bench",
        f"--uut-serials={first},{second}",
        "-p",
        "no:randomly",
    )
    return result, first, second


def _text(result: pytest.RunResult) -> str:
    return "\n".join(result.outlines + result.errlines)


def _run_id(serial: str) -> str | None:
    with RunsQuery() as rq:
        runs = rq.list_recent(limit=1, serial=serial, include_incomplete=True)
    return str(runs[0].run_id) if runs and runs[0].run_id else None


def test_a_served_mismatch_stops_every_site_before_step_one(pytester: pytest.Pytester) -> None:
    _project(
        pytester,
        _DMM.replace("drivers.Dmm", "drivers.OtherDmm"),
        """
        import os
        from pathlib import Path

        def test_x(dmm):
            Path(f"ran_{os.getpid()}.txt").write_text("x")
        """,
    )
    result, first, second = _run(pytester)
    text = _text(result)
    assert result.ret != 0
    for site in ("[site:0]", "[site:1]"):
        assert any(
            site in line and "is not the one the role declares" in line
            for line in text.splitlines()
        ), text
    assert not list(Path(pytester.path).glob("ran_*.txt"))
    with RunsQuery() as rq:
        assert rq.list_recent(serial=[first, second], include_incomplete=True) == []


def _handed_to_sites(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch, driver: str, phase: str
) -> tuple[pytest.RunResult, list[ServedIdentity]]:
    """Run the orchestrator here with no site started; return what it would hand them."""
    monkeypatch.delenv("TESTERKIT_AUTO_CONFIRM", raising=False)  # production refuses it
    _project(
        pytester,
        _DMM.replace("drivers.Dmm", f"drivers.{driver}"),
        "def test_x(dmm):\n    pass\n",
    )
    (pytester.path / "testerkit.yaml").write_text(
        "name: demo\nphases:\n  production:\n    files_committed: false\n"
        "    required_inputs_recorded: false\n"
    )
    handed: list[ServedIdentity] = []

    def no_sites(runner: SiteRunner, *args: object, **kwargs: object) -> dict:
        handed.extend(runner._shared_identity.values())
        return {}

    monkeypatch.setattr(SiteRunner, "run", no_sites)
    result = run_pytest(
        pytester,
        "--fixture=two",
        "--station=bench",
        f"--uut-serials={uuid.uuid4().hex},{uuid.uuid4().hex}",
        f"--test-phase={phase}",
    )
    return result, handed


@pytest.mark.parametrize(("phase", "unanswered"), [("production", True), ("development", False)])
def test_the_sites_are_told_of_an_unanswered_shared_instrument_by_phase(
    pytester: pytest.Pytester,
    monkeypatch: pytest.MonkeyPatch,
    recwarn: pytest.WarningsRecorder,
    phase: str,
    unanswered: bool,
) -> None:
    result, handed = _handed_to_sites(pytester, monkeypatch, "StuckDmm", phase)

    (identity,) = handed
    assert bool(identity.mismatches) is unanswered
    warned = [str(w.message) for w in recwarn]
    assert any("Failed to cleanup instrument 'dmm' at 'R1'" in text for text in warned), warned
    assert (pytester.path / "disconnected.txt").exists()


def test_a_shared_instrument_whose_cal_due_fails_stops_with_a_message(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    result, handed = _handed_to_sites(pytester, monkeypatch, "BadCalDate", "development")

    assert result.ret == pytest.ExitCode.USAGE_ERROR, _text(result)
    assert "reading `cal_due` from the instrument at 'R1'" in _text(result)
    assert handed == []


def test_the_orchestrator_connects_only_shared_roles_the_selected_tests_take(
    pytester: pytest.Pytester,
) -> None:
    fixture = _FIXTURE.replace(
        "sites:",
        '  vin:\n    instrument_role: psu\n    instrument_channel: "1"\n    uut_pin: TP2\nsites:',
    )
    _project(
        pytester,
        _DMM + "  psu:\n    type: psu\n    driver: drivers.BadPsu\n    resource_name: R2\n",
        """
        def test_x(dmm):
            assert dmm is not None
        """,
        fixture=fixture,
    )
    result, _, _ = _run(pytester)
    text = _text(result)
    assert result.ret == 0, text
    assert "site[0]: PASS" in text and "site[1]: PASS" in text
    assert "Failed to connect shared instrument 'psu'" not in text


def test_a_test_that_takes_instrument_is_refused_when_sites_share_one(
    pytester: pytest.Pytester,
) -> None:
    """`instrument` reaches any instrument at run time, so nothing can be reserved for it:
    the run is refused before any site starts, naming every such test, the shared role and
    the fix."""
    _project(
        pytester,
        _DMM,
        """
        from pathlib import Path

        def test_by_name(instrument):
            Path("ran_by_name.txt").write_text("x")

        def test_all(instruments):
            Path("ran_all.txt").write_text("x")

        def test_fine(dmm):
            Path("ran_fine.txt").write_text("x")
        """,
    )
    result, first, second = _run_here(pytester)
    text = _text(result)
    assert result.ret == 4, text  # a usage error: the run did not start
    assert "the sites share the instruments dmm" in text, text
    assert "test_x.py::test_by_name  (takes `instrument`)" in text, text
    assert "test_x.py::test_all  (takes `instruments`)" in text, text
    assert "test_fine" not in text.split("Fix:")[0].split("take `instrument`")[-1], text
    assert "take the instruments the test uses by name" in text, text
    # Nothing started: no site ran a test, the server connected nothing, no run was recorded.
    assert not list(Path(pytester.path).glob("ran_*.txt"))
    assert not list(Path(pytester.path).glob("connected_*.txt"))
    with RunsQuery() as rq:
        assert rq.list_recent(serial=[first, second], include_incomplete=True) == []


def test_a_single_site_run_may_take_instrument(pytester: pytest.Pytester) -> None:
    """Nothing is shared with one site, so the refusal does not apply."""
    _project(
        pytester,
        _DMM,
        """
        def test_x(instrument):
            assert instrument("dmm").read() == 1.0
        """,
        fixture=_FIXTURE.replace("sites:\n  - name: left\n  - name: right\n", ""),
    )
    result = run_pytest(
        pytester, "--fixture=two", "--station=bench", f"--uut-serial={uuid.uuid4().hex}"
    )
    assert result.ret == 0, _text(result)


def test_getfixturevalue_of_an_unreserved_shared_role_fails_at_once(
    pytester: pytest.Pytester,
) -> None:
    """A role asked for while the test runs was not reserved for it: it fails with the advice."""
    _project(
        pytester,
        _DMM,
        """
        from pathlib import Path

        def test_first(request):
            request.getfixturevalue("dmm")

        def test_second():
            Path("ran_second.txt").write_text("x")
        """,
    )
    result, first, _ = _run(pytester)
    text = _text(result)
    assert result.ret != 0
    for site in ("[site:0]", "[site:1]"):
        assert any(
            site in line and "this test did not take it" in line for line in text.splitlines()
        ), text
    assert "add `dmm` to the test's arguments" in text, text
    run_id = wait_until(lambda: _run_id(first), timeout=30.0, what=f"a run for serial {first}")
    with StepsQuery() as sq:
        rows = {r.step_name or "": r for r in sq.list_for_run(str(run_id), include_incomplete=True)}
    failed = next(r for name, r in rows.items() if name.endswith("test_first"))
    assert failed.outcome == "errored"
    assert (Path(pytester.path) / "ran_second.txt").exists()  # the run went on


def test_one_site_finishing_does_not_disconnect_the_instrument_another_site_uses(
    pytester: pytest.Pytester,
) -> None:
    _project(
        pytester,
        _DMM,
        """
        import os
        import time
        from pathlib import Path

        if os.environ.get("_TESTERKIT_SITE_INDEX") == "1":
            # Collection runs before the step reserves the instrument: site 0 runs and
            # finishes (disconnecting its connection) while site 1 is still collecting.
            # Site 0's conftest writes the file once its session, fixtures included, is over.
            deadline = time.monotonic() + 60
            while not Path("site0_finished.txt").exists() and time.monotonic() < deadline:
                time.sleep(0.05)
            assert Path("site0_finished.txt").exists(), "site 0 never finished"

        def test_x(dmm):
            assert dmm.read() == 1.0
        """,
    )
    (pytester.path / "conftest.py").write_text(
        textwrap.dedent(
            """
            import os
            from pathlib import Path

            import pytest


            @pytest.hookimpl(wrapper=True)
            def pytest_sessionfinish(session, exitstatus):
                yield
                if os.environ.get("_TESTERKIT_SITE_INDEX") == "0":
                    Path("site0_finished.txt").write_text("x")
            """
        )
    )
    result, _, _ = _run(pytester)
    text = _text(result)
    assert result.ret == 0, text
    assert "site[0]: PASS" in text and "site[1]: PASS" in text


def test_sites_route_through_a_served_switch_holding_its_channel_files(
    pytester: pytest.Pytester,
) -> None:
    resource = f"FAKE::{uuid.uuid4().hex}::INSTR"
    fixture = textwrap.dedent(
        """
        connections:
          vout:
            instrument_role: dmm
            instrument_channel: "1"
            uut_pin: TP1
            route: {switch_role: mux, channels: ["101"]}
        sites:
          - name: left
          - name: right
            connections:
              vout:
                route: {switch_role: mux, channels: ["102"]}
        """
    )
    _project(
        pytester,
        "  dmm:\n    type: dmm\n    mock: true\n"
        f"  mux:\n    type: switch\n    driver: drivers.Mux\n    resource_name: {resource}\n",
        f"""
        import os
        import pytest
        from pathlib import Path
        from testerkit.instruments.locks import owned_keys

        @pytest.mark.testerkit_connections(["vout"])
        def test_x(context, routes):
            for _ in context.connections:
                with routes.for_pin("TP1"):
                    assert len(owned_keys("{resource}#ch#")) >= 1
                    Path(f"closed_{{os.getpid()}}.txt").write_text("x")
        """,
        fixture=fixture,
    )
    result, _, _ = _run(pytester)
    text = _text(result)
    assert result.ret == 0, text
    assert len(list(Path(pytester.path).glob("closed_*.txt"))) == 2
    lines = (Path(pytester.path) / "mux.log").read_text().splitlines()
    assert len({line.split()[0] for line in lines}) == 1  # one process talks to the switch
    body = "\n".join(lines)
    for channel in ("101", "102"):
        assert f"close ['{channel}']" in body and f"open ['{channel}']" in body


def test_a_second_test_on_a_shared_instrument_runs_in_each_site(pytester: pytest.Pytester) -> None:
    # The driver has no ``reset_mock_state``: setup of the second test asks for it with
    # ``hasattr``, which must see False, not an error.
    _project(
        pytester,
        _DMM,
        """
        def test_one(dmm):
            assert dmm.read() == 1.0

        def test_two(dmm):
            assert dmm.read() == 1.0
        """,
    )
    result, _, _ = _run(pytester)
    text = _text(result)
    assert result.ret == 0, text
    assert "site[0]: PASS" in text and "site[1]: PASS" in text
