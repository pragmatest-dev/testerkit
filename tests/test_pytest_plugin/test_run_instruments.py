"""The run's instruments, connected and checked before step 1 (Y198, Y218 (1)-(7), (42), (43)).

Pytester subprocess runs write to the project data dir; each run is found again by a unique
``--uut-serial-number`` and read back through ``RunsQuery`` / ``EventStore``.
"""

from __future__ import annotations

import textwrap
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from testerkit.analysis.runs_query import RunsQuery
from testerkit.analysis.steps_query import StepsQuery
from testerkit.data.event_store import EventStore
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
    from pathlib import Path


    class Dmm:
        manufacturer = "Acme"
        model = "M1"
        serial = "SN-1"

        def __init__(self, resource_name=""):
            Path("connected_dmm.txt").write_text("yes")

        def disconnect(self):
            Path("disconnected_dmm.txt").write_text("yes")


    class OtherDmm(Dmm):
        model = "OTHER"


    class Psu:
        manufacturer = "Acme"
        model = "P1"
        serial = "SN-2"

        def __init__(self, resource_name=""):
            Path("connected_psu.txt").write_text("yes")

        def disconnect(self):
            pass


    class OtherPsu(Psu):
        model = "OTHER"


    class BadPsu:
        def __init__(self, resource_name=""):
            raise OSError("no route to host")


    class Mux:
        manufacturer = "Acme"
        model = "X1"
        serial = "SN-3"

        def __init__(self, resource_name=""):
            Path("connected_mux.txt").write_text("yes")

        def close_channels(self, channels):
            pass

        def open_channels(self, channels):
            pass

        def open_all(self):
            pass

        def disconnect(self):
            pass
    """
)

_DEFINITIONS = {
    "acme_m1": "manufacturer: Acme\nmodel: M1\ntype: dmm\n",
    "acme_p1": "manufacturer: Acme\nmodel: P1\ntype: psu\n",
}

_DMM = "dmm:\n    definition: acme_m1\n    driver: drivers.Dmm\n    resource_name: R1\n"
_PSU = "psu:\n    definition: acme_p1\n    driver: drivers.Psu\n    resource_name: R2\n"


def _role(text: str, **replace: str) -> str:
    for old, new in replace.items():
        text = text.replace(old, new)
    return "  " + text


def _project(
    pytester: pytest.Pytester,
    roles: list[str],
    tests: str,
    *,
    project_yaml: str = "name: demo\n",
    extra: dict[str, str] | None = None,
) -> None:
    """Write a project with a ``bench`` station holding *roles* and one test file."""
    pytester.makeini(_INI)
    (pytester.path / "drivers.py").write_text(_DRIVERS)
    (pytester.path / "testerkit.yaml").write_text(project_yaml)
    (pytester.path / "instruments").mkdir()
    for name, text in _DEFINITIONS.items():
        (pytester.path / "instruments" / f"{name}.yaml").write_text(text)
    (pytester.path / "stations").mkdir()
    (pytester.path / "stations" / "bench.yaml").write_text("instruments:\n" + "".join(roles))
    (pytester.path / "test_x.py").write_text(textwrap.dedent(tests))
    for relative, text in (extra or {}).items():
        target = pytester.path / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)


def _run(
    pytester: pytest.Pytester, *args: str, crashes: bool = False
) -> tuple[pytest.RunResult, str]:
    serial = uuid.uuid4().hex
    result = run_pytest(
        pytester,
        "--station-definition=bench",
        f"--uut-serial-number={serial}",
        *args,
        crashes=crashes,
    )
    return result, serial


def _text(result: pytest.RunResult) -> str:
    return "\n".join(result.outlines + result.errlines)


def _run_id(serial: str, *, timeout: float = 30.0) -> UUID:
    def find() -> UUID | None:
        with RunsQuery() as rq:
            runs = rq.list_recent(limit=1, serial=serial, include_incomplete=True)
        return UUID(str(runs[0].run_id)) if runs and runs[0].run_id else None

    return wait_until(find, timeout=timeout, what=f"a run for serial {serial}")


def _no_run(serial: str) -> bool:
    with RunsQuery() as rq:
        return rq.list_recent(limit=1, serial=serial, include_incomplete=True) == []


def _connected_events(serial: str) -> dict[str, list[bool]]:
    events = EventStore.get_shared().events(
        run_id=_run_id(serial), event_type="instrument.connected"
    )
    by_role: dict[str, list[bool]] = {}
    for event in events:
        by_role.setdefault(event["role"], []).append(bool(event["connected"]))
    return by_role


def test_a_mismatch_on_a_role_a_later_test_takes_stops_before_step_1(
    pytester: pytest.Pytester,
) -> None:
    _project(
        pytester,
        [_role(_DMM, **{"drivers.Dmm": "drivers.OtherDmm"})],
        """
        from pathlib import Path

        def test_first():
            Path("ran_first.txt").write_text("x")

        def test_second(dmm):
            Path("ran_second.txt").write_text("x")
        """,
    )
    result, serial = _run(pytester)
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    assert "is not the one the role declares" in _text(result)
    assert not (pytester.path / "ran_first.txt").exists()
    assert _no_run(serial)


def test_a_k_narrowed_run_connects_only_its_tests_roles(pytester: pytest.Pytester) -> None:
    _project(
        pytester,
        [_role(_DMM), _role(_PSU, **{"drivers.Psu": "drivers.BadPsu"})],
        """
        def test_uses_dmm(dmm):
            assert dmm is not None

        def test_uses_psu(psu):
            assert psu is not None
        """,
    )
    result, serial = _run(pytester, "-k", "test_uses_dmm")
    result.assert_outcomes(passed=1)
    events = _connected_events(serial)
    assert True in events["dmm"]
    assert events["psu"] == [False]


def test_a_test_taking_instruments_connects_every_role(pytester: pytest.Pytester) -> None:
    _project(
        pytester,
        [_role(_DMM), _role(_PSU)],
        """
        def test_x(instruments):
            assert set(instruments) == {"dmm", "psu"}
        """,
    )
    result, _ = _run(pytester)
    result.assert_outcomes(passed=1)
    assert (pytester.path / "connected_dmm.txt").exists()
    assert (pytester.path / "connected_psu.txt").exists()


_FIXTURE_ROUTED = textwrap.dedent(
    """
    connections:
      vout:
        instrument_role: dmm
        instrument_channel: "1"
        uut_pin: TP1
        route: {switch_role: mux, channels: ["101"]}
    """
)
_MUX = "mux:\n    type: switch\n    driver: drivers.Mux\n    resource_name: R3\n"


def test_a_steps_connection_names_its_instrument_and_switch(pytester: pytest.Pytester) -> None:
    _project(
        pytester,
        [_role(_DMM), _role(_MUX)],
        """
        import pytest

        @pytest.mark.testerkit_connections(["vout"])
        def test_x(context):
            for _ in context.connections:
                pass
        """,
        extra={"fixtures/fx.yaml": _FIXTURE_ROUTED},
    )
    result, serial = _run(pytester, "--fixture-definition=fx")
    result.assert_outcomes(passed=1)
    # Connected up front (the run's first connect events say so), not when the step asked.
    events = _connected_events(serial)
    assert events["dmm"][0] is True
    assert events["mux"][0] is True


_MOCKS_SEQUENCE = {
    "sequences/seq.yaml": textwrap.dedent(
        """
        steps:
          - name: x
            test: test_x.py::test_x
            mocks:
              - {target: "psu.disconnect", return_value: 1.0}
        """
    )
}


def test_a_mocks_entry_target_role_is_in_the_up_front_set(pytester: pytest.Pytester) -> None:
    _project(
        pytester,
        [_role(_DMM), _role(_PSU)],
        """
        def test_x(dmm):
            assert dmm is not None
        """,
        extra=_MOCKS_SEQUENCE,
    )
    result, serial = _run(pytester, "--sequence=seq")
    result.assert_outcomes(passed=1)
    events = _connected_events(serial)
    assert events["dmm"][0] is True
    assert events["psu"][0] is True


def test_a_mocks_entry_target_role_that_cannot_connect_stops_before_the_run_opens(
    pytester: pytest.Pytester,
) -> None:
    _project(
        pytester,
        [_role(_DMM), _role(_PSU, **{"drivers.Psu": "drivers.BadPsu"})],
        """
        def test_x(dmm):
            assert dmm is not None
        """,
        extra=_MOCKS_SEQUENCE,
    )
    result, serial = _run(pytester, "--sequence=seq")
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    assert _no_run(serial)


def test_a_fixture_own_role_is_in_the_up_front_set(pytester: pytest.Pytester) -> None:
    _project(
        pytester,
        [_role(_DMM)],
        """
        from pathlib import Path

        def test_x(jig):
            Path("ran.txt").write_text("x")
        """,
        extra={
            "fixtures/fx.yaml": textwrap.dedent(
                """
                instruments:
                  jig:
                    definition: acme_p1
                    driver: drivers.OtherPsu
                    resource_name: R9
                connections: {}
                """
            )
        },
    )
    result, serial = _run(pytester, "--fixture-definition=fx")
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    assert "is not the one the role declares" in _text(result)
    assert not (pytester.path / "ran.txt").exists()
    assert _no_run(serial)


def test_a_role_a_user_fixture_takes_is_up_front(pytester: pytest.Pytester) -> None:
    _project(
        pytester,
        [_role(_DMM), _role(_PSU, **{"drivers.Psu": "drivers.OtherPsu"})],
        """
        from pathlib import Path

        def test_first():
            Path("ran_first.txt").write_text("x")

        def test_x(supply):
            Path("ran.txt").write_text("x")
        """,
        extra={
            "conftest.py": textwrap.dedent(
                """
                import pytest

                @pytest.fixture
                def supply(psu):
                    return psu
                """
            )
        },
    )
    result, serial = _run(pytester)
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    assert "is not the one the role declares" in _text(result)
    assert not (pytester.path / "ran_first.txt").exists()
    assert _no_run(serial)


def test_pins_alone_does_not_take_every_role(pytester: pytest.Pytester) -> None:
    _project(
        pytester,
        [_role(_DMM), _role(_PSU, **{"drivers.Psu": "drivers.BadPsu"})],
        """
        def test_x(pins):
            assert pins["TP1"] is not None
        """,
        extra={
            "fixtures/fx.yaml": textwrap.dedent(
                """
                connections:
                  vout:
                    instrument_role: dmm
                    instrument_channel: "1"
                    uut_pin: TP1
                """
            )
        },
    )
    result, _ = _run(pytester, "--fixture-definition=fx")
    result.assert_outcomes(passed=1)
    assert (pytester.path / "connected_dmm.txt").exists()
    assert not (pytester.path / "connected_psu.txt").exists()


def test_taking_one_role_does_not_take_the_others(pytester: pytest.Pytester) -> None:
    _project(
        pytester,
        [_role(_DMM), _role(_PSU, **{"drivers.Psu": "drivers.BadPsu"})],
        """
        def test_x(dmm):
            assert dmm is not None
        """,
    )
    result, _ = _run(pytester)
    result.assert_outcomes(passed=1)


def test_an_up_front_role_that_cannot_connect_stops_before_the_run_opens(
    pytester: pytest.Pytester,
) -> None:
    _project(
        pytester,
        [_role(_DMM, R1="TCPIP::10.0.0.9::INSTR", **{"drivers.Dmm": "drivers.BadPsu"})],
        """
        def test_x(dmm):
            pass
        """,
    )
    result, serial = _run(pytester)
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    text = _text(result)
    assert "instruments.dmm" in text
    assert "TCPIP::10.0.0.9::INSTR" in text
    assert "no route to host" in text
    assert _no_run(serial)


def test_up_front_roles_are_connected_true_on_the_run(pytester: pytest.Pytester) -> None:
    _project(
        pytester,
        [_role(_DMM), _role(_PSU)],
        """
        def test_x(dmm):
            assert dmm is not None
        """,
    )
    result, serial = _run(pytester)
    result.assert_outcomes(passed=1)
    events = _connected_events(serial)
    assert True in events["dmm"]
    assert events["psu"] == [False]


def test_a_lookup_by_name_mismatch_errors_that_step_and_stops_the_run(
    pytester: pytest.Pytester,
) -> None:
    _project(
        pytester,
        [_role(_DMM, **{"drivers.Dmm": "drivers.OtherDmm"})],
        """
        def test_first(instrument):
            instrument("dmm")

        def test_second():
            pass
        """,
    )
    result, serial = _run(pytester, "-p", "no:randomly")
    run_id = _run_id(serial)
    with StepsQuery() as sq:
        rows: list[Any] = wait_until(
            lambda: (
                found
                if len(found := sq.list_for_run(str(run_id), include_incomplete=True)) >= 2
                else None
            ),
            timeout=30.0,
            what="both steps of the run",
        )
    by_name = {row.step_name: row for row in rows}
    first = next(row for name, row in by_name.items() if name.endswith("test_first"))
    second = next(row for name, row in by_name.items() if name.endswith("test_second"))
    assert first.outcome == "errored"
    assert "is not the one the role declares" in (first.message or "")
    assert second.outcome is None
    ended = EventStore.get_shared().events(run_id=run_id, event_type="run.ended")
    # The run message is the mismatch text, and the step's message is the same text (Y218 (74)).
    assert len(ended) == 1 and ended[0]["message"]
    assert "is not the one the role declares" in ended[0]["message"]
    assert first.message == ended[0]["message"]
    assert result.ret != 0


# The text of a role whose driver cannot connect, as the step and the run record it (Y218 (72)).
_CONNECT_FAILED = (
    "{station}: instruments.psu: instrument at R2 could not connect: no route to host\n"
    "  Fix: check the address, the cabling and that the instrument is on, "
    "or run with --mock-instruments"
)


def test_a_connect_failure_is_still_a_config_error_a_step_can_catch(
    pytester: pytest.Pytester,
) -> None:
    _project(
        pytester,
        [_role(_PSU, **{"drivers.Psu": "drivers.BadPsu"})],
        """
        import pytest
        from testerkit.config_errors import ConfigError

        def test_first(instrument):
            with pytest.raises(ConfigError, match="could not connect"):
                instrument("psu")
        """,
    )
    result, _ = _run(pytester, "-p", "no:randomly")
    result.assert_outcomes(passed=1)


def test_a_test_that_looks_a_shared_role_up_by_name_is_refused_before_any_site_starts(
    pytester: pytest.Pytester,
) -> None:
    """Two sites share the psu, and a test reaches roles by name while it runs: nothing can be
    reserved for it in advance, so the run stops before any site starts and connects nothing."""
    _project(
        pytester,
        [_role(_PSU, **{"drivers.Psu": "drivers.BadPsu"})],
        f"""
        import os

        def test_first(instrument):
            with open("{pytester.path}/ran_" + os.environ["_TESTERKIT_SITE_INDEX"], "w") as out:
                out.write("x")
        """,
        extra={
            "fixtures/two.yaml": "sites:\n"
            + "".join(
                "  - connections:\n      vin: {uut_pin: TP1, instrument_role: psu,"
                " instrument_channel: CH1}\n"
                for _ in range(2)
            )
        },
    )
    result = run_pytest(
        pytester, "--station-definition=bench", "--fixture-definition=two", "-p", "no:randomly"
    )
    assert result.ret == 4
    text = result.stdout.str()
    assert "the sites share the instruments psu" in text
    assert "::test_first  (takes `instrument`)" in text
    assert not list(pytester.path.glob("ran_*"))  # no site started


def test_a_lookup_by_name_that_cannot_connect_errors_that_step_and_stops_the_run(
    pytester: pytest.Pytester,
) -> None:
    _project(
        pytester,
        [_role(_PSU, **{"drivers.Psu": "drivers.BadPsu"})],
        """
        def test_first(instrument):
            instrument("psu")

        def test_second():
            pass
        """,
    )
    result, serial = _run(pytester, "-p", "no:randomly")
    run_id = _run_id(serial)
    with StepsQuery() as sq:
        rows: list[Any] = wait_until(
            lambda: (
                found
                if len(found := sq.list_for_run(str(run_id), include_incomplete=True)) >= 2
                else None
            ),
            timeout=30.0,
            what="both steps of the run",
        )
    by_name = {row.step_name: row for row in rows}
    first = next(row for name, row in by_name.items() if name.endswith("test_first"))
    second = next(row for name, row in by_name.items() if name.endswith("test_second"))
    assert first.outcome == "errored"
    assert second.outcome is None
    ended = EventStore.get_shared().events(run_id=run_id, event_type="run.ended")
    assert len(ended) == 1
    assert first.message == ended[0]["message"]
    assert ended[0]["message"] == _CONNECT_FAILED.format(
        station=pytester.path / "stations" / "bench.yaml"
    )
    assert result.ret != 0


_STATION_NO_DRIVER = "dmm:\n    definition: no_driver\n    resource_name: R1\n"


def test_a_role_with_no_driver_and_no_resource_stops_the_run_naming_file_and_role(
    pytester: pytest.Pytester,
) -> None:
    _project(
        pytester,
        ["  dmm:\n    definition: acme_m1\n"],
        """
        def test_x(dmm):
            pass
        """,
    )
    result, serial = _run(pytester)
    text = _text(result)
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    assert "bench.yaml" in text
    assert "instruments.dmm" in text
    assert "has no driver and no resource_name" in text
    assert "set `resource_name:` or `driver:`" in text
    assert _no_run(serial)


def test_an_inherited_role_error_names_the_base_file(pytester: pytest.Pytester) -> None:
    _project(
        pytester,
        ["  dmm:\n    definition: acme_m1\n"],
        """
        def test_x(dmm):
            pass
        """,
        extra={"stations/bench_a.yaml": "base: bench\nhostname: nowhere.example\n"},
    )
    result = run_pytest(
        pytester, "--station-definition=bench_a", f"--uut-serial-number={uuid.uuid4().hex}"
    )
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    text = _text(result)
    assert "bench.yaml" in text and "bench_a.yaml" not in text  # the base declares the role
    assert "instruments.dmm" in text
    assert "has no driver and no resource_name" in text


def test_a_fixture_role_error_names_the_fixture_file(pytester: pytest.Pytester) -> None:
    _project(
        pytester,
        [_role(_DMM)],
        """
        def test_x(jig):
            pass
        """,
        extra={
            "fixtures/fx.yaml": textwrap.dedent(
                """
                instruments:
                  jig:
                    type: psu
                connections: {}
                """
            )
        },
    )
    result, _ = _run(pytester, "--fixture-definition=fx")
    text = _text(result)
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    assert "fx.yaml" in text and "instruments.jig" in text


def test_a_typo_driver_path_stops_the_run(pytester: pytest.Pytester) -> None:
    _project(
        pytester,
        [_role(_DMM, **{"drivers.Dmm": "nosuch.Mod.Cls"})],
        """
        def test_x(dmm):
            pass
        """,
    )
    result, serial = _run(pytester)
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    assert "driver 'nosuch.Mod.Cls' could not be loaded" in _text(result)
    assert _no_run(serial)


def test_a_definitions_driver_that_does_not_import_stops_the_run(
    pytester: pytest.Pytester,
) -> None:
    _project(
        pytester,
        ["  dmm:\n    definition: acme_dd\n    resource_name: R1\n"],
        """
        def test_x(dmm):
            pass
        """,
        extra={
            "instruments/acme_dd.yaml": (
                "manufacturer: Acme\nmodel: M1\ntype: dmm\ndriver: nosuch.Mod.Cls\n"
            )
        },
    )
    result, serial = _run(pytester)
    text = _text(result)
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    assert "driver 'nosuch.Mod.Cls' could not be loaded" in text
    assert "No module named" in text  # the real import error, not only the path
    assert _no_run(serial)  # not a silent fall-through to a raw VISA open


def test_a_failure_that_is_not_a_config_error_still_disconnects_what_connected(
    pytester: pytest.Pytester,
) -> None:
    _project(
        pytester,
        [_role(_DMM)],
        """
        def test_x(dmm):
            pass
        """,
        extra={
            "conftest.py": textwrap.dedent(
                """
                import testerkit.pytest_plugin.run_instruments as run_instruments

                def boom(*args, **kwargs):
                    raise OSError("disk full")

                run_instruments._judge_calibration = boom
                """
            )
        },
    )
    result, _ = _run(pytester, crashes=True)
    assert "disk full" in _text(result)
    assert (pytester.path / "disconnected_dmm.txt").exists()


def test_one_station_mock_is_named_alongside_a_real_role(pytester: pytest.Pytester) -> None:
    from click.testing import CliRunner

    from testerkit.cli import main
    from testerkit.data.run_store import RunStore
    from testerkit.reports.core import generate_report, load_run_data
    from testerkit.ui.shared.services import get_run_mocked_roles

    _project(
        pytester,
        [_role(_DMM) + "    mock: true\n", _role(_PSU)],
        """
        def test_x(dmm, psu):
            assert dmm is not None and psu is not None
        """,
    )
    result, serial = _run(pytester)
    result.assert_outcomes(passed=1)
    result.stdout.fnmatch_lines(["mock instruments:  dmm   (*)"])

    run_id = str(_run_id(serial))
    # The run can appear in the index before its instrument rows do.
    with RunStore() as store:
        wait_until(
            lambda: len(store.get_instruments(run_id)) == 2,
            timeout=30.0,
            what="both instruments in the run index",
        )
    shown = CliRunner().invoke(main, ["show", run_id])
    assert shown.exit_code == 0, shown.output
    assert "  Mock instruments: dmm" in shown.output.splitlines()
    report = generate_report(load_run_data(run_id), pytester.path / "report.html")
    html = report.read_text(encoding="utf-8")
    assert "dmm (mock)" in html
    assert "psu (mock)" not in html
    assert get_run_mocked_roles([run_id]) == {run_id: ("dmm",)}


def test_a_mocked_role_with_neither_is_not_an_error(pytester: pytest.Pytester) -> None:
    _project(
        pytester,
        ["  dmm:\n    type: dmm\n    mock: true\n"],
        """
        def test_x(dmm):
            assert dmm is not None
        """,
    )
    result, _ = _run(pytester)
    result.assert_outcomes(passed=1)


_PAST = (datetime.now(UTC) - timedelta(days=10)).date().isoformat()
_REQUIRED = "name: demo\nphases:\n  development:\n    require_calibration: true\n"


def _asset(serial: str, model: str, due: str) -> str:
    return f"instrument: {model}\nserial_number: {serial}\ncal_due: {due}\n"


def test_an_out_of_calibration_role_no_selected_test_takes_does_not_block(
    pytester: pytest.Pytester,
) -> None:
    future = (datetime.now(UTC) + timedelta(days=200)).date().isoformat()
    _project(
        pytester,
        [_role(_DMM), _role(_PSU)],
        """
        def test_x(dmm):
            assert dmm is not None
        """,
        project_yaml=_REQUIRED,
        extra={
            "assets/dmm_sn1.yaml": _asset("SN-1", "acme_m1", future),
            "assets/psu_sn2.yaml": _asset("SN-2", "acme_p1", _PAST),
        },
    )
    result, _ = _run(pytester)
    result.assert_outcomes(passed=1)


def test_an_out_of_calibration_role_the_run_takes_stops_before_the_run_opens(
    pytester: pytest.Pytester,
) -> None:
    future = (datetime.now(UTC) + timedelta(days=200)).date().isoformat()
    _project(
        pytester,
        [_role(_DMM), _role(_PSU)],
        """
        def test_x(dmm, psu):
            assert dmm is not None
        """,
        project_yaml=_REQUIRED,
        extra={
            "assets/dmm_sn1.yaml": _asset("SN-1", "acme_m1", future),
            "assets/psu_sn2.yaml": _asset("SN-2", "acme_p1", _PAST),
        },
    )
    result, serial = _run(pytester)
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    assert "psu" in _text(result)
    assert _no_run(serial)


def test_collect_only_connects_nothing(pytester: pytest.Pytester) -> None:
    _project(
        pytester,
        [_role(_DMM)],
        """
        def test_x(dmm):
            pass
        """,
    )
    result, _ = _run(pytester, "--collect-only")
    assert result.ret == 0
    assert not (Path(pytester.path) / "connected_dmm.txt").exists()
