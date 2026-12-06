"""``testerkit instrument list`` / ``show`` / ``new --from`` (Y136, Y171)."""

from __future__ import annotations

import json
import warnings
from pathlib import Path

import pytest
from click.testing import CliRunner

from testerkit.cli import main
from testerkit.store import load_catalog_entry

_ACME = "manufacturer: Acme\nmodel: M1\nname: Acme M1\ntype: dmm\n"


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "testerkit.yaml").write_text("name: demo\n")
    (tmp_path / "instruments").mkdir()
    (tmp_path / "instruments" / "acme_m1.yaml").write_text(_ACME)
    return tmp_path


def _invoke(*args: str):
    return CliRunner().invoke(main, list(args))


def test_list_prints_one_definition_per_line(project: Path) -> None:
    result = _invoke("instrument", "list")

    assert result.exit_code == 0
    assert "acme_m1  dmm  Acme M1" in result.output.splitlines()


def test_list_json_has_instruments_and_problems(project: Path) -> None:
    (project / "instruments" / "broken.yaml").write_text("manufacturer: Acme\n")

    body = json.loads(_invoke("instrument", "list", "--json").output)

    assert {i["id"] for i in body["instruments"]} >= {"acme_m1"}
    assert [p["id"] for p in body["problems"]] == ["broken"]


def test_show_prints_the_definition(project: Path) -> None:
    result = _invoke("instrument", "show", "acme_m1")

    assert result.exit_code == 0
    assert "instrument: acme_m1" in result.output
    assert 'model: "M1"' in result.output
    assert not any(line.startswith("# ") for line in result.output.splitlines())


def test_show_a_definition_with_a_base_names_the_chain_and_leaves_out_base(project: Path) -> None:
    (project / "instruments" / "acme_m2.yaml").write_text("base: acme_m1\nmodel: M2\n")

    result = _invoke("instrument", "show", "acme_m2")

    assert result.exit_code == 0
    lines = result.output.splitlines()
    assert (
        "# acme_m2 (instruments/acme_m2.yaml), built on acme_m1 (instruments/acme_m1.yaml)" in lines
    )
    assert not any(line.startswith("base:") for line in lines)


def test_show_unknown_name_exits_1(project: Path) -> None:
    result = _invoke("instrument", "show", "nope")

    assert result.exit_code == 1
    assert "Instrument definition not found: nope" in result.output


def test_new_from_a_template_writes_a_loadable_project_file(project: Path) -> None:
    result = _invoke("instrument", "new", "--from", "generic_dmm")

    target = project / "instruments" / "generic_dmm.yaml"
    assert result.exit_code == 0, result.output
    assert target.exists()
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert load_catalog_entry(target).type == "dmm"


def test_new_with_a_name_copies_under_that_name(project: Path) -> None:
    result = _invoke("instrument", "new", "bench_dmm", "--from", "generic_dmm")

    assert result.exit_code == 0, result.output
    assert load_catalog_entry(project / "instruments" / "bench_dmm.yaml").id == "bench_dmm"


def test_new_refuses_to_overwrite(project: Path) -> None:
    _invoke("instrument", "new", "--from", "generic_dmm")

    result = _invoke("instrument", "new", "--from", "generic_dmm")

    assert result.exit_code == 1
    assert "already exists" in result.output


def test_new_unknown_template_lists_the_templates(project: Path) -> None:
    result = _invoke("instrument", "new", "--from", "generic_nope")

    assert result.exit_code == 1
    assert "generic_dmm" in result.output
    assert "generic_psu" in result.output
