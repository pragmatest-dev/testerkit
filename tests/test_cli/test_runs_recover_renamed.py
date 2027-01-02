"""The old name of `testerkit runs recover` says the new one."""

from click.testing import CliRunner

from testerkit.cli import main


def test_add_again_names_recover() -> None:
    result = CliRunner().invoke(main, ["runs", "add-again", "--data-dir", "x"])
    assert result.exit_code == 2
    assert "'testerkit runs add-again' is now 'testerkit runs recover'" in result.output
