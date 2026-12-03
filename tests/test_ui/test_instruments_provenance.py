"""Behavior contract for ``instrument_assets_with_provenance``.

The observed side of instruments comes from the ``instruments`` view
(see ``services._instrument_usage_stats``), keyed by (definition, serial). These
tests monkeypatch both inputs and assert the union + classification; only the
inventory tab is covered (the catalog tab is intentionally templates-only).
"""

from __future__ import annotations

from datetime import date, datetime

from testerkit.models.asset import InstrumentAsset
from testerkit.ui.shared import services


def _asset(
    asset_id: str,
    definition: str = "dmm",
    serial: str = "S1",
    cal_due: date | None = None,
    cal_lab: str | None = None,
) -> InstrumentAsset:
    return InstrumentAsset(
        id=asset_id, instrument=definition, serial_number=serial, cal_due=cal_due, cal_lab=cal_lab
    )


def _no_definitions(monkeypatch):
    monkeypatch.setattr(services, "store_resolve_catalog_ref", lambda _id: None)


def test_configured_no_runs(monkeypatch):
    _no_definitions(monkeypatch)
    monkeypatch.setattr(services, "discover_instrument_assets", lambda: [_asset("dmm_a")])
    monkeypatch.setattr(services, "_instrument_usage_stats", lambda: {})

    rows = services.instrument_assets_with_provenance()
    assert len(rows) == 1
    assert rows[0].provenance == "configured"


def test_configured_with_runs_joins_on_definition_and_serial(monkeypatch):
    """An asset with runs stays 'configured'; any file name works; calibration shows."""
    _no_definitions(monkeypatch)
    asset = _asset("whatever_name", "dmm", "ABC", cal_due=date(2026, 12, 31), cal_lab="In-house")
    monkeypatch.setattr(services, "discover_instrument_assets", lambda: [asset])
    monkeypatch.setattr(
        services,
        "_instrument_usage_stats",
        lambda: {
            ("dmm", "ABC"): {
                "runs": 8,
                "passed": 7,
                "failed": 1,
                "last_run": datetime(2026, 5, 25),
                "serial": "ABC",
            }
        },
    )

    rows = services.instrument_assets_with_provenance()
    assert len(rows) == 1
    r = rows[0]
    assert r.id == "whatever_name"
    assert r.provenance == "configured"
    assert r.runs == 8
    assert r.cal_due == "2026-12-31"
    assert r.cal_lab == "In-house"


def test_observed_only(monkeypatch):
    """A (definition, serial) in runs with no asset file."""
    _no_definitions(monkeypatch)
    monkeypatch.setattr(services, "discover_instrument_assets", lambda: [])
    monkeypatch.setattr(
        services,
        "_instrument_usage_stats",
        lambda: {
            ("scope", "9"): {"runs": 2, "passed": 2, "failed": 0, "last_run": None, "serial": "9"}
        },
    )

    rows = services.instrument_assets_with_provenance()
    assert len(rows) == 1
    r = rows[0]
    assert r.id == "scope_9"
    assert r.provenance == "observed_only"
    assert r.serial == "9"


def test_mixed_configured_and_observed(monkeypatch):
    _no_definitions(monkeypatch)
    monkeypatch.setattr(
        services,
        "discover_instrument_assets",
        lambda: [_asset("dmm_a", "dmm", "1"), _asset("psu_a", "psu", "2")],
    )
    monkeypatch.setattr(
        services,
        "_instrument_usage_stats",
        lambda: {
            ("psu", "2"): {"runs": 4, "passed": 4, "failed": 0, "last_run": None, "serial": "2"},
            ("eload", "3"): {"runs": 1, "passed": 0, "failed": 1, "last_run": None, "serial": "3"},
        },
    )

    rows = services.instrument_assets_with_provenance()
    by_id = {r.id: r for r in rows}
    assert by_id["dmm_a"].provenance == "configured"
    assert by_id["psu_a"].provenance == "configured"  # the asset file wins
    assert by_id["psu_a"].runs == 4
    assert by_id["eload_3"].provenance == "observed_only"
    assert len(rows) == 3
