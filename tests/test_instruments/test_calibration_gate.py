"""The calibration gate (L8-6): a phase that requires ``instruments_in_calibration`` connects
every real instrument before step 1 and stops when one is not in calibration; otherwise the
same findings are a warning.
"""

from __future__ import annotations

import textwrap
import warnings
from datetime import UTC, date, datetime, timedelta

import pytest

from testerkit.config_errors import ConfigError, ConfigWarning
from testerkit.execution.phase_policy import RequirementInForce, enforce_calibration
from testerkit.execution.site_runner import _gate_shared_calibration, _read_shared_record
from testerkit.instruments.lifecycle import calibration_problems, check_calibration
from testerkit.models.instrument import CalibrationInfo, InstrumentRecord
from testerkit.models.names_and_units import reset_project_root, set_project_root
from testerkit.models.project import ProfileConfig
from testerkit.models.station import StationInstrumentConfig

pytest_plugins = ["pytester"]

_TODAY = datetime.now(UTC).date()
_PAST = _TODAY - timedelta(days=10)
_FUTURE = _TODAY + timedelta(days=200)


def _record(
    role: str = "dmm",
    *,
    due: date | None = None,
    reported: date | None = None,
    identity: bool = True,
    mocked: bool = False,
) -> InstrumentRecord:
    return InstrumentRecord(
        role=role,
        instrument_id=role,
        resource_name="R",
        calibration=CalibrationInfo(due_date=due) if due else CalibrationInfo(),
        reported_cal_due=reported,
        identity_reported=identity,
        mocked=mocked,
    )


class TestProblems:
    def test_a_role_in_calibration_has_none(self) -> None:
        assert calibration_problems(_record(due=_FUTURE)) == []

    def test_a_mocked_role_is_skipped(self) -> None:
        assert calibration_problems(_record(mocked=True, identity=False)) == []

    def test_no_record(self) -> None:
        assert calibration_problems(_record()) == ["no calibration record"]

    def test_past_due(self) -> None:
        assert calibration_problems(_record(due=_PAST)) == [f"calibration past due ({_PAST})"]

    def test_a_reported_date_alone_counts_as_the_record(self) -> None:
        assert calibration_problems(_record(reported=_FUTURE)) == []
        assert calibration_problems(_record(reported=_PAST)) == [f"calibration past due ({_PAST})"]

    def test_a_reported_date_that_disagrees_with_the_record(self) -> None:
        other = _FUTURE + timedelta(days=1)
        assert calibration_problems(_record(due=_FUTURE, reported=other)) == [
            f"instrument-reported date {other} conflicts with the record {_FUTURE}"
        ]

    def test_identity_source_none(self) -> None:
        assert calibration_problems(_record(due=_FUTURE, identity=False)) == [
            "identity_source: none (no serial reported or pinned)"
        ]

    def test_a_pinned_serial_is_an_identity(self) -> None:
        record = _record(due=_FUTURE, identity=False)
        record.serial_number = "SN-1"
        assert calibration_problems(record) == []


class TestEnforce:
    _REQUIREMENT = RequirementInForce(name="instruments_in_calibration")

    def test_every_failing_role_is_listed_with_its_reason_and_the_requirement(self) -> None:
        from pathlib import Path

        requirement = RequirementInForce(
            name="instruments_in_calibration", file=Path("testerkit.yaml"), line=6
        )
        records = {
            "dmm": _record("dmm"),
            "psu": _record("psu", due=_PAST),
            "scope": _record("scope", due=_FUTURE),
        }
        with pytest.raises(ConfigError) as info:
            enforce_calibration(records, requirement)
        text = str(info.value)
        assert "dmm: no calibration record" in text
        assert f"psu: calibration past due ({_PAST})" in text
        assert "scope" not in text
        assert "requirement 'instruments_in_calibration' (testerkit.yaml:6)" in text

    def test_nothing_wrong_passes(self) -> None:
        enforce_calibration({"dmm": _record(due=_FUTURE)}, self._REQUIREMENT)


