"""Many random changes to the profiles of an example, then undo back to the exact text."""

from __future__ import annotations

import random
import shutil
from pathlib import Path

from testerkit.config_errors import ConfigError
from testerkit.editing import Workspace
from testerkit.ui.editor.values import Refused
from testerkit.ui.pages.sequences import editor_data as data
from testerkit.ui.pages.sequences import profile_edit

_EXAMPLE = Path(__file__).parents[2] / "examples" / "07-profiles"

_STEP_VALUES = {
    "description": ["", "one", "two words"],
    "on_fail": ["continue", "stop"],
    "on_error": ["continue", "stop"],
    "timeout_seconds": [None, 5, 30],
    "requires": [[], ["within_spec"]],
    "skip": ["", "later", False],
}
_RUN_VALUES = {
    "description": ["", "a run"],
    "test_phase": ["", "development", "production"],
    "mock_instruments": [None, True, False],
    "auto_confirm": [None, True, False],
    "on_fail": ["", "stop", "continue"],
    "fixture": ["", "buck_3v3_bench"],
    "stations": [None, ["bench_01"]],
    "timeout_seconds": [None, 60],
}


def test_random_changes_undo_to_the_exact_text(tmp_path: Path) -> None:
    root = tmp_path / "project"
    shutil.copytree(_EXAMPLE, root, ignore=shutil.ignore_patterns("data", "__pycache__"))
    ws = Workspace(root)
    profiles = sorted(p.stem for p in (root / "profiles").glob("*.yaml"))
    before = {name: ws.text("profile", name) for name in profiles}
    pick = random.Random(7)
    project = data.Project(ws, "rail")
    made = 0
    for _ in range(300):
        name = pick.choice(profiles)
        shown = data.Sequence(ws, "rail", project, layer=name)
        assert not shown.error, (name, shown.error, ws.text("profile", name))
        editor = profile_edit.ProfileEditor(shown)
        step = pick.choice(list(shown.steps))
        field = pick.choice([*_STEP_VALUES, "retry", "params", "back", "run", "run"])
        try:
            if field == "run":
                key = pick.choice(list(_RUN_VALUES))
                editor.set("", key, pick.choice(_RUN_VALUES[key]))
            elif field == "retry":
                editor.retry(step, pick.choice(["", "0", "2"]))
            elif field == "params":
                editor.param(step, "vin", pick.choice(["", "3.3", "5"]))
            elif field == "back":
                entry = shown.laid.written.get("steps", {}).get(step, {})
                editor.take_back(step, pick.choice(["", *entry]))
            else:
                editor.set(step, field, pick.choice(_STEP_VALUES[field]))
        except (Refused, ConfigError):
            continue
        made += bool(editor.said)
    assert made > 100
    while ws.can_undo:
        assert ws.undo()
    assert {name: ws.text("profile", name) for name in profiles} == before
    assert not ws.changed()
