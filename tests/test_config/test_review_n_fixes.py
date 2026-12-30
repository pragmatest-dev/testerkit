"""Phase-N review fixes (N-7): ids on save, one file walk per kind, errors with file names.

Definitions live in ``tmp_path`` project trees; only data dirs are forbidden there.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest
from click.testing import CliRunner
from fastapi import FastAPI
from fastapi.testclient import TestClient
from fastmcp import Client

from testerkit.api.app import create_api_router
from testerkit.cli import main
from testerkit.cli.validate import validate
from testerkit.config_errors import ConfigError
from testerkit.mcp import tools as mcp_tools
from testerkit.mcp.server import create_mcp_server
from testerkit.store import (
    detect_file_type,
    get_asset,
    get_catalog_entry,
    get_part,
    list_assets,
    load_profile,
    load_project,
    scan_profiles,
)
from testerkit.ui.shared.components import problems_list_link

_REPO = Path(__file__).resolve().parents[2]
_PART = "name: {id}\ncharacteristics: {{}}\n"
_ASSET = "instrument: acme\nserial_number: {id}\n"
_INSTRUMENT = "manufacturer: Acme\nmodel: M1\nname: {id}\ntype: dmm\n"


def _write(root: Path, rel: str, text: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def _invoke(monkeypatch, root: Path, *args: str):
    monkeypatch.chdir(root)
    return CliRunner().invoke(main, list(args))


class TestSaveTakesTheIdFromTheCall:
    """Step 1 (D2, Q2): a definition has no id key; the call's id is the only id."""

    @pytest.mark.parametrize(
        ("kind", "directory", "content"),
        [
            ("part", "parts", {"name": "x", "characteristics": {}}),
            ("station", "stations", {"name": "x", "instruments": {}}),
            ("fixture", "fixtures", {"name": "x"}),
            ("instrument", "instruments", {"manufacturer": "A", "model": "M", "type": "dmm"}),
        ],
    )
    def test_content_with_an_id_key_is_rejected_and_nothing_is_written(
        self, tmp_path, kind, directory, content
    ):
        result = mcp_tools.testerkit_tool(
            action="save",
            type=kind,
            id="a",
            content={"id": "b", **content},
            project=str(tmp_path),
        )

        assert result["type"] == "request-not-valid"
        assert result["errors"][0]["pointer"] == "#/content"
        assert (
            "definitions have no id key; the file name is the id" in result["errors"][0]["detail"]
        )
        assert "this file's id is 'a'" in result["errors"][0]["detail"]
        assert not (tmp_path / directory / "a.yaml").exists()
        assert not (tmp_path / directory / "b.yaml").exists()

    def test_an_asset_content_with_another_id_is_rejected(self, tmp_path):
        content = {"instrument": "acme", "serial_number": "S1"}
        (tmp_path / "instruments").mkdir()
        (tmp_path / "instruments" / "acme.yaml").write_text(
            "manufacturer: Acme\nmodel: A1\ntype: dmm\n"
        )

        wrong = mcp_tools.testerkit_tool(
            action="save",
            type="asset",
            id="a",
            content={"id": "b", **content},
            project=str(tmp_path),
        )
        right = mcp_tools.testerkit_tool(
            action="save", type="asset", id="a", content=content, project=str(tmp_path)
        )

        assert wrong["type"] == "request-not-valid"
        assert right["success"] is True
        assert (tmp_path / "assets" / "a.yaml").exists()

    def test_http_save_rejects_it_with_422(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        app = FastAPI()
        app.include_router(create_api_router())

        response = TestClient(app).post(
            "/api/save/part/a",
            json={
                "content": {"id": "b", "name": "x", "characteristics": {}},
                "project": str(tmp_path),
            },
        )

        assert response.status_code == 422
        assert response.headers["content-type"].startswith("application/problem+json")
        body = response.json()
        assert body["type"] == "request-not-valid"
        assert body["title"] == "Request not valid"
        assert body["status"] == 422
        assert body["detail"].startswith("Content does not match the part schema: ")
        assert "definitions have no id key" in body["detail"]
        assert body["errors"]
        assert all(error["pointer"].startswith("#/content") for error in body["errors"])
        assert not {"success", "message", "schema"} & body.keys()
        assert not (tmp_path / "parts" / "b.yaml").exists()


class TestOneFileWalkPerKind:
    """Step 2 (Q3, Q5, Q9, Q10, Q12, D11, D12)."""

    def test_validate_is_green_on_the_profiles_example(self, monkeypatch):
        monkeypatch.chdir(_REPO / "examples" / "07-profiles")

        result = CliRunner().invoke(validate, [])

        assert result.exit_code == 0, result.output

    def test_a_file_in_a_stations_subfolder_named_types_is_a_station(self, tmp_path):
        types = _write(tmp_path, "stations/types/bench.yaml", "name: bench\n")

        assert detect_file_type(types, project_root=tmp_path) == "station"

    def test_a_pytest_fixtures_folder_outside_a_project_is_not_a_fixture(self, tmp_path):
        spec = _write(tmp_path, "tests/fixtures/specs/x.yaml", "name: x\n")

        assert detect_file_type(spec, project_root=tmp_path) is None
        assert detect_file_type(spec, project_root=tmp_path / "elsewhere") is None

    def test_a_project_under_a_kind_named_folder_decides_by_its_own_folders(self, tmp_path):
        project = tmp_path / "parts" / "proj"
        loose = _write(project, "tests/x.yaml", "name: x\n")
        part = _write(project, "parts/x.yaml", "name: x\n")

        assert detect_file_type(loose, project_root=project) is None
        assert detect_file_type(part, project_root=project) == "part"

    def test_the_kind_is_the_folder_directly_under_the_project_root(self, tmp_path):
        nested = _write(tmp_path, "instruments/project/parts/widget.yaml", "name: Widget\n")

        assert detect_file_type(nested, project_root=tmp_path) == "instrument"

    def test_an_asset_in_a_subfolder_reaches_a_run(self, tmp_path):
        _write(tmp_path, "assets/psu/psu.yaml", _ASSET.format(id="psu"))

        _write(tmp_path, "instruments/acme.yaml", _INSTRUMENT.format(id="acme"))
        assert [a.id for a in list_assets(project_root=tmp_path)] == ["psu"]

    def test_asset_list_show_and_cal_find_an_asset_in_a_subfolder(self, tmp_path, monkeypatch):
        _write(tmp_path, "instruments/acme.yaml", _INSTRUMENT.format(id="acme"))
        _write(tmp_path, "assets/psu/psu.yaml", _ASSET.format(id="psu"))

        listed = _invoke(monkeypatch, tmp_path, "asset", "list", "--json")
        shown = _invoke(monkeypatch, tmp_path, "asset", "show", "psu", "--json")
        calibrated = _invoke(monkeypatch, tmp_path, "asset", "cal", "psu", "--cert", "CAL-1")

        assert listed.exit_code == 0 and "psu" in [
            a["id"] for a in json.loads(listed.output)["assets"]
        ]
        assert shown.exit_code == 0 and json.loads(shown.output)["id"] == "psu"
        assert calibrated.exit_code == 0, calibrated.output
        assert "CAL-1" in (tmp_path / "assets" / "psu" / "psu.yaml").read_text()
        assert not (tmp_path / "assets" / "psu.yaml").exists()

    def test_asset_show_of_an_unknown_id_fails(self, tmp_path, monkeypatch):
        result = _invoke(monkeypatch, tmp_path, "asset", "show", "nope")

        assert result.exit_code == 1
        assert "Asset not found: nope" in result.output

    def test_validate_of_a_folder_runs_the_project_checks(self, tmp_path, monkeypatch):
        _write(tmp_path, "stations/bench.yaml", "name: bench\n")
        _write(tmp_path, "stations/lab/bench.yaml", "name: bench\n")
        monkeypatch.chdir(tmp_path)

        result = CliRunner().invoke(validate, ["stations"])

        assert result.exit_code == 1
        assert "also defined in" in result.output

    def test_validate_of_a_folder_skips_files_the_loaders_skip(self, tmp_path, monkeypatch):
        _write(tmp_path, "stations/bench.yaml", "name: bench\n")
        _write(tmp_path, "parts/_draft.yaml", "anything: 1\n")
        monkeypatch.chdir(tmp_path)

        result = CliRunner().invoke(validate, ["."])

        assert "_draft" not in result.output

    def test_validate_checks_a_base_in_another_subfolder(self, tmp_path, monkeypatch):
        _write(tmp_path, "instruments/acme/base_dmm.yaml", _INSTRUMENT.format(id="base_dmm"))
        _write(tmp_path, "instruments/other/child.yaml", "base: base_dmm\nmodel: M2\nname: child\n")
        monkeypatch.chdir(tmp_path)

        result = CliRunner().invoke(validate, ["instruments/other/child.yaml"])

        assert result.exit_code == 0, result.output


class TestRunsFindDefinitionsInSubfolders:
    """Step 3 (D1)."""

    @pytest.fixture(autouse=True)
    def _work_there(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """Outside the repo: the run's project is the one of the folder it works in."""
        monkeypatch.chdir(tmp_path)

    @staticmethod
    def _config(root: Path, **options):
        class _Config:
            rootpath = root
            invocation_params = type("Params", (), {"dir": root})()

            def getoption(self, name, default=None):
                return options.get(name.lstrip("-").replace("-", "_"), default)

        return _Config()

    def test_station_id_finds_a_file_in_a_subfolder(self, tmp_path):
        from testerkit.pytest_plugin.helpers import find_station_file

        station = _write(tmp_path, "stations/lab/bench.yaml", "name: bench\n")

        assert find_station_file(self._config(tmp_path, station_definition="bench")) == station

    def test_fixture_id_finds_a_file_in_a_subfolder(self, tmp_path):
        from testerkit.pytest_plugin.helpers import find_fixture_file

        fixture = _write(tmp_path, "fixtures/line/rig.yaml", "name: rig\n")

        assert find_fixture_file(self._config(tmp_path, fixture_definition="rig")) == fixture

    def test_two_files_with_one_id_are_a_load_error(self, tmp_path):
        from testerkit.pytest_plugin.helpers import find_station_file

        _write(tmp_path, "stations/bench.yaml", "name: bench\n")
        _write(tmp_path, "stations/lab/bench.yaml", "name: bench\n")

        with pytest.raises(ConfigError, match="also defined in"):
            find_station_file(self._config(tmp_path, station_definition="bench"))

    def test_a_path_stays_a_path(self, tmp_path):
        from testerkit.pytest_plugin.helpers import find_station_file

        explicit = _write(tmp_path, "elsewhere/x.yaml", "name: x\n")

        assert (
            find_station_file(self._config(tmp_path, station_definition=str(explicit))) == explicit
        )


class TestBaseInSubfolders:
    """Step 4 (D5, Q8)."""

    def test_a_part_base_in_another_subfolder_resolves(self, tmp_path):
        _write(tmp_path, "parts/base_board/base_board.yaml", _PART.format(id="base_board"))
        _write(tmp_path, "parts/child/child.yaml", "base: base_board\nname: child\n")
        _write(tmp_path, "parts/flat.yaml", "base: base_board\nname: flat\n")

        child = get_part("child", project_root=tmp_path)
        flat = get_part("flat", project_root=tmp_path)

        assert child is not None and child.id == "child"
        assert flat is not None and flat.id == "flat"

    def test_an_instrument_base_in_another_subfolder_resolves(self, tmp_path):
        _write(tmp_path, "instruments/acme/base_dmm.yaml", _INSTRUMENT.format(id="base_dmm"))
        _write(tmp_path, "instruments/other/child.yaml", "base: base_dmm\nmodel: M2\nname: child\n")

        child = get_catalog_entry("child", project_root=tmp_path)

        assert child is not None and child.manufacturer == "Acme"

    def test_a_base_name_in_two_files_is_a_duplicate_error(self, tmp_path):
        _write(tmp_path, "parts/a/base_board.yaml", _PART.format(id="base_board"))
        _write(tmp_path, "parts/b/base_board.yaml", _PART.format(id="base_board"))
        _write(tmp_path, "parts/child.yaml", "base: base_board\nname: child\n")

        with pytest.raises(ConfigError, match="also defined in"):
            get_part("child", project_root=tmp_path)


class TestErrorsNameTheFile:
    """Step 5 (D3, Q4, Q7, G2)."""

    def test_a_syntax_error_in_the_project_file_is_a_config_error_naming_it(self, tmp_path):
        path = _write(tmp_path, "testerkit.yaml", "name: [unclosed\n")

        with pytest.raises(ConfigError) as err:
            load_project(path)

        assert err.value.file == path

    def test_validating_one_profile_reports_only_its_own_problems(self, tmp_path, monkeypatch):
        _write(tmp_path, "testerkit.yaml", "name: demo\n")
        _write(tmp_path, "profiles/bad.yaml", "addopts: -x\n")
        good = _write(tmp_path, "profiles/good.yaml", "description: fine\n")
        monkeypatch.chdir(tmp_path)

        assert load_profile(good).description == "fine"
        result = CliRunner().invoke(validate, ["profiles/good.yaml"])
        assert result.exit_code == 0, result.output
        assert "bad.yaml" not in result.output

    def test_validating_a_broken_profile_reports_it(self, tmp_path, monkeypatch):
        _write(tmp_path, "testerkit.yaml", "name: demo\n")
        _write(tmp_path, "profiles/bad.yaml", "addopts: -x\n")
        _write(tmp_path, "profiles/orphan.yaml", "extends: nope\n")
        monkeypatch.chdir(tmp_path)

        bad = CliRunner().invoke(validate, ["profiles/bad.yaml"])
        orphan = CliRunner().invoke(validate, ["profiles/orphan.yaml"])

        assert bad.exit_code == 1 and "addopts" in bad.output
        assert orphan.exit_code == 1 and "extends" in orphan.output

    def test_load_project_and_scan_profiles_agree_on_a_name_conflict(self, tmp_path):
        _write(tmp_path, "testerkit.yaml", "name: demo\n")
        _write(tmp_path, "profiles/dup.yaml", "description: again\n")
        _write(tmp_path, "profiles/lab/dup.yaml", "description: again\n")

        with pytest.raises(ConfigError) as err:
            load_project(tmp_path / "testerkit.yaml")
        scan = scan_profiles(project_root=tmp_path)

        assert {p.problem for p in scan.problems} == {err.value.problem} or all(
            "dup" in p.problem for p in scan.problems
        )

    def test_an_mcp_failure_is_marked_as_a_tool_error(self, tmp_path):
        _write(tmp_path, "parts/bad.yaml", "name: bad\nbogus_key: 1\n")

        async def call():
            async with Client(create_mcp_server()) as client:
                return await client.call_tool(
                    "testerkit_project",
                    {"action": "get", "type": "part", "id": "bad", "project": str(tmp_path)},
                    raise_on_error=False,
                )

        result = asyncio.run(call())

        assert result.is_error is True
        assert result.structured_content is not None
        assert result.structured_content["type"] == "definition-not-loaded"
        assert result.structured_content["problems"][0]["file"] == str(
            tmp_path / "parts" / "bad.yaml"
        )

    def test_an_mcp_success_is_not_marked(self, tmp_path):
        _write(tmp_path, "parts/ok.yaml", _PART.format(id="ok"))

        async def call():
            async with Client(create_mcp_server()) as client:
                return await client.call_tool(
                    "testerkit_project",
                    {"action": "get", "type": "part", "id": "ok", "project": str(tmp_path)},
                    raise_on_error=False,
                )

        assert asyncio.run(call()).is_error is False


class TestLinks:
    """Step 6 (D10, Q13)."""

    @pytest.mark.parametrize(
        ("rel", "page"),
        [
            ("assets/psu.yaml", "/instruments"),
            ("instruments/x.yaml", "/instruments"),
            ("stations/x.yaml", "/stations"),
            ("parts/x.yaml", "/parts"),
            ("fixtures/x.yaml", "/fixtures"),
            ("profiles/x.yaml", "/profiles"),
            ("sequences/x.yaml", "/sequences"),
        ],
    )
    def test_a_broken_file_links_to_its_list_page(self, tmp_path, monkeypatch, rel, page):
        monkeypatch.chdir(tmp_path)

        assert problems_list_link(str(tmp_path / rel)) == f"{page}?status=problems"

    def test_a_file_outside_every_kind_folder_has_no_link(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)

        assert problems_list_link(str(tmp_path / "tests" / "x.yaml")) is None


def test_an_asset_in_a_subfolder_is_found_by_the_getter(tmp_path):
    _write(tmp_path, "instruments/acme.yaml", _INSTRUMENT.format(id="acme"))
    _write(tmp_path, "assets/psu/psu.yaml", _ASSET.format(id="psu"))

    assert get_asset("psu", project_root=tmp_path) is not None
