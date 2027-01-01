"""``testerkit validate`` on a project checks the project, not only each file (Y64, Y143)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import click
import pytest
from click.testing import CliRunner

import testerkit
from testerkit.cli.validate import validate, validate_project
from testerkit.models.names_and_units import find_project_root

_SHIPPED = Path(testerkit.__file__).parent / "instruments" / "generic_dmm.yaml"


def _write(root: Path, rel: str, text: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def _validate(root: Path, monkeypatch, *paths: str) -> tuple[int, str]:
    monkeypatch.chdir(root)
    result = CliRunner().invoke(validate, list(paths))
    return result.exit_code, result.output


def test_two_station_files_with_one_id_fail(tmp_path, monkeypatch):
    first = _write(tmp_path, "stations/bench.yaml", "name: bench\n")
    second = _write(tmp_path, "stations/lab/bench.yaml", "name: bench\n")

    code, output = _validate(tmp_path, monkeypatch)

    assert code == 1
    assert "stations/bench.yaml failed" in output
    assert "stations/lab/bench.yaml failed" in output
    assert "also defined in" in output
    assert "Fix:" in output
    assert first.name in output and second.parent.name in output


def test_project_copy_of_a_shipped_template_passes(tmp_path, monkeypatch):
    _write(tmp_path, "instruments/generic_dmm.yaml", _SHIPPED.read_text())

    code, output = _validate(tmp_path, monkeypatch)

    assert code == 0, output


def test_unselected_bad_profile_fails_and_names_the_profile_file(tmp_path, monkeypatch):
    _write(tmp_path, "testerkit.yaml", "name: demo\n")
    _write(tmp_path, "profiles/ok.yaml", "description: fine\n")
    _write(tmp_path, "profiles/child.yaml", "extends: nope\n")

    code, output = _validate(tmp_path, monkeypatch)

    assert code == 1
    assert _fails(output) == ["profiles/child.yaml"]
    assert "`extends` is no longer a profile key" in output


def test_unique_ids_still_pass(tmp_path, monkeypatch):
    _write(tmp_path, "stations/bench.yaml", "name: bench\n")
    _write(tmp_path, "stations/lab/other.yaml", "name: other\n")

    code, output = _validate(tmp_path, monkeypatch)

    assert code == 0
    assert "2 passed, 0 failed" in output


def test_validate_reports_each_file_under_its_folders_kind(tmp_path, monkeypatch):
    _write(tmp_path, "testerkit.yaml", "name: demo\n")
    _write(tmp_path, "profiles/dev.yaml", "description: dev\n")
    _write(tmp_path, "parts/widget.yaml", "name: Widget\ncharacteristics: {}\n")

    monkeypatch.chdir(tmp_path)
    result = CliRunner().invoke(validate, [str(tmp_path / "profiles"), str(tmp_path / "parts")])

    assert result.exit_code == 0, result.output
    assert "2 passed" in result.output


def test_station_shaped_file_in_parts_fails_as_a_part(tmp_path, monkeypatch):
    _write(tmp_path, "parts/bench.yaml", "name: bench\ninstruments: {}\n")

    monkeypatch.chdir(tmp_path)
    result = CliRunner().invoke(validate, [str(tmp_path / "parts")])

    assert result.exit_code == 1
    assert "instruments" in result.output


def test_validate_type_choices_use_the_kind_names():
    param = next(p for p in validate.params if p.name == "file_type")
    assert isinstance(param.type, click.Choice)
    assert list(param.type.choices) == [
        "instrument",
        "part",
        "station",
        "fixture",
        "asset",
        "profile",
        "project",
        "sequence",
    ]


def test_validate_of_the_project_root_checks_the_project_not_its_venv(tmp_path, monkeypatch):
    _write(tmp_path, "testerkit.yaml", "name: demo\n")
    _write(tmp_path, "parts/p.yaml", "name: P\n")
    _write(tmp_path, ".venv/lib/pkg/broken.yaml", "key: [unclosed\n")

    monkeypatch.chdir(tmp_path)
    result = CliRunner().invoke(validate, ["."])

    assert result.exit_code == 0, result.output
    assert "2 passed, 0 failed" in result.output
    assert ".venv" not in result.output


def test_profile_file_with_unknown_parent_fails(tmp_path, monkeypatch):
    _write(tmp_path, "testerkit.yaml", "name: demo\n")
    _write(tmp_path, "profiles/dev.yaml", "extends: nope\n")

    monkeypatch.chdir(tmp_path)
    result = CliRunner().invoke(validate, [str(tmp_path / "profiles" / "dev.yaml")])

    assert result.exit_code == 1
    assert "extends" in result.output


def test_a_profile_step_key_naming_no_step_fails_validate(tmp_path, monkeypatch):
    _write(tmp_path, "testerkit.yaml", "name: demo\n")
    _write(tmp_path, "sequences/buck.yaml", "steps:\n  - name: rail\n    test: t.py::test_rail\n")
    _write(tmp_path, "profiles/p.yaml", "sequence: buck\nsteps:\n  ghost: {skip: true}\n")

    code, output = _validate(tmp_path, monkeypatch)

    assert code == 1
    assert "profiles/p.yaml failed" in output
    assert "ghost" in output and "rail" in output


def test_a_profile_param_or_role_the_sequence_does_not_declare_fails_validate(
    tmp_path, monkeypatch
):
    _write(tmp_path, "testerkit.yaml", "name: demo\n")
    _write(tmp_path, "sequences/buck.yaml", "steps:\n  - name: rail\n    test: t.py::test_rail\n")
    _write(tmp_path, "profiles/p.yaml", "sequence: buck\nparams: {temp: 25}\n")

    code, output = _validate(tmp_path, monkeypatch)

    assert code == 1
    assert "`params.temp` is not a param of sequence 'buck'" in output


def test_a_profile_naming_a_missing_sequence_fails_validate(tmp_path, monkeypatch):
    _write(tmp_path, "testerkit.yaml", "name: demo\n")
    _write(tmp_path, "profiles/p.yaml", "sequence: nope\n")

    code, output = _validate(tmp_path, monkeypatch)

    assert code == 1
    assert "names sequence 'nope', which does not exist" in output


def test_a_good_profile_passes_validate(tmp_path, monkeypatch):
    _write(tmp_path, "testerkit.yaml", "name: demo\n")
    _write(tmp_path, "t.py", "def test_rail():\n    pass\n")
    _write(tmp_path, "sequences/buck.yaml", "steps:\n  - name: rail\n    test: t.py::test_rail\n")
    _write(tmp_path, "profiles/p.yaml", "sequence: buck\nsteps:\n  rail: {skip: true}\n")

    code, output = _validate(tmp_path, monkeypatch)

    assert code == 0, output


# -- B5: validate reports each problem once, on the file that holds it ---------------------


def _fails(output: str) -> list[str]:
    return [
        line.removesuffix(" failed")
        for line in output.splitlines()
        if line.endswith(".yaml failed")
    ]


def test_a_bad_project_file_with_an_asset_present_is_one_fail_and_no_traceback(
    tmp_path, monkeypatch
):
    _write(tmp_path, "testerkit.yaml", "name: demo\ncondition_names: 5\n")
    _write(tmp_path, "instruments/generic_dmm.yaml", _SHIPPED.read_text())
    _write(tmp_path, "assets/a.yaml", "instrument: generic_dmm\nserial_number: S1\n")

    monkeypatch.chdir(tmp_path)
    result = CliRunner().invoke(validate, [])

    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit), repr(result.exception)
    assert _fails(result.output) == ["testerkit.yaml"]


def test_a_project_file_error_is_reported_once_on_the_project_file(tmp_path, monkeypatch):
    _write(tmp_path, "testerkit.yaml", "name: demo\ncondition_names: 5\n")
    _write(tmp_path, "instruments/generic_dmm.yaml", _SHIPPED.read_text())

    code, output = _validate(tmp_path, monkeypatch)

    assert code == 1
    assert _fails(output) == ["testerkit.yaml"]


_STOPPED = "fix testerkit.yaml first; other files were not checked"


def test_a_broken_project_file_stops_validate_there(tmp_path, monkeypatch):
    _write(tmp_path, "testerkit.yaml", "name: demo\ncondition_names: 5\n")
    _write(tmp_path, "parts/p.yaml", "name: P\n")

    code, output = _validate(tmp_path, monkeypatch)

    assert code == 1
    assert _STOPPED in output
    assert "p.yaml" not in output
    assert ".yaml passed" not in output


def test_a_broken_project_file_json_lists_only_it(tmp_path, monkeypatch):
    _write(tmp_path, "testerkit.yaml", "name: demo\ncondition_names: 5\n")
    _write(tmp_path, "parts/p.yaml", "name: P\n")

    monkeypatch.chdir(tmp_path)
    result = CliRunner().invoke(validate, ["--json"])

    assert result.exit_code == 1
    data = json.loads(result.output)
    assert (data["passed"], data["failed"]) == (0, 1)
    (only,) = data["files"]
    assert (only["file"], only["status"]) == ("testerkit.yaml", "failed")
    assert len(only["errors"]) == 1
    assert data["not_checked"] == _STOPPED


def test_every_problem_of_the_project_file_is_listed_at_once(tmp_path, monkeypatch):
    _write(
        tmp_path,
        "testerkit.yaml",
        "nam: demo\n"
        "dimensions: [vin]\n"
        "runner: pytest\n"
        "phases:\n"
        "  production:\n"
        "    require: [unit_serial_recorded]\n"
        "    nonsense: true\n"
        "  burn_in:\n"
        "    unit_serial_recorded: true\n"
        "    fixture_serial_recorded: true\n"
        "channels: {sink_flush_interval: 1, writer_flush_interval: 1, bufer: 2}\n"
        "stream: {checkpoint_cadence: 1}\n"
        "units:\n"
        "  widget: {quantity: count}\n"
        "  V: {quantity: voltage}\n"
        "required_inputs:\n"
        "  a: {prompt_type: number, message: a, limit: {low: 1}}\n"
        "  b: {prompt_type: number, message: b, limit: {low: 1}}\n",
    )

    code, output = _validate(tmp_path, monkeypatch)

    assert code == 1
    for field in (
        "nam:",
        "dimensions:",
        "runner:",
        "phases.production.require:",
        "phases.production.nonsense:",
        "phases.burn_in.unit_serial_recorded:",
        "phases.burn_in.fixture_serial_recorded:",
        "channels.sink_flush_interval:",
        "channels.writer_flush_interval:",
        "channels.bufer:",
        "stream.checkpoint_cadence:",
        "units.widget.quantity:",
        "units.V:",
        "required_inputs.a.limit:",
        "required_inputs.b.limit:",
    ):
        assert field in output, output
    assert _STOPPED in output


# A role that the profile's station lacks: the sequence passes with the default station.
_OTHER_STATION = {
    "testerkit.yaml": "name: d\ndefault_station: sa\n",
    "stations/sa.yaml": "instruments:\n  dmm: {type: dmm, resource_name: X, "
    "driver: unittest.mock.MagicMock}\n",
    "stations/sb.yaml": "instruments:\n  psu: {type: psu, resource_name: X, "
    "driver: unittest.mock.MagicMock}\n",
    "tests/test_x.py": "def test_a(dmm):\n    pass\n",
    "sequences/q.yaml": "steps:\n  - name: a\n    test: tests/test_x.py::test_a\n"
    "    roles: {dmm: dmm}\n",
    "profiles/p.yaml": "sequence: q\nstations: [sb]\n",
}
# A station that takes its bad driver from a base, which passes on its own.
_BAD_BASE = {
    "testerkit.yaml": "name: d\n",
    "stations/base.yaml": "instruments:\n  dmm: {type: dmm, driver: drivers.nope.Nope}\n",
    "stations/b1.yaml": "base: base\nhostname: h1\n",
}


@pytest.mark.parametrize(
    ("files", "failing", "said"),
    [
        (_OTHER_STATION, "profiles/p.yaml", "is not a role of the station"),
        (_BAD_BASE, "stations/b1.yaml", "drivers.nope.Nope"),
    ],
)
def test_an_error_naming_a_file_that_passed_is_kept(tmp_path, monkeypatch, files, failing, said):
    for rel, text in files.items():
        _write(tmp_path, rel, text)

    code, output = _validate(tmp_path, monkeypatch)

    assert code == 1
    assert _fails(output) == [failing]
    assert said in output


_BAD_ROLE = "instruments:\n  dmm: {type: dmm, resource_name: X, driver: drivers.nope.Nope}\n"


@pytest.mark.parametrize(
    ("files", "wrong", "needs_it"),
    [
        (
            {"stations/base.yaml": _BAD_ROLE, "stations/b1.yaml": "base: base\nhostname: h1\n"},
            "stations/base.yaml",
            "stations/b1.yaml",
        ),
        (
            {
                "sequences/inner.yaml": "colour: 1\nsteps: []\n",
                "sequences/outer.yaml": "steps:\n  - name: call\n    sequence: inner\n",
            },
            "sequences/inner.yaml",
            "sequences/outer.yaml",
        ),
        (
            {
                "instruments/acme.yaml": "manufacturer: Acme\nbogus_key: 1\n",
                "stations/s.yaml": "instruments:\n  dmm: {definition: acme, resource_name: X, "
                "driver: unittest.mock.MagicMock}\n",
            },
            "instruments/acme.yaml",
            "stations/s.yaml",
        ),
    ],
)
def test_a_file_that_needs_a_wrong_file_fails_and_names_it(
    tmp_path, monkeypatch, files, wrong, needs_it
):
    _write(tmp_path, "testerkit.yaml", "name: d\n")
    for rel, text in files.items():
        _write(tmp_path, rel, text)

    code, output = _validate(tmp_path, monkeypatch)

    assert code == 1
    assert _fails(output) == sorted([wrong, needs_it]), output
    # The error itself is said once; the file that needs it says where to look.
    assert f"fix {wrong} first" in output, output


def test_equal_wrong_values_of_two_keys_are_two_problems(tmp_path, monkeypatch):
    _write(tmp_path, "testerkit.yaml", "name: d\n")
    _write(
        tmp_path, "profiles/p.yaml", "sequence: 5\nfixture: 5\non_fail: maybe\non_error: maybe\n"
    )

    _, output = _validate(tmp_path, monkeypatch)

    for field in ("sequence:", "fixture:", "on_fail:", "on_error:"):
        assert f"p.yaml: {field}" in output, output


@pytest.mark.parametrize(
    ("rel", "rest"),
    [
        ("stations/a.yaml", "instruments: {}\n"),
        ("fixtures/a.yaml", ""),
        ("sequences/a.yaml", "steps: []\n"),
        ("profiles/a.yaml", ""),
        ("parts/a.yaml", ""),
        ("assets/a.yaml", "station: s\n"),
    ],
)
def test_every_unknown_key_of_a_file_is_listed(tmp_path, monkeypatch, rel: str, rest: str):
    _write(tmp_path, "testerkit.yaml", "name: d\n")
    _write(tmp_path, rel, f"colour: 1\nshade: 2\n{rest}")

    _, output = _validate(tmp_path, monkeypatch)

    assert "a.yaml: colour:" in output, output
    assert "a.yaml: shade:" in output, output


def test_every_old_key_of_a_station_is_listed_at_once(tmp_path, monkeypatch):
    _write(
        tmp_path,
        "stations/a.yaml",
        "instruments:\n  psu: {type: psu, resource: X}\n  dmm: {type: dmm, resource: Y}\n",
    )

    code, output = _validate(tmp_path, monkeypatch)

    assert code == 1
    assert "instruments.psu.resource:" in output
    assert "instruments.dmm.resource:" in output


def test_every_step_that_names_a_class_is_listed_at_once(tmp_path, monkeypatch):
    _write(tmp_path, "testerkit.yaml", "name: demo\n")
    _write(tmp_path, "tests/test_x.py", "class TestA:\n    def test_a(self):\n        pass\n")
    _write(
        tmp_path,
        "sequences/s.yaml",
        "steps:\n"
        "  - name: one\n    test: tests/test_x.py::TestA\n"
        "  - name: two\n    test: tests/test_x.py::TestA\n",
    )

    code, output = _validate(tmp_path, monkeypatch)

    assert code == 1
    assert "steps.one.test:" in output
    assert "steps.two.test:" in output


def test_a_clean_validate_json_has_no_not_checked_key(tmp_path, monkeypatch):
    _write(tmp_path, "testerkit.yaml", "name: demo\n")
    _write(tmp_path, "parts/p.yaml", "name: P\n")

    monkeypatch.chdir(tmp_path)
    result = CliRunner().invoke(validate, ["--json"])

    assert "not_checked" not in json.loads(result.output)


def test_a_profile_error_is_attributed_to_the_profile_file_with_its_path(tmp_path, monkeypatch):
    _write(tmp_path, "testerkit.yaml", "name: demo\n")
    _write(tmp_path, "profiles/p.yaml", "sequence: nope\n")

    code, output = _validate(tmp_path, monkeypatch)

    assert code == 1
    assert _fails(output) == ["profiles/p.yaml"]
    problem = next(line for line in output.splitlines() if "which does not exist" in line)
    assert problem.startswith(str(tmp_path / "profiles" / "p.yaml"))


_BUCK_PART = "part_number: BUCK\npins:\n  VOUT: {designator: TP1}\n"
_ONE_ROLE_STATION = "instruments:\n  psu: {type: psu, mock: true}\n"


def test_a_fixture_needing_a_role_its_station_lacks_fails_naming_both(tmp_path, monkeypatch):
    _write(tmp_path, "testerkit.yaml", "name: demo\n")
    _write(tmp_path, "stations/bench_01.yaml", _ONE_ROLE_STATION)
    _write(
        tmp_path,
        "fixtures/jig.yaml",
        "stations: [bench_01]\nconnections:\n  v: {instrument_role: hv_dmm}\n",
    )

    code, output = _validate(tmp_path, monkeypatch)

    assert code == 1
    assert _fails(output) == ["fixtures/jig.yaml"]
    assert "hv_dmm" in output and "bench_01" in output


def test_a_fixture_that_fits_its_station_passes(tmp_path, monkeypatch):
    _write(tmp_path, "testerkit.yaml", "name: demo\n")
    _write(tmp_path, "stations/bench_01.yaml", _ONE_ROLE_STATION)
    _write(
        tmp_path,
        "fixtures/jig.yaml",
        "stations: [bench_01]\nconnections:\n  v: {instrument_role: psu}\n",
    )

    code, output = _validate(tmp_path, monkeypatch)

    assert code == 0, output


def test_two_part_files_claiming_one_part_number_and_revision_both_fail(tmp_path, monkeypatch):
    _write(tmp_path, "testerkit.yaml", "name: demo\n")
    _write(tmp_path, "parts/buck.yaml", _BUCK_PART)
    _write(tmp_path, "parts/buck_dup.yaml", _BUCK_PART)

    code, output = _validate(tmp_path, monkeypatch)

    assert code == 1
    assert sorted(_fails(output)) == ["parts/buck.yaml", "parts/buck_dup.yaml"]
    assert "also claimed by" in output


def test_part_files_with_different_revisions_pass(tmp_path, monkeypatch):
    _write(tmp_path, "testerkit.yaml", "name: demo\n")
    _write(tmp_path, "parts/buck_a.yaml", _BUCK_PART + "revision: A\n")
    _write(tmp_path, "parts/buck_b.yaml", _BUCK_PART + "revision: B\n")

    code, output = _validate(tmp_path, monkeypatch)

    assert code == 0, output


_SEQUENCE_WITH_ROLE = "roles: [hv_dmm]\nsteps:\n  - name: rail\n    test: t.py::test_rail\n"


def test_sequence_roles_are_checked_against_the_only_station_without_a_default(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TESTERKIT_HOME", str(tmp_path / "home"))
    _write(tmp_path, "testerkit.yaml", "name: demo\n")
    _write(tmp_path, "t.py", "def test_rail():\n    pass\n")
    _write(tmp_path, "stations/bench_01.yaml", _ONE_ROLE_STATION)
    _write(tmp_path, "sequences/buck.yaml", _SEQUENCE_WITH_ROLE)

    code, output = _validate(tmp_path, monkeypatch)

    assert code == 1
    assert _fails(output) == ["sequences/buck.yaml"]
    assert "hv_dmm" in output and "bench_01" in output


def test_sequence_roles_go_through_the_profile_roles_mapping_like_the_run(tmp_path, monkeypatch):
    monkeypatch.setenv("TESTERKIT_HOME", str(tmp_path / "home"))
    _write(tmp_path, "testerkit.yaml", "name: demo\ndefault_profile: bench\n")
    _write(tmp_path, "t.py", "def test_rail():\n    pass\n")
    _write(tmp_path, "stations/bench_01.yaml", _ONE_ROLE_STATION)
    _write(tmp_path, "sequences/buck.yaml", _SEQUENCE_WITH_ROLE)
    _write(tmp_path, "profiles/bench.yaml", "sequence: buck\nroles: {hv_dmm: psu}\n")

    code, output = _validate(tmp_path, monkeypatch)

    assert code == 0, output


def test_sequence_roles_are_checked_against_every_station_when_none_is_selected(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TESTERKIT_HOME", str(tmp_path / "home"))
    _write(tmp_path, "testerkit.yaml", "name: demo\n")
    _write(tmp_path, "t.py", "def test_rail():\n    pass\n")
    _write(tmp_path, "stations/bench_01.yaml", _ONE_ROLE_STATION)
    _write(tmp_path, "stations/bench_02.yaml", _ONE_ROLE_STATION)
    _write(tmp_path, "sequences/buck.yaml", _SEQUENCE_WITH_ROLE)

    code, output = _validate(tmp_path, monkeypatch)

    assert code == 1
    assert _fails(output) == ["sequences/buck.yaml"]


def test_a_sequence_less_profile_with_steps_is_checked_as_a_plain_run_profile(
    tmp_path, monkeypatch
):
    _write(tmp_path, "testerkit.yaml", "name: demo\ndefault_sequence: rail\n")
    _write(tmp_path, "t.py", "def test_rail():\n    pass\n")
    _write(tmp_path, "sequences/rail.yaml", "steps:\n  - name: rail\n    test: t.py::test_rail\n")
    _write(
        tmp_path,
        "profiles/bench_quick.yaml",
        "steps:\n  test_rail: {params: {x: 1}}\n",
    )

    code, output = _validate(tmp_path, monkeypatch)

    assert code == 1
    assert _fails(output) == ["profiles/bench_quick.yaml"]
    assert "names a discovered test" in output


def test_a_fixture_naming_an_unknown_station_fails_validate(tmp_path, monkeypatch):
    _write(tmp_path, "testerkit.yaml", "name: demo\n")
    _write(tmp_path, "stations/bench_01.yaml", "name: Bench\n")
    _write(tmp_path, "parts/prod.yaml", "name: Prod\n")
    _write(tmp_path, "fixtures/fx.yaml", "parts: [prod]\nstations: [bench_10]\n")

    code, output = _validate(tmp_path, monkeypatch)

    assert code == 1
    assert "fixtures/fx.yaml failed" in output
    assert "fixture `fx` lists station `bench_10`, but no station definition has that id" in output


def test_validate_fails_a_refused_required_input_key(tmp_path, monkeypatch):
    _write(
        tmp_path,
        "testerkit.yaml",
        "name: demo\nrequired_inputs:\n  uut_serial:\n    message: x\n",
    )

    code, output = _validate(tmp_path, monkeypatch)

    assert code == 1
    assert "required_inputs.uut_serial" in output


_DMM_DEFINITION = "manufacturer: Acme\nmodel: M1\ntype: dmm\n"


def _station_project(tmp_path: Path, role: str, *, extra: dict[str, str] | None = None) -> None:
    _write(tmp_path, "testerkit.yaml", "name: demo\n")
    _write(tmp_path, "instruments/acme_m1.yaml", _DMM_DEFINITION)
    _write(tmp_path, "stations/bench.yaml", f"instruments:\n  dmm:\n{role}")
    for rel, text in (extra or {}).items():
        _write(tmp_path, rel, text)


def test_validate_fails_a_station_role_with_no_driver_and_no_resource_name(tmp_path, monkeypatch):
    _station_project(tmp_path, "    definition: acme_m1\n")

    code, output = _validate(tmp_path, monkeypatch)

    assert code == 1
    assert "stations/bench.yaml failed" in output
    assert "instruments.dmm" in output
    assert "has no driver and no resource_name" in output


def test_validate_fails_a_driver_path_that_does_not_load(tmp_path, monkeypatch):
    _station_project(tmp_path, "    definition: acme_m1\n    driver: nosuch.Mod.Cls\n")

    code, output = _validate(tmp_path, monkeypatch)

    assert code == 1
    assert "driver 'nosuch.Mod.Cls' could not be loaded" in output


def test_validate_exempts_a_role_written_mock_true(tmp_path, monkeypatch):
    _station_project(tmp_path, "    definition: acme_m1\n    mock: true\n")

    code, output = _validate(tmp_path, monkeypatch)

    assert code == 0, output


def test_validate_does_not_exempt_a_role_mocked_by_flag(tmp_path, monkeypatch):
    _station_project(tmp_path, "    definition: acme_m1\n")
    monkeypatch.setenv("TESTERKIT_MOCK_INSTRUMENTS", "1")

    code, output = _validate(tmp_path, monkeypatch)

    assert code == 1
    assert "has no driver and no resource_name" in output


def test_validate_skips_a_template_and_reports_its_role_through_a_station_built_on_it(
    tmp_path, monkeypatch
):
    _write(tmp_path, "testerkit.yaml", "name: demo\n")
    _write(tmp_path, "instruments/acme_m1.yaml", _DMM_DEFINITION)
    _write(tmp_path, "stations/family.yaml", "instruments:\n  dmm:\n    definition: acme_m1\n")
    _write(tmp_path, "stations/bench_a.yaml", "base: family\nhostname: bench-a.example\n")

    code, output = _validate(tmp_path, monkeypatch)

    assert code == 1
    assert _fails(output) == ["stations/bench_a.yaml"]
    assert "stations/family.yaml passed" in output
    # The error names the template that declares the role, not just the station built on it.
    error_lines = [
        line for line in output.splitlines() if "has no driver and no resource_name" in line
    ]
    assert error_lines and all(
        "family.yaml" in line and "instruments.dmm" in line for line in error_lines
    )


def test_a_station_that_does_not_load_does_not_turn_off_template_skipping(tmp_path, monkeypatch):
    _write(tmp_path, "testerkit.yaml", "name: demo\n")
    _write(tmp_path, "instruments/acme_m1.yaml", _DMM_DEFINITION)
    _write(tmp_path, "stations/family.yaml", "instruments:\n  dmm:\n    definition: acme_m1\n")
    _write(tmp_path, "stations/bench_a.yaml", "base: family\nhostname: bench-a.example\n")
    _write(tmp_path, "stations/broken.yaml", "instruments: 5\n")

    code, output = _validate(tmp_path, monkeypatch)

    assert code == 1
    assert "stations/family.yaml passed" in output  # still a template: its own role is not checked
    assert "stations/broken.yaml" in _fails(output)


def test_validate_does_not_leave_the_projects_driver_modules_imported(tmp_path, monkeypatch):
    _write(tmp_path, "testerkit.yaml", "name: demo\n")
    _write(tmp_path, "instruments/acme_m1.yaml", _DMM_DEFINITION)
    _write(tmp_path, "benchdrivers_validate_probe.py", "class Dmm:\n    pass\n")
    _write(
        tmp_path,
        "stations/bench.yaml",
        "instruments:\n  dmm:\n    definition: acme_m1\n"
        "    driver: benchdrivers_validate_probe.Dmm\n",
    )

    code, output = _validate(tmp_path, monkeypatch)

    assert code == 0, output
    assert "benchdrivers_validate_probe" not in sys.modules
    assert str(tmp_path) not in sys.path


def test_a_fixture_for_another_station_is_not_checked_against_this_one(tmp_path, monkeypatch):
    jig = "stations: [other]\nconnections:\n  rail: {instrument_role: supply}\n"
    _write(tmp_path, "stations/bench.yaml", "name: bench\n")
    supply = "  supply: {type: psu, mock: true}\n"
    _write(tmp_path, "stations/other.yaml", f"name: other\ninstruments:\n{supply}")
    _write(tmp_path, "fixtures/jig.yaml", jig)

    code, output = _validate(tmp_path, monkeypatch)

    assert code == 0, output


@pytest.mark.parametrize(
    ("test", "file"),
    [
        ("def test_rail():\n    pass\n", "profiles/p.yaml"),
        # a fixture of an installed plugin can take the role, and a run then passes
        ("def test_rail(powered):\n    pass\n", "sequences/rail.yaml"),
    ],
)
def test_validate_warns_of_a_role_no_file_of_the_project_writes(tmp_path, monkeypatch, test, file):
    step = "  - name: rail\n    test: t.py::test_rail\n"
    _write(tmp_path, "testerkit.yaml", "name: demo\n")
    _write(tmp_path, "t.py", test)
    roles = "    roles: {zz: dmm}\n" if file.startswith("sequences") else ""
    _write(tmp_path, "sequences/rail.yaml", f"steps:\n{step}{roles}")
    if not roles:
        _write(tmp_path, file, "sequence: rail\nsteps:\n  rail: {roles: {zz: dmm}}\n")

    code, output = _validate(tmp_path, monkeypatch)

    assert code == 0, output
    assert "warning:" in output and "role `zz`" in output, output


@pytest.mark.parametrize(
    ("files", "failing", "said"),
    [
        (
            {"testerkit.yaml": "name: demo\ndefault_profile: nothere\n"},
            "testerkit.yaml",
            "Unknown --test-profile='nothere'",
        ),
        (
            {"testerkit.yaml": "name: demo\ndefault_station: nothere\n"},
            "testerkit.yaml",
            "default_station 'nothere' matches no station definition (no station files found)",
        ),
        (
            {"testerkit.yaml": "name: demo\ndefault_fixture: nothere\n"},
            "testerkit.yaml",
            "default_fixture 'nothere' matches no fixture definition (no fixture files found)",
        ),
        (
            {"profiles/p.yaml": "sequence: rail\nsteps:\n  rail: {connections: [nowhere]}\n"},
            "profiles/p.yaml",
            "Fixture connection 'nowhere' not found in fixture config.",
        ),
    ],
)
def test_validate_finds_what_stops_a_run(tmp_path, monkeypatch, files, failing, said):
    _write(tmp_path, "testerkit.yaml", "name: demo\n")
    _write(tmp_path, "t.py", "def test_rail():\n    pass\n")
    _write(tmp_path, "sequences/rail.yaml", "steps:\n  - name: rail\n    test: t.py::test_rail\n")
    for name, text in files.items():
        _write(tmp_path, name, text)

    code, output = _validate(tmp_path, monkeypatch)

    assert code == 1, output
    assert _fails(output) == [failing]
    assert said in output


def test_a_default_station_and_fixture_that_exist_pass(tmp_path, monkeypatch):
    """The two defaults are looked up as a run looks them up (#355)."""
    _write(
        tmp_path,
        "testerkit.yaml",
        "name: demo\ndefault_station: bench_01\ndefault_fixture: buck\n",
    )
    _write(tmp_path, "stations/bench_01.yaml", "name: Bench\n")
    _write(tmp_path, "parts/prod.yaml", "name: Prod\n")
    _write(tmp_path, "fixtures/buck.yaml", "parts: [prod]\nstations: [bench_01]\n")

    code, output = _validate(tmp_path, monkeypatch)

    assert code == 0, output


def test_a_default_station_given_as_a_path_passes(tmp_path, monkeypatch):
    """A run takes a path as ``default_station``; ``validate`` takes it too (#355)."""
    _write(tmp_path, "testerkit.yaml", "name: demo\ndefault_station: stations/bench_01.yaml\n")
    _write(tmp_path, "stations/bench_01.yaml", "name: Bench\n")

    code, output = _validate(tmp_path, monkeypatch)

    assert code == 0, output


def test_a_broken_profile_fails_alone_and_the_others_still_apply(tmp_path, monkeypatch):
    """The default profile's ``roles:`` still bind the sequence's role (#305)."""
    _write(tmp_path, "testerkit.yaml", "name: demo\ndefault_profile: dev\ndefault_sequence: one\n")
    _write(
        tmp_path,
        "stations/bench.yaml",
        "name: bench\ninstruments:\n  dmm: {type: dmm, mock: true}\n",
    )
    step = "steps:\n  - name: a\n    test: tests/test_a.py::test_ok\n"
    _write(tmp_path, "sequences/one.yaml", "roles: [meter]\n" + step)
    _write(tmp_path, "sequences/two.yaml", step)
    _write(tmp_path, "tests/test_a.py", "def test_ok():\n    pass\n")
    _write(tmp_path, "profiles/dev.yaml", "sequence: one\nroles: {meter: dmm}\n")
    _write(tmp_path, "profiles/bad.yaml", "sequence: one\nsteps:\n  a:\n    limitz: {}\n")

    code, output = _validate(tmp_path, monkeypatch)

    assert _fails(output) == ["profiles/bad.yaml"], output
    assert output.count("steps.a.limitz") == 1


@pytest.mark.parametrize(
    "folder",
    ["instruments", "parts", "stations", "fixtures", "assets", "profiles", "sequences"],
)
def test_a_testerkit_yaml_in_a_kind_folder_fails_and_says_to_rename_it(
    tmp_path, monkeypatch, folder
):
    _write(tmp_path, "testerkit.yaml", "name: demo\n")
    _write(tmp_path, f"{folder}/testerkit.yaml", "name: demo\n")
    _write(tmp_path, "tools/testerkit.yaml", "name: other\n")

    code, output = _validate(tmp_path, monkeypatch)

    assert _fails(output) == [f"{folder}/testerkit.yaml"], output
    assert "rename this file" in output


def test_a_testerkit_yaml_in_a_kind_folder_is_no_project_folder(tmp_path):
    _write(tmp_path, "testerkit.yaml", "name: demo\n")
    _write(tmp_path, "stations/testerkit.yaml", "name: demo\n")
    _write(tmp_path, "tools/testerkit.yaml", "name: other\n")

    assert find_project_root(tmp_path / "stations") == tmp_path
    assert find_project_root(tmp_path / "tools") == tmp_path / "tools"


def test_a_station_asset_that_leaves_out_an_address_fails_validate(tmp_path: Path) -> None:
    _write(tmp_path, "testerkit.yaml", "name: demo\n")
    _write(tmp_path, "stations/bench.yaml", "instruments:\n  dmm: {type: dmm, resource_name: A}\n")
    _write(tmp_path, "assets/two.yaml", "station: bench\nserial_number: '2'\n")

    _write(tmp_path, "assets/zz.yaml", "bogus: 3\n")  # another broken file hides nothing

    report = validate_project(tmp_path, find_driver=lambda _: None)

    failed = {f.file: f.errors for f in report.files if f.status != "passed"}
    assert set(failed) == {"assets/two.yaml", "assets/zz.yaml"}
    assert "no address for `dmm`" in failed["assets/two.yaml"][0]


# -- a channel or pin name that looks like a range (Y385) ------------------------------------

_RANGE_LIKE = [
    ("CH1:4", ["CH1", "CH2", "CH3", "CH4"]),
    ("Dev1/ai0:3", ["Dev1/ai0", "Dev1/ai1", "Dev1/ai2", "Dev1/ai3"]),
    ("Dev1/port0/line0:7", [f"Dev1/port0/line{n}" for n in range(8)]),
    ("CH1-CH4", ["CH1", "CH2", "CH3", "CH4"]),
    ("CH1..CH4", ["CH1", "CH2", "CH3", "CH4"]),
]


def _part_and_instrument(root: Path, name: str) -> None:
    written = json.dumps(name)
    _write(
        root,
        "parts/p.yaml",
        "name: P\ncharacteristics:\n  rail:\n    function: dc_voltage\n"
        f"    direction: output\n    pins: {written}\n",
    )
    _write(
        root,
        "instruments/i.yaml",
        "manufacturer: A\nmodel: B\ntype: dmm\ncapabilities:\n  - function: dc_voltage\n"
        f"    direction: input\n    channels: [{written}]\n",
    )


@pytest.mark.parametrize(("name", "several"), _RANGE_LIKE)
def test_a_name_that_looks_like_a_range_is_warned_of(
    tmp_path, monkeypatch, name: str, several: list[str]
):
    _part_and_instrument(tmp_path, name)

    code, output = _validate(tmp_path, monkeypatch)

    assert code == 0, output
    said = f"'{name}' is read as one name; if you mean several, write the list: "
    assert f"warning: characteristics.rail.pins: {said}pins: {json.dumps(several)}" in output
    where = "capabilities.dc_voltage.input.channels"
    assert f"warning: {where}: {said}channels: {json.dumps(several)}" in output


@pytest.mark.parametrize(
    ("name", "shown"),
    [
        ("CH1-CH9", '["CH1", "CH2", ..., "CH9"]'),
        ("CH1-CH64", '["CH1", "CH2", ..., "CH64"]'),
        ("CH64-CH1", '["CH64", "CH63", ..., "CH1"]'),
        ("x1:1000000000000", '["x1", "x2", ..., "x1000000000000"]'),
    ],
)
def test_a_wide_range_is_warned_of_in_a_short_line(tmp_path, monkeypatch, name: str, shown: str):
    _part_and_instrument(tmp_path, name)

    code, output = _validate(tmp_path, monkeypatch)

    assert code == 0, output
    assert f"pins: {shown}" in output
    assert f"channels: {shown}" in output


@pytest.mark.parametrize("name", ["J1-4", "1-4", "CH1", "D[0]", "CH1-AI4", "TCPIP0::1::2"])
def test_a_name_that_is_no_range_is_not_warned_of(tmp_path, monkeypatch, name: str):
    _part_and_instrument(tmp_path, name)

    code, output = _validate(tmp_path, monkeypatch)

    assert code == 0, output
    assert "warning:" not in output


@pytest.mark.parametrize("name", ["CH[1:4]", "1:4", "CH1, CH2"])
def test_a_range_is_still_an_error(tmp_path, monkeypatch, name: str):
    _part_and_instrument(tmp_path, name)

    code, output = _validate(tmp_path, monkeypatch)

    assert code == 1, output
    assert "parts/p.yaml failed" in output and "instruments/i.yaml failed" in output


def test_a_name_from_a_base_is_warned_of_once(tmp_path, monkeypatch):
    _part_and_instrument(tmp_path, "CH1-CH4")
    _write(tmp_path, "parts/child.yaml", "base: p\nname: C\n")
    _write(tmp_path, "instruments/child.yaml", "base: i\n")

    code, output = _validate(tmp_path, monkeypatch)

    assert code == 0, output
    assert output.count("warning:") == 2, output


# -- warnings as data -------------------------------------------------------------------------


def test_json_has_each_warning_and_the_terminal_prints_the_same(tmp_path, monkeypatch):
    _write(tmp_path, "testerkit.yaml", "name: w\ncondition_names:\n  temperature: {}\n")
    _write(
        tmp_path,
        "parts/p.yaml",
        "name: P\ncharacteristics:\n  rail:\n    function: dc_voltage\n    direction: output\n"
        "    unit: V\n    pins: CH1-CH2\n    bands:\n"
        "      - when: {temperatur: 25}\n        nominal: 3.3\n",
    )
    _write(tmp_path, "sequences/s.yaml", "params:\n  unused: 1\nsteps: []\n")
    _write(tmp_path, "profiles/lab.yaml", "on_fail: stop\n")
    _write(tmp_path, "parts/child.yaml", "base: p\nname: C\n")
    monkeypatch.chdir(tmp_path)

    printed = CliRunner().invoke(validate, [])
    result = CliRunner().invoke(validate, ["--json"])

    assert result.exit_code == printed.exit_code == 0, printed.output
    files = {f["file"]: f for f in json.loads(result.stdout)["files"]}
    assert {f["status"] for f in files.values()} == {"passed"}
    assert {name: [w["field"] for w in f["warnings"]] for name, f in files.items()} == {
        "parts/p.yaml": ["characteristics.rail.pins", "characteristics.rail.bands.0.when"],
        "parts/child.yaml": [],
        "sequences/s.yaml": ["params.unused"],
        "profiles/lab.yaml": ["on_fail"],
        "testerkit.yaml": [],
    }
    for name, entry in files.items():
        for warning in entry["warnings"]:
            assert warning["file"] == name
            assert f"{warning['problem']}; {warning['fix']}" in printed.output


def test_a_failed_file_says_what_it_writes_too(tmp_path, monkeypatch):
    _write(tmp_path, "instruments/i.yaml", "manufacturer: A\ntype: eload\n")

    code, output = _validate(tmp_path, monkeypatch)

    assert code == 1, output
    assert "warning: type: instrument type 'eload' is a synonym" in output


_BOARD = """
pins:
  J1: {designator: J1}
  J2: {designator: J2}
  J3: {designator: J3}
characteristics:
  output_voltage: {function: dc_voltage, direction: output, unit: V, pins: [J1, J2, J3]}
"""


def _bench(root: Path, *pins: str, extra: str = "") -> Path:
    (root / "testerkit.yaml").write_text("name: demo\n")
    for folder in ("parts", "fixtures"):
        (root / folder).mkdir()
    (root / "parts" / "board.yaml").write_text(_BOARD)
    wired = "".join(f"  c{pin}: {{instrument_role: dmm, uut_pin: {pin}}}\n" for pin in pins)
    connections = f"connections:\n{wired}" if pins else ""
    (root / "fixtures" / "bench.yaml").write_text(connections + extra)
    return root


@pytest.mark.parametrize(
    ("wired", "notes"),
    [
        (("J1", "J2", "J3"), []),
        (
            ("J1", "J2"),
            [
                'note: fixture "bench" connects output_voltage at J1 and J2, not at J3; if '
                "that is not on purpose, connect J3 under `connections:`"
            ],
        ),
        ((), []),
    ],
    ids=["all pins", "some pins", "no pins"],
)
def test_a_note_for_a_partly_connected_characteristic(
    tmp_path: Path, wired: tuple[str, ...], notes: list[str]
) -> None:
    report = validate_project(_bench(tmp_path, *wired))

    fixture = next(f for f in report.files if f.file == "fixtures/bench.yaml")
    assert (report.failed, fixture.status) == (0, "passed")
    assert [n.line() for n in fixture.notes] == notes
    assert fixture.previews == notes
    assert fixture.warnings == []


def test_the_note_is_in_the_terminal_and_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(_bench(tmp_path, "J1"))

    text = CliRunner().invoke(validate, [])
    data = CliRunner().invoke(validate, ["--json"])

    assert (text.exit_code, data.exit_code) == (0, 0)
    assert '  note: fixture "bench" connects output_voltage at J1, not at J2 and J3;' in text.output
    notes = {f["file"]: f["notes"] for f in json.loads(data.output)["files"]}
    assert notes["fixtures/bench.yaml"][0]["field"] == "connections"
    assert "not at J2 and J3" in notes["fixtures/bench.yaml"][0]["problem"]


def test_the_note_names_the_site_it_holds_for(tmp_path: Path) -> None:
    sites = (
        "sites:\n  - name: left\n  - name: right\n    connections:\n"
        "      c3: {instrument_role: dmm, uut_pin: J3}\n"
    )
    report = validate_project(_bench(tmp_path, "J1", "J2", extra=sites))

    notes = [n.problem for f in report.files for n in f.notes]
    assert notes == ['at site 0, fixture "bench" connects output_voltage at J1 and J2, not at J3']


@pytest.mark.parametrize("parts", [1, 2])
def test_without_parts_a_note_needs_one_part_that_fits(tmp_path: Path, parts: int) -> None:
    root = _bench(tmp_path, "J1")
    if parts == 2:
        (root / "parts" / "other.yaml").write_text(_BOARD)

    notes = [n for f in validate_project(root).files for n in f.notes]

    assert len(notes) == (1 if parts == 1 else 0)
