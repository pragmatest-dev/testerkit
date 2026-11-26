"""Command groups follow the kind folders (N-5): ``instrument`` and ``asset``."""

from __future__ import annotations

from click.testing import CliRunner

from testerkit.cli import main


def _invoke(*args: str):
    return CliRunner().invoke(main, list(args))


def test_instrument_group_holds_datasheet():
    result = _invoke("instrument", "datasheet", "--help")

    assert result.exit_code == 0
    assert "instrument definition" in result.output


def test_asset_group_holds_list_show_cal():
    for verb in ("list", "show", "cal"):
        result = _invoke("asset", verb, "--help")
        assert result.exit_code == 0, verb


def test_catalog_is_an_unknown_command():
    result = _invoke("catalog", "datasheet", "--help")

    assert result.exit_code == 2
    assert "No such command 'catalog'" in result.output


def test_instrument_group_no_longer_lists_or_calibrates_assets():
    for verb in ("list", "show", "cal"):
        result = _invoke("instrument", verb, "--help")
        assert result.exit_code == 2, verb
        assert f"No such command '{verb}'" in result.output
