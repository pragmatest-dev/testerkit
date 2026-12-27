"""Stage 12 — multi-site parallel testing.

``fixtures/dual_site_bench.yaml`` declares 2 named sites (``left``,
``right``), so this fixture ``is_multi_site``. A bare ``pytest`` here
doesn't run this test once — it spawns two parallel site subprocesses
(the **orchestrator** dispatches, each **worker** runs the full test
session against its own site). Each worker gets its site's own
``connections`` (``fixture_config`` flattens ``sites[site_index]`` for
the resolved site — see ``pytest_plugin/__init__.py::fixture_config``),
so the same test body below runs unmodified on both sites even though
``left`` and ``right`` wire to different ``dmm`` / ``psu`` channels.

Same measure/verify style as examples/06-station-instruments: iterate
``context.connections`` (this site's wiring) and read each connection's
``instrument`` at its ``instrument_channel``, exactly as a single-UUT test
would — the site-specific channel stays in the fixture YAML, never in the
test body. The limit band and the ``connections`` binding
live in ``sequences/dual_rail.yaml``.
"""

from __future__ import annotations


def test_vout_within_spec(verify, psu, context) -> None:
    """5 V PSU input -> ~3.3 V DMM readback, on this site's connections."""
    psu.set_voltage(5.0)
    psu.set_current(0.5)
    for connection in context.connections:
        reading = connection.instrument.measure_dc_voltage(connection.instrument_channel)
        verify("vout", reading)
