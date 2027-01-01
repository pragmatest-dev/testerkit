"""Only ``routes`` closes a route (Y412): a connection's instrument and a saved reading are
refused while the route is not closed. One inner run holds the cases, on real and on mocked
instruments."""

from __future__ import annotations

import textwrap

import pytest

from tests.test_execution.inner_run import run_inner

pytest_plugins = ["pytester"]

DRIVERS = """
    LOG = []


    class Meter:
        range = 10

        def __init__(self, resource=None, **kwargs): ...
        def disconnect(self): ...
        def measure_dc_voltage(self):
            LOG.append("measure")
            return 3.3

        @property
        def reading(self):
            LOG.append("reading")
            return 3.3


    class Switch:
        def __init__(self, resource=None, **kwargs): ...
        def disconnect(self): ...
        def close_channels(self, channels):
            LOG.append(f"close {channels}")

        def open_channels(self, channels):
            LOG.append(f"open {channels}")

        def open_all(self):
            LOG.append("open_all")

        def write(self, command):
            LOG.append(command)
"""

TESTS = """
    import warnings

    import pytest

    from routes_drivers import LOG
    from testerkit.config_errors import ConfigWarning
    from testerkit.instruments.route_manager import RouteNotClosedError

    LIMIT = {"high": 5.0, "unit": "V"}


    def test_call_is_refused_before_it_reaches_the_instrument(pins):
        vout = pins["VOUT"]
        LOG.clear()
        with pytest.raises(RouteNotClosedError) as error:
            vout.instrument.measure_dc_voltage()
        with pytest.raises(RouteNotClosedError):
            vout.instrument.reading
        with pytest.raises(RouteNotClosedError):
            vout.instrument.range = 1
        assert LOG == []
        text = str(error.value)
        assert "route to VOUT is not closed" in text
        assert "connection `vout` in fixtures/board.yaml" in text
        assert 'with routes.for_pin("VOUT"):' in text
        off = "switch it off first with the instrument itself (`dmm`). Then"
        assert off in text
        assert text.index(off) < text.index('with routes.for_pin("VOUT"):')


    def test_explicit_route(pins, routes, verify):
        vout = pins["VOUT"]
        kept = vout.instrument.measure_dc_voltage  # looked up first, called later
        LOG.clear()
        with routes.for_pin("VOUT"):
            verify("v_out", kept(), LIMIT, connection=vout)
            assert vout.instrument.reading == 3.3
        assert LOG == ["close ['101']", "measure", "reading", "open ['101']"]
        with pytest.raises(RouteNotClosedError):
            kept()


    def test_route_by_name(pins, routes):
        routes.close("vin")
        assert pins["VIN"].instrument.measure_dc_voltage() == 3.3


    def test_left_closed_was_opened(pins):
        with pytest.raises(RouteNotClosedError):
            pins["VIN"].instrument.measure_dc_voltage()


    @pytest.mark.testerkit_connections(["vout"])
    def test_loop_with_a_bare_instrument(connections, dmm, verify):
        for connection in connections:
            verify("v_leak", dmm.measure_dc_voltage(), LIMIT)


    @pytest.mark.testerkit_connections(["vout"])
    def test_observe(connections, observe):
        for connection in connections:
            observe("note", 1.5)


    def test_named_connection(connections, measure):
        with pytest.raises(RouteNotClosedError, match="connection=") as error:
            measure("v_named", 1.0, connection=connections["vout"])
        text = str(error.value)
        assert text.index("switch it off first") < text.index("with routes.for_pin")
        measure("v_direct", 1.0, connection=connections["direct"])


    @pytest.mark.testerkit_connections(["vout"])
    def test_fixture_manager_route(connections, routes, fixture_manager):
        for connection in connections:
            LOG.clear()
            with pytest.raises(RouteNotClosedError):
                fixture_manager.route("dmm")
            assert LOG == []
            with routes.for_pin("VOUT"):
                assert fixture_manager.route("dmm").name == connection.name


    def test_closed_by_the_switch_driver(pins, scanner):
        scanner.close_channels(["101"])
        assert pins["VOUT"].instrument.measure_dc_voltage() == 3.3
        with pytest.raises(RouteNotClosedError):
            pins["VIN"].instrument.measure_dc_voltage()
        scanner.open_channels(["101"])
        with pytest.raises(RouteNotClosedError):
            pins["VOUT"].instrument.measure_dc_voltage()


    def test_opened_behind_the_back_of_a_block(pins, routes, scanner):
        with warnings.catch_warnings(record=True) as seen:
            warnings.simplefilter("always")
            with routes.for_pin("VOUT"):
                scanner.write("ROUT:OPEN:ALL")
                pins["VOUT"].instrument.measure_dc_voltage()
        said = [str(w.message) for w in seen if w.category is ConfigWarning]
        assert len(said) == 1 and "can't check the route to VOUT" in said[0], said


    def test_switch_driven_another_way(pins, scanner, measure):
        scanner.write("ROUT:CLOS (@101)")
        with warnings.catch_warnings(record=True) as seen:
            warnings.simplefilter("always")
            vout = pins["VOUT"]
            vout.instrument.measure_dc_voltage()
            measure("v_unknown", vout.instrument.measure_dc_voltage(), connection=vout)
        said = [str(w.message) for w in seen if w.category is ConfigWarning]
        assert len(said) == 1 and "can't check the route to VOUT" in said[0], said


    def test_another_test_is_still_refused(pins):
        with pytest.raises(RouteNotClosedError):
            pins["VOUT"].instrument.measure_dc_voltage()


    def test_open_all_makes_the_switch_readable_again(pins, scanner):
        scanner.open_all()
        with pytest.raises(RouteNotClosedError):
            pins["VOUT"].instrument.measure_dc_voltage()
"""

