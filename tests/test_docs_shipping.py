"""The topic folders reach ``testerkit docs`` and the wheel, written or not."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest
from click.testing import CliRunner

from testerkit import docs_tree
from testerkit.cli import main
from testerkit.cli.docs_cmd import KNOWN_SECTIONS
from testerkit.docs_tree import load_sidebar, topic_folders

_REPO = Path(__file__).parent.parent


def test_docs_list_and_show_know_a_topic_folder() -> None:
    assert set(topic_folders(load_sidebar())) <= set(KNOWN_SECTIONS)
    runner = CliRunner()
    listed = runner.invoke(main, ["docs", "list", "get-started"])
    assert listed.exit_code == 0 and "get-started/index" in listed.output.splitlines()
    shown = runner.invoke(main, ["docs", "show", "get-started/index"])
    assert shown.exit_code == 0 and shown.output.startswith("# ")
    # a topic with no page yet lists nothing
    assert runner.invoke(main, ["docs", "list", "limits"]).exit_code == 0


def test_docs_show_follows_the_redirects(monkeypatch: pytest.MonkeyPatch) -> None:
    moved = {"gone/away": "get-started/index", "gone/index": "tests/tests"}
    monkeypatch.setattr(docs_tree, "load_redirects", lambda: moved)
    runner = CliRunner()

    def show(address: str) -> str:
        shown = runner.invoke(main, ["docs", "show", address])
        assert shown.exit_code == 0, shown.output
        return shown.output

    assert show("gone/away") == show("gone/away.md") == show("get-started/index")
    assert show("gone") == show("tests/tests")
    assert runner.invoke(main, ["docs", "show", "gone/elsewhere"]).exit_code == 1


def test_the_wheel_takes_the_docs_folders_that_are_there(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # hatchling is a build requirement only, so the hook's base class is stood in for
    interface = ModuleType("hatchling.builders.hooks.plugin.interface")
    interface.BuildHookInterface = object  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, interface.__name__, interface)
    spec = importlib.util.spec_from_file_location("hatch_build", _REPO / "hatch_build.py")
    assert spec is not None and spec.loader is not None
    hook = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(hook)

    for folder in ("limits", "_assets", "_internal"):
        (tmp_path / "docs" / folder).mkdir(parents=True)
    assert sorted(hook.docs_folders(tmp_path).values()) == [
        "testerkit/_docs/_assets",
        "testerkit/_docs/limits",
    ]