class TestCheckCalibration:
    def test_a_past_date_warns_as_a_config_warning(self) -> None:
        with pytest.warns(ConfigWarning, match="dmm: calibration past due"):
            check_calibration("dmm", _record(due=_PAST))

    def test_a_conflicting_reported_date_warns(self) -> None:
        other = _FUTURE + timedelta(days=1)
        with pytest.warns(ConfigWarning, match="conflicts with the record"):
            check_calibration("dmm", _record(due=_FUTURE, reported=other))

    def test_an_absence_is_only_an_error_when_required(self) -> None:
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            check_calibration("dmm", _record(identity=False))

    def test_due_soon_stays_a_plain_warning(self) -> None:
        soon = _TODAY + timedelta(days=5)
        with pytest.warns(UserWarning, match="due soon") as caught:
            check_calibration("dmm", _record(due=soon))
        assert not any(isinstance(w.message, ConfigWarning) for w in caught)

    def test_a_clean_record_is_silent(self) -> None:
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            check_calibration("dmm", _record(due=_FUTURE))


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
            Path("connected.txt").write_text("yes")

        def disconnect(self):
            pass
    """
)


def _project(
    pytester: pytest.Pytester, *, require: bool, asset_due: str | None = None, mock: bool = False
) -> None:
    pytester.makeini(_INI)
    (pytester.path / "drivers.py").write_text(_DRIVERS)
    policy = (
        "phases:\n  development:\n    require: [instruments_in_calibration]\n" if require else ""
    )
    (pytester.path / "testerkit.yaml").write_text(f"name: demo\n{policy}")
    (pytester.path / "instruments").mkdir()
    (pytester.path / "instruments" / "acme_m1.yaml").write_text(
        "manufacturer: Acme\nmodel: M1\ntype: dmm\n"
    )
    (pytester.path / "stations").mkdir()
    (pytester.path / "stations" / "bench.yaml").write_text(
        "instruments:\n  dmm:\n    definition: acme_m1\n    driver: drivers.Dmm\n"
        "    resource_name: R\n" + ("    mock: true\n" if mock else "")
    )
    if asset_due is not None:
        (pytester.path / "assets").mkdir()
        (pytester.path / "assets" / "dmm_sn1.yaml").write_text(
            f"instrument: acme_m1\nserial_number: SN-1\ncal_due: {asset_due}\n"
        )
    # A test that never asks for an instrument: the gate still connects them all first.
    (pytester.path / "test_x.py").write_text("def test_x():\n    assert True\n")


def test_a_required_run_stops_before_step_one_when_a_role_has_no_record(
    pytester: pytest.Pytester,
) -> None:
    _project(pytester, require=True)
    result = pytester.runpytest_subprocess("--station=bench")
    text = "\n".join(result.outlines + result.errlines)
    assert result.ret != 0
    assert "dmm: no calibration record" in text
    assert "requirement 'instruments_in_calibration' (testerkit.yaml:4)" in text
    assert (pytester.path / "connected.txt").exists()  # it was connected to find out


def test_a_past_due_asset_stops_the_run(pytester: pytest.Pytester) -> None:
    _project(pytester, require=True, asset_due=str(_PAST))
    result = pytester.runpytest_subprocess("--station=bench")
    assert result.ret != 0
    assert f"calibration past due ({_PAST})" in "\n".join(result.outlines + result.errlines)


def test_an_asset_in_calibration_lets_the_run_through(pytester: pytest.Pytester) -> None:
    _project(pytester, require=True, asset_due=str(_FUTURE))
    result = pytester.runpytest_subprocess("--station=bench")
    result.assert_outcomes(passed=1)


def test_not_required_it_is_a_warning_and_the_run_goes_on(pytester: pytest.Pytester) -> None:
    _project(pytester, require=False, asset_due=str(_PAST))
    result = pytester.runpytest_subprocess("--station=bench")
    result.assert_outcomes(passed=1, warnings=1)
    assert f"dmm: calibration past due ({_PAST})" in result.stdout.str()


def test_a_mocked_role_is_never_judged(pytester: pytest.Pytester) -> None:
    _project(pytester, require=True, mock=True)
    result = pytester.runpytest_subprocess("--station=bench")
    result.assert_outcomes(passed=1)
    assert not (pytester.path / "connected.txt").exists()


def test_mock_instruments_skips_the_gate(pytester: pytest.Pytester) -> None:
    _project(pytester, require=True)
    result = pytester.runpytest_subprocess("--station=bench", "--mock-instruments")
    result.assert_outcomes(passed=1)


def test_a_profile_cannot_carry_the_requirement() -> None:
    with pytest.raises(Exception, match="instruments_in_calibration|extra"):
        ProfileConfig.model_validate({"instruments_in_calibration": False})


class _Shared:
    """A shared instrument connected by the multi-site orchestrator."""

    manufacturer = "Acme"
    model = "M1"
    serial = "SN-9"

    def __init__(self) -> None:
        self.closed = False

    def disconnect(self) -> None:
        self.closed = True


class TestSharedRoles:
    """Shared roles reach the workers through the orchestrator's server, so it judges them."""

    @pytest.fixture
    def project(self, tmp_path, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.chdir(tmp_path)
        (tmp_path / "testerkit.yaml").write_text(
            "name: demo\nphases:\n  development:\n    require: [instruments_in_calibration]\n"
        )
        token = set_project_root(tmp_path)
        yield tmp_path
        reset_project_root(token)

    def _record(self, driver: _Shared) -> InstrumentRecord:
        inst_cfg = StationInstrumentConfig(type="dmm", driver="x.Y", resource_name="R")
        record = InstrumentRecord(role="dmm", instrument_id="dmm", resource_name="R")
        return _read_shared_record(record, inst_cfg, driver)

    def test_the_orchestrator_reads_what_the_driver_reports(self, project) -> None:
        record = self._record(_Shared())
        assert record.identity_reported and record.info.serial == "SN-9"

    def test_a_shared_role_without_a_record_stops_the_run_and_closes_it(self, project) -> None:
        driver = _Shared()
        with pytest.raises(ConfigError, match="dmm: no calibration record"):
            _gate_shared_calibration({"dmm": self._record(driver)}, {"dmm": driver})
        assert driver.closed

    def test_nothing_is_judged_when_the_phase_does_not_require_it(
        self, tmp_path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(tmp_path)
        (tmp_path / "testerkit.yaml").write_text("name: demo\n")
        token = set_project_root(tmp_path)
        try:
            driver = _Shared()
            _gate_shared_calibration({"dmm": self._record(driver)}, {"dmm": driver})
            assert not driver.closed
        finally:
            reset_project_root(token)