FILES = {
    "testerkit.yaml": "name: explicit\n",
    "routes_drivers.py": DRIVERS,
    "stations/bench.yaml": """
        name: bench
        instruments:
          dmm: {type: dmm, driver: routes_drivers.Meter, resource_name: "SIM::explicit-dmm"}
          scanner: {type: switch, driver: routes_drivers.Switch, resource_name: "SIM::explicit-sw"}
    """,
    "fixtures/board.yaml": """
        connections:
          vout:
            uut_pin: VOUT
            instrument_role: dmm
            route: {switch_role: scanner, channels: ["101"]}
          vin:
            uut_pin: VIN
            instrument_role: dmm
            route: {switch_role: scanner, channels: ["102"]}
          direct: {uut_pin: AUX, instrument_role: dmm}
    """,
}

ERRORED = ("test_loop_with_a_bare_instrument", "test_observe")


@pytest.mark.parametrize("mocked", [False, True])
def test_only_routes_closes_a_route(pytester: pytest.Pytester, mocked: bool) -> None:
    for name, text in FILES.items():
        path = pytester.path / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(textwrap.dedent(text))
    pytester.syspathinsert()
    source = textwrap.dedent(TESTS)
    if mocked:  # a mock records nothing in LOG, and cannot tell a property from a method
        source = source.replace("assert LOG ==", "assert LOG == [] or LOG ==")
        source = source.replace("== 3.3", "is not ...")
        source = source.replace(
            "    with pytest.raises(RouteNotClosedError):\n        vout.instrument.reading\n",
            "",
        )
        station = pytester.path / "stations" / "bench.yaml"
        station.write_text(
            station.read_text().replace(
                'SIM::explicit-dmm"',
                'SIM::explicit-dmm", mock_config: {measure_dc_voltage: 3.3}',
            )
        )

    result, record = run_inner(
        pytester,
        source,
        "--station-definition=bench",
        "--fixture-definition=board",
        *(["--mock-instruments"] if mocked else []),
    )

    result.assert_outcomes(passed=11, failed=2)
    result.stdout.fnmatch_lines(["*RouteNotClosedError*`v_leak` was saved for VOUT*"])
    outcomes = dict(record.steps)
    assert {name: outcomes[name].value for name in ERRORED} == dict.fromkeys(ERRORED, "errored")
    places = [(step, place) for step in record._run.steps for place in (step, *step.vectors)]
    saved = {m.name: m.outcome.value for _, place in places for m in place.measurements}
    assert saved["v_leak"] == "errored"
    assert saved["v_out"] == "passed"
    notes = [place.outputs for step, place in places if step.name == "test_observe"]
    assert any("note" in str(outputs) for outputs in notes), notes
