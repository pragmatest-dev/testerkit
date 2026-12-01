"""Strict loading (Y64, Y31) and browsing scans (Y143, Y144).

Definitions live in ``tmp_path`` project trees; only data dirs are forbidden there.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner
from fastapi import FastAPI
from fastapi.testclient import TestClient

import testerkit
from testerkit.api.app import create_api_router
from testerkit.cli.validate import validate
from testerkit.config_errors import USEFIXTURES_FIX, USEFIXTURES_PROBLEM, ConfigError
from testerkit.mcp import tools as mcp_tools
from testerkit.models.catalog import InstrumentDefinition
from testerkit.models.config_problem import ConfigProblem
from testerkit.models.part import PartDefinition
from testerkit.models.station import StationDefinition
from testerkit.models.test_config import FixtureDefinition
from testerkit.store import (
    _find_catalog_variants,
    get_catalog_entry,
    get_part,
    get_station,
    list_catalog_entries,
    list_instrument_assets,
    list_parts,
    list_stations,
    load_catalog_from_directory,
    load_instrument_files,
    load_project,
    resolve_catalog_ref,
    save_station,
    scan_catalog_entries,
    scan_parts,
    scan_profiles,
    scan_stations,
)
from testerkit.ui.shared.components import (
    problem_one_line,
    problem_table_rows,
    problems_toggle_url,
    with_problem_columns,
    with_row_keys,
)
from testerkit.ui.shared.services import stations_with_provenance

_STATION = "name: {id}\n"
_PART = "name: {id}\ncharacteristics: {{}}\n"
_CATALOG = "manufacturer: Acme\nmodel: M1\nname: {id}\ntype: dmm\n"


def _write(root: Path, rel: str, text: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


class TestStrictLoading:
    def test_broken_station_file_raises_with_path(self, tmp_path):
        _write(tmp_path, "stations/good.yaml", _STATION.format(id="good"))
        bad = _write(tmp_path, "stations/bad.yaml", "name: bad\nbogus_key: 1\n")

        with pytest.raises(ConfigError) as err:
            list_stations(project_root=tmp_path)

        assert err.value.file == bad
        assert str(bad) in str(err.value)

    def test_get_station_broken_file_raises(self, tmp_path):
        bad = _write(tmp_path, "stations/bad.yaml", "name: bad\nbogus_key: 1\n")

        with pytest.raises(ConfigError) as err:
            get_station("bad", project_root=tmp_path)

        assert err.value.file == bad

    def test_part_file_with_schema_error_makes_list_parts_raise(self, tmp_path):
        _write(tmp_path, "parts/good.yaml", _PART.format(id="good"))
        bad = _write(tmp_path, "parts/bad.yaml", "name: bad\ncharacteristics: 3\n")

        with pytest.raises(ConfigError) as err:
            list_parts(project_root=tmp_path)

        assert err.value.file == bad

    def test_get_part_broken_file_raises(self, tmp_path):
        _write(tmp_path, "parts/bad.yaml", "name: bad\ncharacteristics: 3\n")

        with pytest.raises(ConfigError):
            get_part("bad", project_root=tmp_path)

    def test_a_part_file_named_manifest_is_a_part(self, tmp_path):
        _write(tmp_path, "parts/good.yaml", _PART.format(id="good"))
        _write(tmp_path, "parts/manifest.yaml", _PART.format(id="manifest"))

        assert [p.id for p in list_parts(project_root=tmp_path)] == ["good", "manifest"]

    def test_two_part_files_with_one_id_raise_naming_both(self, tmp_path):
        flat = _write(tmp_path, "parts/dup.yaml", _PART.format(id="dup"))
        nested = _write(tmp_path, "parts/dup/dup.yaml", _PART.format(id="dup"))

        for call in (
            lambda: list_parts(project_root=tmp_path),
            lambda: get_part("dup", project_root=tmp_path),
        ):
            with pytest.raises(ConfigError) as err:
                call()
            text = str(err.value)
            assert str(flat) in text
            assert str(nested) in text
            assert "give it a new file name and `base: <id>`" in text

    def test_project_catalog_entry_named_like_a_shipped_one_raises(self, tmp_path):
        shadow = _write(tmp_path, "instruments/generic_dmm.yaml", _CATALOG.format(id="generic_dmm"))

        for call in (
            lambda: list_catalog_entries(project_root=tmp_path),
            lambda: resolve_catalog_ref("generic_dmm", project_root=tmp_path),
            lambda: get_catalog_entry("generic_dmm", project_root=tmp_path),
        ):
            with pytest.raises(ConfigError) as err:
                call()
            assert str(shadow) in str(err.value)
            assert "generic_dmm.yaml" in str(err.value)
            assert "rename one file" in str(err.value)

    def test_project_catalog_entry_can_base_on_a_shipped_one(self, tmp_path):
        _write(
            tmp_path,
            "instruments/bench_dmm.yaml",
            "base: generic_dmm\nmodel: Bench DMM\nname: Bench DMM\n",
        )

        entry = resolve_catalog_ref("bench_dmm", project_root=tmp_path)

        assert entry is not None
        assert entry.id == "bench_dmm"
        assert entry.capabilities, "capabilities come from the shipped base"

    def test_broken_catalog_file_raises(self, tmp_path):
        bad = _write(tmp_path, "instruments/bad.yaml", "manufacturer: Acme\n")

        with pytest.raises(ConfigError) as err:
            list_catalog_entries(project_root=tmp_path)
        assert err.value.file == bad

        with pytest.raises(ConfigError):
            load_catalog_from_directory(tmp_path / "instruments")

    def test_broken_instrument_asset_raises(self, tmp_path):
        bad = _write(tmp_path, "assets/bad.yaml", "id: bad\nbogus_key: 1\n")

        with pytest.raises(ConfigError) as err:
            list_instrument_assets(project_root=tmp_path)
        assert err.value.file == bad

        with pytest.raises(ConfigError):
            load_instrument_files(tmp_path / "assets")


class TestOneErrorPath:
    """F-19: a schema error is a ``ConfigError`` with file and field, strict or scanned."""

    def test_schema_error_in_profile_file_names_file_and_field(self, tmp_path):
        _write(tmp_path, "testerkit.yaml", "name: demo\n")
        bad = _write(tmp_path, "profiles/prod.yaml", "description: x\nbogus_key: 1\n")

        with pytest.raises(ConfigError) as err:
            load_project(tmp_path / "testerkit.yaml")

        assert err.value.file == bad
        assert err.value.field == "bogus_key"

    def test_schema_error_in_project_file_names_file_and_field(self, tmp_path):
        project = _write(tmp_path, "testerkit.yaml", "name: demo\nbogus_key: 1\n")

        with pytest.raises(ConfigError) as err:
            load_project(project)

        assert err.value.file == project
        assert err.value.field == "bogus_key"

    def test_strict_get_and_scan_give_the_same_field_and_message(self, tmp_path):
        bad = _write(tmp_path, "stations/bad.yaml", "name: bad\nbogus_key: 1\n")

        with pytest.raises(ConfigError) as err:
            get_station("bad", project_root=tmp_path)
        (problem,) = scan_stations(project_root=tmp_path).problems

        assert err.value.file == bad
        assert (err.value.field, err.value.problem) == (problem.field, problem.problem)
        assert problem.field == "bogus_key"

    def test_config_error_inside_a_validator_is_unwrapped(self, tmp_path):
        _write(tmp_path, "testerkit.yaml", "name: demo\n")
        bad = _write(tmp_path, "profiles/prod.yaml", "limits:\n  vout: {low: 1, comparator: LT}\n")

        with pytest.raises(ConfigError) as err:
            load_project(tmp_path / "testerkit.yaml")

        assert err.value.file == bad
        assert err.value.field == "limits.vout"
        assert "comparator LT uses only 'high'" in err.value.problem
        assert err.value.fix

    def test_valid_part_loads_beside_a_broken_unrelated_sibling(self, tmp_path):
        _write(tmp_path, "parts/base_board.yaml", _PART.format(id="base_board"))
        _write(
            tmp_path,
            "parts/variant.yaml",
            "name: variant\nbase: base_board\ncharacteristics: {}\n",
        )
        _write(tmp_path, "parts/unrelated.yaml", "name: a\nname: b\ncharacteristics: {}\n")

        variant = get_part("variant", project_root=tmp_path)
        assert variant is not None
        assert variant.id == "variant"

    def test_catalog_variant_search_skips_a_broken_sibling(self, tmp_path):
        base = _write(tmp_path, "instruments/dmm.yaml", _CATALOG.format(id="dmm"))
        _write(tmp_path, "instruments/broken.yaml", "name: a\nname: b\n")
        variant = _write(tmp_path, "instruments/dmm_plus.yaml", "base: dmm\nname: plus\n")

        assert _find_catalog_variants(base) == [variant]


class TestFileNameIsTheId:
    @pytest.mark.parametrize(
        ("rel", "text", "getter"),
        [
            ("stations/s1.yaml", "id: s1\nname: s1\n", get_station),
            ("parts/p1.yaml", "id: p1\nname: p1\ncharacteristics: {}\n", get_part),
            (
                "instruments/c1.yaml",
                "id: c1\nmanufacturer: Acme\nmodel: M1\nname: c1\ntype: dmm\n",
                get_catalog_entry,
            ),
        ],
    )
    def test_an_id_key_is_a_load_error_with_the_fix(self, tmp_path, rel, text, getter):
        path = _write(tmp_path, rel, text)

        with pytest.raises(ConfigError) as err:
            getter(path.stem, project_root=tmp_path)

        message = str(err.value)
        assert "definitions have no id key; the file name is the id" in message
        assert f"delete the 'id:' line \u2014 this file's id is '{path.stem}'" in message
        assert err.value.field == "id"

    def test_a_definition_in_a_subfolder_is_found_by_its_file_name(self, tmp_path):
        _write(tmp_path, "stations/line2/bench.yaml", _STATION.format(id="bench"))

        station = get_station("bench", project_root=tmp_path)
        assert station is not None
        assert station.id == "bench"
        assert [s.id for s in list_stations(project_root=tmp_path)] == ["bench"]

    def test_the_same_file_name_in_two_subfolders_is_a_duplicate(self, tmp_path):
        _write(tmp_path, "stations/line1/bench.yaml", _STATION.format(id="bench"))
        _write(tmp_path, "stations/line2/bench.yaml", _STATION.format(id="bench"))

        with pytest.raises(ConfigError, match="station id 'bench' is also defined in"):
            list_stations(project_root=tmp_path)

    def test_saving_a_definition_writes_no_id(self, tmp_path):
        station = StationDefinition(id="bench", name="Bench")

        save_station(station, project_root=tmp_path)

        assert "id" not in station.model_dump()
        assert "id:" not in (tmp_path / "stations" / "bench.yaml").read_text()
        station = get_station("bench", project_root=tmp_path)
        assert station is not None
        assert station.id == "bench"

    @pytest.mark.parametrize(
        "model", [StationDefinition, PartDefinition, FixtureDefinition, InstrumentDefinition]
    )
    def test_the_json_schema_has_no_id_property(self, model):
        assert "id" not in model.model_json_schema()["properties"]


class TestEveryProfileIsChecked:
    """Y130/F-7b: each profile file is checked at project load, selected or not."""

    @staticmethod
    def _fails(root: Path, culprit: Path, *needles: str, monkeypatch) -> None:
        with pytest.raises(ConfigError) as err:
            load_project(root / "testerkit.yaml")
        assert err.value.file == culprit
        for needle in needles:
            assert needle in str(err.value)
        assert err.value.fix

        monkeypatch.chdir(root)
        result = CliRunner().invoke(validate, [])
        assert result.exit_code == 1
        assert needles[0] in result.output

    def test_unselected_profile_with_addopts(self, tmp_path, monkeypatch):
        _write(tmp_path, "testerkit.yaml", "name: demo\n")
        _write(tmp_path, "profiles/ok.yaml", "description: fine\n")
        bad = _write(tmp_path, "profiles/bad.yaml", "runner:\n  addopts: -m smoke\n")
        self._fails(tmp_path, bad, "addopts", monkeypatch=monkeypatch)

    def test_cycle_between_unselected_profiles(self, tmp_path, monkeypatch):
        _write(tmp_path, "testerkit.yaml", "name: demo\n")
        _write(tmp_path, "profiles/a.yaml", "extends: b\n")
        b = _write(tmp_path, "profiles/b.yaml", "extends: a\n")
        self._fails(tmp_path, b, "Cyclic profile extends chain", monkeypatch=monkeypatch)

    def test_unknown_parent(self, tmp_path, monkeypatch):
        _write(tmp_path, "testerkit.yaml", "name: demo\n")
        bad = _write(tmp_path, "profiles/child.yaml", "extends: nope\n")
        self._fails(tmp_path, bad, "extends unknown profile 'nope'", monkeypatch=monkeypatch)

    def test_inline_and_file_name_conflict(self, tmp_path, monkeypatch):
        _write(tmp_path, "testerkit.yaml", "name: demo\nprofiles:\n  dup:\n    description: x\n")
        dup = _write(tmp_path, "profiles/dup.yaml", "description: y\n")
        self._fails(tmp_path, dup, "also declared in", monkeypatch=monkeypatch)

    def test_inline_profile_with_addopts_names_testerkit_yaml(self, tmp_path):
        project = _write(
            tmp_path,
            "testerkit.yaml",
            "name: demo\nprofiles:\n  p:\n    runner:\n      addopts: -x\n",
        )
        with pytest.raises(ConfigError) as err:
            load_project(project)
        assert err.value.file == project

    def test_profile_with_config_usefixtures_names_file_and_field(self, tmp_path):
        profile = _write(
            tmp_path,
            "profiles/p.yaml",
            "runner:\n  markers:\n    - usefixtures: [dmm]\n",
        )
        _write(tmp_path, "testerkit.yaml", "name: demo\n")
        with pytest.raises(ConfigError) as err:
            load_project(tmp_path / "testerkit.yaml")
        assert err.value.file == profile
        assert err.value.field == "runner.markers"
        assert USEFIXTURES_PROBLEM in str(err.value)
        assert USEFIXTURES_FIX in str(err.value)

    def test_nested_profile_entry_with_config_usefixtures_names_the_path(self, tmp_path):
        _write(
            tmp_path,
            "profiles/p.yaml",
            "tests:\n  test_x:\n    runner:\n      markers:\n        - usefixtures: [dmm]\n",
        )
        _write(tmp_path, "testerkit.yaml", "name: demo\n")
        with pytest.raises(ConfigError) as err:
            load_project(tmp_path / "testerkit.yaml")
        assert err.value.field == "tests.test_x.runner.markers"

    def test_other_config_marks_still_load(self, tmp_path):
        _write(
            tmp_path,
            "profiles/p.yaml",
            "runner:\n  markers:\n    - timeout: 5\n    - skip: no bench\n",
        )
        _write(tmp_path, "testerkit.yaml", "name: demo\n")
        assert "p" in load_project(tmp_path / "testerkit.yaml").profiles


class TestBrowsingScans:
    def test_scan_keeps_good_entries_and_lists_broken_files(self, tmp_path):
        _write(tmp_path, "stations/good.yaml", _STATION.format(id="good"))
        bad = _write(tmp_path, "stations/bad.yaml", "name: bad\nbogus_key: 1\n")

        scan = scan_stations(project_root=tmp_path)

        assert [s.id for s in scan.items] == ["good"]
        assert len(scan.problems) == 1
        problem = scan.problems[0]
        assert problem.id == "bad"
        assert problem.file == str(bad)
        assert problem.field == "bogus_key"
        assert problem.problem == "Extra inputs are not permitted"

    def test_clean_scan_has_empty_problems(self, tmp_path):
        _write(tmp_path, "stations/good.yaml", _STATION.format(id="good"))

        assert scan_stations(project_root=tmp_path).problems == []

    def test_duplicate_part_ids_flag_both_files_and_neither_is_good(self, tmp_path):
        flat = _write(tmp_path, "parts/dup.yaml", _PART.format(id="dup"))
        nested = _write(tmp_path, "parts/dup/dup.yaml", _PART.format(id="dup"))
        _write(tmp_path, "parts/ok.yaml", _PART.format(id="ok"))

        scan = scan_parts(project_root=tmp_path)

        assert [p.id for p in scan.items] == ["ok"]
        assert {p.file for p in scan.problems} == {str(flat), str(nested)}
        assert all("also defined in" in p.problem for p in scan.problems)

    def test_catalog_scan_flags_the_project_and_the_shipped_file(self, tmp_path):
        shadow = _write(tmp_path, "instruments/generic_dmm.yaml", _CATALOG.format(id="generic_dmm"))

        scan = scan_catalog_entries(project_root=tmp_path)

        flagged = {Path(p.file) for p in scan.problems}
        assert shadow in flagged
        assert Path(testerkit.__file__).parent / "instruments" / "generic_dmm.yaml" in flagged
        assert "generic_dmm" not in {e.id for e in scan.items}

    def test_broken_profile_file_is_a_problem(self, tmp_path):
        _write(tmp_path, "testerkit.yaml", "name: demo\n")
        _write(tmp_path, "profiles/good.yaml", "description: fine\n")
        bad = _write(tmp_path, "profiles/bad.yaml", "bogus_key: 1\n")

        scan = scan_profiles(project_root=tmp_path)

        assert [e.id for e in scan.items] == ["good"]
        assert [p.file for p in scan.problems] == [str(bad)]

    @pytest.mark.parametrize(
        ("body", "field", "needle"),
        [
            ("runner:\n  addopts: -x\n", "runner.addopts", "a profile cannot carry pytest options"),
            ("extends: nope\n", "extends", "extends unknown profile 'nope'"),
            (
                "runner:\n  markers:\n    - usefixtures: [dmm]\n",
                "runner.markers",
                "can't be added from config",
            ),
        ],
    )
    def test_scan_profiles_reports_a_profile_the_strict_load_refuses(
        self, tmp_path, body, field, needle
    ):
        _write(tmp_path, "testerkit.yaml", "name: demo\n")
        _write(tmp_path, "profiles/good.yaml", "description: fine\n")
        bad = _write(tmp_path, "profiles/bad.yaml", body)

        scan = scan_profiles(project_root=tmp_path)

        assert [e.id for e in scan.items] == ["good"]
        (problem,) = scan.problems
        assert (problem.id, problem.file, problem.field) == ("bad", str(bad), field)
        assert needle in problem.problem
        assert problem.fix
        with pytest.raises(ConfigError) as err:
            load_project(tmp_path / "testerkit.yaml")
        assert (err.value.field, err.value.problem) == (problem.field, problem.problem)

    def test_scan_profiles_reports_a_cycle_on_each_profile_in_it(self, tmp_path):
        _write(tmp_path, "testerkit.yaml", "name: demo\n")
        a = _write(tmp_path, "profiles/a.yaml", "extends: b\n")
        b = _write(tmp_path, "profiles/b.yaml", "extends: a\n")

        scan = scan_profiles(project_root=tmp_path)

        assert scan.items == []
        assert {p.id: p.file for p in scan.problems} == {"a": str(b), "b": str(a)}
        assert all("Cyclic profile extends chain" in p.problem for p in scan.problems)

    def test_inline_profile_with_addopts_is_a_problem_row(self, tmp_path):
        project = _write(
            tmp_path,
            "testerkit.yaml",
            "name: demo\nprofiles:\n  x:\n    runner:\n      addopts: -x\n",
        )

        scan = scan_profiles(project_root=tmp_path)

        assert scan.items == []
        assert [(p.id, p.file) for p in scan.problems] == [("x", str(project))]

    def test_problem_carries_config_error_fields(self):
        err = ConfigError(problem="bad value", file=Path("a/b.yaml"), line=3, field="x", fix="y")

        problem = ConfigProblem.from_error(err, Path("a/b.yaml"))

        assert problem.model_dump() == {
            "id": "b",
            "file": "a/b.yaml",
            "line": 3,
            "field": "x",
            "problem": "bad value",
            "fix": "y",
        }


class TestListPageServices:
    def test_stations_with_provenance_takes_the_scan_and_skips_flagged_ids(self, tmp_path):
        _write(tmp_path, "stations/good.yaml", _STATION.format(id="good"))
        _write(tmp_path, "stations/bad.yaml", "name: bad\nbogus_key: 1\n")
        scan = scan_stations(project_root=tmp_path)

        rows = stations_with_provenance(scan)

        configured = {r.id for r in rows if r.provenance == "configured"}
        assert configured == {"good"}
        assert "bad" not in {r.id for r in rows}

    def test_problem_rows_name_from_file_name_with_dashes_elsewhere(self, tmp_path):
        _write(tmp_path, "stations/bad.yaml", "name: bad\nbogus_key: 1\n")
        scan = scan_stations(project_root=tmp_path)
        columns = [
            {"name": "id", "label": "ID", "field": "id"},
            {"name": "name", "label": "Name", "field": "name"},
            {"name": "runs", "label": "Runs", "field": "runs"},
        ]

        columns = with_problem_columns(columns, status_field="status", has_problems=True)
        rows = problem_table_rows(scan.problems, columns, status_field="status")

        assert [c["field"] for c in columns] == ["status", "id", "name", "runs", "problem"]
        assert rows[0]["id"] == "bad"
        assert rows[0]["status"] == "error"
        assert rows[0]["name"] == "—"
        assert rows[0]["runs"] == "—"
        assert rows[0]["problem"].endswith(problem_one_line(scan.problems[0]))
        assert rows[0]["problem"].startswith(scan.problems[0].file)
        assert rows[0]["row_key"] == scan.problems[0].file

    def test_row_keys_are_unique_when_a_problem_row_shares_an_id(self, tmp_path):
        _write(tmp_path, "testerkit.yaml", "name: demo\nprofiles:\n  x:\n    description: a\n")
        _write(tmp_path, "profiles/x.yaml", "description: b\n")
        scan = scan_profiles(project_root=tmp_path)
        columns = with_problem_columns(
            [{"name": "name", "label": "Name", "field": "name"}],
            status_field="status",
            has_problems=True,
        )
        good = [{"status": "ok", "name": entry.id} for entry in scan.items]

        rows = with_row_keys(
            problem_table_rows(scan.problems, columns, status_field="status", id_field="name")
            + good,
            "name",
        )

        keys = [row["row_key"] for row in rows]
        assert len(keys) == len(set(keys)) == 2

    def test_no_problems_adds_no_columns(self):
        columns = [{"name": "id", "label": "ID", "field": "id"}]

        assert with_problem_columns(columns, status_field="status", has_problems=False) == columns

    def test_chip_url_mirrors_the_filter(self):
        assert problems_toggle_url("/stations", problems_only=False) == "/stations?status=problems"
        assert problems_toggle_url("/stations", problems_only=True) == "/stations"
        assert (
            problems_toggle_url("/stations", problems_only=False, filter="Observed")
            == "/stations?status=problems&filter=Observed"
        )


@pytest.fixture
def api_client(monkeypatch):
    app = FastAPI()
    app.include_router(create_api_router())
    return TestClient(app)


class TestHttpAndMcp:
    def test_get_one_definition_is_200_with_its_id_from_the_file_name(
        self, api_client, tmp_path, monkeypatch
    ):
        _write(tmp_path, "stations/good.yaml", _STATION.format(id="good"))
        _write(tmp_path, "parts/p1.yaml", _PART.format(id="p1"))
        _write(tmp_path, "instruments/c1.yaml", _CATALOG.format(id="c1"))
        monkeypatch.chdir(tmp_path)

        for url, expected in (
            ("/api/stations/good", "good"),
            ("/api/parts/p1", "p1"),
            ("/api/instruments/c1", "c1"),
        ):
            response = api_client.get(url)
            assert response.status_code == 200, url
            assert response.json()["id"] == expected

    def test_list_has_problems_key_always(self, api_client, tmp_path, monkeypatch):
        _write(tmp_path, "stations/good.yaml", _STATION.format(id="good"))
        monkeypatch.chdir(tmp_path)

        body = api_client.get("/api/stations").json()

        assert [s["id"] for s in body["stations"]] == ["good"]
        assert body["problems"] == []

    def test_list_with_a_broken_file_is_200_with_problems(self, api_client, tmp_path, monkeypatch):
        _write(tmp_path, "stations/good.yaml", _STATION.format(id="good"))
        bad = _write(tmp_path, "stations/bad.yaml", "name: bad\nbogus_key: 1\n")
        monkeypatch.chdir(tmp_path)

        response = api_client.get("/api/stations")

        assert response.status_code == 200
        body = response.json()
        assert [s["id"] for s in body["stations"]] == ["good"]
        assert [p["file"] for p in body["problems"]] == [str(bad)]
        assert set(body["problems"][0]) == {"id", "file", "line", "field", "problem", "fix"}

    def test_detail_of_a_broken_file_is_422_problem_json(self, api_client, tmp_path, monkeypatch):
        bad = _write(tmp_path, "stations/bad.yaml", "name: bad\nbogus_key: 1\n")
        monkeypatch.chdir(tmp_path)

        response = api_client.get("/api/stations/bad")

        assert response.status_code == 422
        assert response.headers["content-type"].startswith("application/problem+json")
        body = response.json()
        assert body["type"] == "definition-not-loaded"
        assert body["title"] == "A definition file did not load"
        assert body["status"] == 422
        assert body["detail"] == f"{bad} did not load"
        assert body["problems"][0]["id"] == "bad"

    def test_missing_detail_is_still_404(self, api_client, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)

        assert api_client.get("/api/stations/nope").status_code == 404

    def test_mcp_list_has_problems(self, tmp_path):
        _write(tmp_path, "stations/good.yaml", _STATION.format(id="good"))
        bad = _write(tmp_path, "stations/bad.yaml", "name: bad\nbogus_key: 1\n")

        result = mcp_tools.testerkit_tool(action="list", type="station", project=str(tmp_path))

        assert [s["id"] for s in result["stations"]] == ["good"]
        assert [p["file"] for p in result["problems"]] == [str(bad)]

    def test_mcp_list_clean_has_empty_problems(self, tmp_path):
        _write(tmp_path, "stations/good.yaml", _STATION.format(id="good"))

        result = mcp_tools.testerkit_tool(action="list", type="station", project=str(tmp_path))

        assert result["problems"] == []
        assert set(result) == {"stations", "problems"}


class TestMcpAndHttpAgreeOnBrokenDefinitions:
    """F-22: an MCP get returns the problem object the HTTP get returns as its 422 body."""

    @pytest.mark.parametrize(
        ("kind", "rel", "text", "url"),
        [
            ("station", "stations/bad.yaml", "name: bad\nbogus_key: 1\n", "/api/stations/bad"),
            (
                "part",
                "parts/bad.yaml",
                "name: bad\ncharacteristics: {}\nbogus_key: 1\n",
                "/api/parts/bad",
            ),
            (
                "instrument",
                "instruments/bad.yaml",
                "manufacturer: Acme\nmodel: M1\nname: bad\ntype: dmm\nbogus_key: 1\n",
                "/api/instruments/bad",
            ),
        ],
    )
    def test_get_returns_the_same_problem_object(
        self, api_client, tmp_path, monkeypatch, kind, rel, text, url
    ):
        _write(tmp_path, rel, text)
        monkeypatch.chdir(tmp_path)

        http = api_client.get(url)
        mcp = mcp_tools.testerkit_tool(action="get", type=kind, id="bad", project=str(tmp_path))

        assert http.status_code == 422
        assert mcp == http.json()
        assert mcp["type"] == "definition-not-loaded"

    def test_fixture_get_returns_a_problem_object(self, tmp_path):
        bad = _write(tmp_path, "fixtures/bad.yaml", "name: bad\nbogus_key: 1\n")

        mcp = mcp_tools.testerkit_tool(
            action="get", type="fixture", id="bad", project=str(tmp_path)
        )

        assert mcp["type"] == "definition-not-loaded"
        assert mcp["status"] == 422
        assert mcp["problems"][0]["file"] == str(bad)

    def test_station_get_sees_two_files_with_one_id(self, tmp_path):
        _write(tmp_path, "stations/bench.yaml", _STATION.format(id="bench"))
        _write(tmp_path, "stations/lab/bench.yaml", _STATION.format(id="bench"))

        mcp = mcp_tools.testerkit_tool(
            action="get", type="station", id="bench", project=str(tmp_path)
        )

        assert mcp["type"] == "definition-not-loaded"
        assert "also defined in" in mcp["problems"][0]["problem"]

    def test_discover_with_a_broken_catalog_file_returns_the_problem_object(
        self, tmp_path, monkeypatch
    ):
        _write(tmp_path, "instruments/bad.yaml", "name: bad\nbogus_key: 1\n")
        monkeypatch.chdir(tmp_path)

        result = mcp_tools.discover_tool(protocols=[])

        assert result["type"] == "definition-not-loaded"

    def test_instrument_types_with_a_broken_file_is_200_with_problems(
        self, api_client, tmp_path, monkeypatch
    ):
        bad = _write(tmp_path, "instruments/bad.yaml", "name: bad\nbogus_key: 1\n")
        monkeypatch.chdir(tmp_path)

        response = api_client.get("/api/instruments/types")

        assert response.status_code == 200
        body = response.json()
        assert "dmm" in body["instrument_types"]
        assert [p["file"] for p in body["problems"]] == [str(bad)]
